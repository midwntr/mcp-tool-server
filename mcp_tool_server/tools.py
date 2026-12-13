from __future__ import annotations

import queue
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .permissions import PermissionDenied, PermissionRegistry, Principal
from .schema import SchemaError, validate
from .store import Store

TOKEN_RE = re.compile(r"[a-z0-9]+")


class ToolNotFound(Exception):
    pass


class ToolExecutionError(Exception):
    pass


class TransientError(ToolExecutionError):
    pass


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    required_scope: str
    handler: Callable[[dict[str, Any]], Any]
    timeout_seconds: float = 2.0
    max_retries: int = 1
    retry_backoff: float = 0.05


def _tokens(text: str) -> set[str]:
    return {token for token in TOKEN_RE.findall(text.lower()) if len(token) > 1}


def _load_docs(directory: Path) -> list[dict[str, str]]:
    documents: list[dict[str, str]] = []
    for path in sorted(directory.glob("*.md")):
        raw = path.read_text(encoding="utf-8").strip()
        lines = raw.splitlines()
        title = (
            lines[0].lstrip("#").strip()
            if lines and lines[0].startswith("#")
            else path.stem.replace("-", " ").title()
        )
        body = "\n".join(lines[1:]).strip() if lines and lines[0].startswith("#") else raw
        documents.append({"doc_id": path.stem, "title": title, "text": body})
    return documents


def _run_with_timeout(
    handler: Callable[[dict[str, Any]], Any],
    arguments: dict[str, Any],
    timeout_seconds: float,
) -> Any:
    outcome: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=1)

    def target() -> None:
        try:
            outcome.put(("ok", handler(arguments)))
        except BaseException as exc:  # noqa: BLE001 - forwarded to caller
            outcome.put(("error", exc))

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout_seconds)
    if thread.is_alive():
        raise TimeoutError(f"tool exceeded {timeout_seconds:.2f}s")
    kind, value = outcome.get_nowait()
    if kind == "error":
        raise value
    return value


class ToolRegistry:
    def __init__(self, specs: list[ToolSpec]):
        self.specs = {spec.name: spec for spec in specs}

    def list_tools(self, principal: Principal) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "inputSchema": spec.input_schema,
            }
            for spec in self.specs.values()
            if PermissionRegistry.allows(principal, spec.required_scope)
        ]

    def call(
        self,
        name: str,
        arguments: dict[str, Any],
        principal: Principal,
    ) -> Any:
        spec = self.specs.get(name)
        if spec is None:
            raise ToolNotFound(f"unknown tool: {name}")
        if not PermissionRegistry.allows(principal, spec.required_scope):
            raise PermissionDenied(
                f"{principal.key_id} is missing scope {spec.required_scope}"
            )
        try:
            validate(arguments, spec.input_schema)
        except SchemaError:
            raise

        attempts = spec.max_retries + 1
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                return _run_with_timeout(
                    spec.handler, arguments, spec.timeout_seconds
                )
            except TransientError as exc:
                last_error = exc
                if attempt < attempts - 1:
                    time.sleep(spec.retry_backoff * (attempt + 1))
                    continue
                raise
            except TimeoutError as exc:
                last_error = exc
                if attempt < attempts - 1:
                    continue
                raise ToolExecutionError(str(exc)) from exc
            except ToolExecutionError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolExecutionError(f"{type(exc).__name__}: {exc}") from exc
        raise ToolExecutionError(str(last_error) if last_error else "tool failed")


def build_registry(
    store: Store,
    docs_dir: str | Path | None = None,
) -> ToolRegistry:
    documents = _load_docs(
        Path(docs_dir)
        if docs_dir
        else Path(__file__).resolve().parent.parent / "data" / "docs"
    )
    failure_state = {"seen": 0}

    def search_docs(args: dict[str, Any]) -> dict[str, Any]:
        query_tokens = _tokens(args["query"])
        limit = int(args.get("limit", 3))
        scored = []
        for document in documents:
            doc_tokens = _tokens(f"{document['title']} {document['text']}")
            overlap = len(query_tokens & doc_tokens)
            if overlap:
                snippet = " ".join(document["text"].split())[:240]
                scored.append(
                    (
                        overlap,
                        {
                            "doc_id": document["doc_id"],
                            "title": document["title"],
                            "snippet": snippet,
                        },
                    )
                )
        scored.sort(key=lambda item: item[0], reverse=True)
        return {"results": [item[1] for item in scored[:limit]]}

    def create_ticket(args: dict[str, Any]) -> dict[str, Any]:
        return store.create_ticket(
            title=args["title"],
            priority=args["priority"],
            description=args.get("description", ""),
        )

    def list_tickets(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "tickets": store.list_tickets(
                status=args.get("status"),
                limit=int(args.get("limit", 20)),
            )
        }

    def get_weather(args: dict[str, Any]) -> dict[str, Any]:
        city = args["city"].strip().lower()
        weather = {
            "bengaluru": {"temperature_c": 27, "condition": "partly cloudy"},
            "london": {"temperature_c": 14, "condition": "rain"},
            "new york": {"temperature_c": 22, "condition": "clear"},
        }
        if city not in weather:
            raise ToolExecutionError(f"no weather data for {args['city']!r}")
        return {"city": args["city"], **weather[city]}

    def get_exchange_rate(args: dict[str, Any]) -> dict[str, Any]:
        if int(args.get("simulate_failures", 0)) > failure_state["seen"]:
            failure_state["seen"] += 1
            raise TransientError("upstream rate provider returned 429")
        base = args["base"].upper()
        quote = args["quote"].upper()
        rates = {
            ("USD", "INR"): 83.20,
            ("USD", "EUR"): 0.92,
            ("EUR", "USD"): 1.09,
            ("INR", "USD"): 0.012,
        }
        rate = 1.0 if base == quote else rates.get((base, quote))
        if rate is None:
            raise ToolExecutionError(f"unsupported currency pair {base}/{quote}")
        return {"base": base, "quote": quote, "rate": rate}

    string = {"type": "string"}
    return ToolRegistry(
        [
            ToolSpec(
                name="search_docs",
                description="Search the local documentation set.",
                required_scope="read:docs",
                input_schema={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["query"],
                    "properties": {
                        "query": {**string, "minLength": 2, "maxLength": 200},
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 5,
                            "default": 3,
                        },
                    },
                },
                handler=search_docs,
                max_retries=0,
            ),
            ToolSpec(
                name="create_ticket",
                description="Create a support ticket.",
                required_scope="write:tickets",
                input_schema={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["title", "priority"],
                    "properties": {
                        "title": {**string, "minLength": 3, "maxLength": 120},
                        "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                        "description": {**string, "maxLength": 2000},
                    },
                },
                handler=create_ticket,
            ),
            ToolSpec(
                name="list_tickets",
                description="List support tickets.",
                required_scope="read:docs",
                input_schema={
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "status": {
                            "type": "string",
                            "enum": ["open", "in_progress", "closed"],
                        },
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 100,
                            "default": 20,
                        },
                    },
                },
                handler=list_tickets,
                max_retries=0,
            ),
            ToolSpec(
                name="get_weather",
                description="Look up current weather for a supported city.",
                required_scope="read:weather",
                input_schema={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["city"],
                    "properties": {"city": {**string, "minLength": 2, "maxLength": 80}},
                },
                handler=get_weather,
                max_retries=0,
            ),
            ToolSpec(
                name="get_exchange_rate",
                description="Fetch a deterministic exchange rate. Test hook: simulate_failures.",
                required_scope="read:rates",
                input_schema={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["base", "quote"],
                    "properties": {
                        "base": {**string, "minLength": 3, "maxLength": 3},
                        "quote": {**string, "minLength": 3, "maxLength": 3},
                        "simulate_failures": {
                            "type": "integer",
                            "minimum": 0,
                            "maximum": 3,
                        },
                    },
                },
                handler=get_exchange_rate,
                timeout_seconds=0.5,
                max_retries=2,
                retry_backoff=0.01,
            ),
        ]
    )
