from __future__ import annotations

import json
import time
from typing import Any

from .permissions import PermissionDenied, PermissionRegistry
from .schema import SchemaError
from .store import Store
from .tools import ToolExecutionError, ToolNotFound, ToolRegistry

PROTOCOL_VERSION = "2025-06-18"


class JsonRpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class McpServer:
    def __init__(
        self,
        registry: ToolRegistry,
        store: Store,
        permissions: PermissionRegistry | None = None,
        server_name: str = "mcp-tool-server",
        version: str = "0.1.0",
    ):
        self.registry = registry
        self.store = store
        self.permissions = permissions or PermissionRegistry.from_env()
        self.server_name = server_name
        self.version = version

    def handle(self, payload: Any, api_key: str | None) -> Any:
        if isinstance(payload, list):
            if not payload:
                return self._error(None, -32600, "empty batch")
            responses = [self._handle_one(item, api_key) for item in payload]
            return [response for response in responses if response is not None] or None
        return self._handle_one(payload, api_key)

    def _handle_one(self, request: Any, api_key: str | None) -> dict[str, Any] | None:
        if not isinstance(request, dict):
            return self._error(None, -32600, "request must be an object")
        if request.get("jsonrpc") != "2.0":
            return self._error(request.get("id"), -32600, "jsonrpc must be '2.0'")
        method = request.get("method")
        if not isinstance(method, str):
            return self._error(request.get("id"), -32600, "method must be a string")
        if method.startswith("notifications/"):
            return None

        request_id = request.get("id")
        is_notification = "id" not in request
        params = request.get("params") or {}
        if not isinstance(params, dict):
            return self._error(request_id, -32602, "params must be an object")

        principal = self.permissions.authenticate(api_key)
        started = time.perf_counter()
        tool_name: str | None = None
        result: Any = None
        error_message: str | None = None
        allowed = principal is not None
        response: dict[str, Any] | None = None

        if principal is None:
            response = self._error(request_id, -32001, "unauthorized")
            error_message = "unauthorized"
        else:
            try:
                if method == "initialize":
                    result = {
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {
                            "name": self.server_name,
                            "version": self.version,
                        },
                    }
                elif method == "ping":
                    result = {}
                elif method == "tools/list":
                    result = {"tools": self.registry.list_tools(principal)}
                elif method == "tools/call":
                    name = params.get("name")
                    arguments = params.get("arguments", {})
                    if not isinstance(name, str):
                        raise JsonRpcError(-32602, "tools/call requires a tool name")
                    if not isinstance(arguments, dict):
                        raise JsonRpcError(-32602, "arguments must be an object")
                    tool_name = name
                    tool_result = self.registry.call(name, arguments, principal)
                    result = {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(tool_result, sort_keys=True, default=str),
                            }
                        ],
                        "isError": False,
                    }
                else:
                    raise JsonRpcError(-32601, f"method not found: {method}")
                response = self._ok(request_id, result)
            except PermissionDenied as exc:
                allowed = False
                response = self._error(request_id, -32001, str(exc))
                error_message = str(exc)
            except (ToolNotFound, SchemaError) as exc:
                response = self._error(request_id, -32602, str(exc))
                error_message = str(exc)
            except ToolExecutionError as exc:
                result = {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                }
                response = self._ok(request_id, result)
                error_message = str(exc)
            except JsonRpcError as exc:
                response = self._error(request_id, exc.code, exc.message, exc.data)
                error_message = exc.message
            except Exception as exc:  # noqa: BLE001
                response = self._error(request_id, -32603, "internal error")
                error_message = f"{type(exc).__name__}: {exc}"

        latency_ms = (time.perf_counter() - started) * 1000
        self.store.add_audit(
            request_id=request_id,
            method=method,
            tool=tool_name,
            actor=principal.key_id if principal else "anonymous",
            allowed=allowed,
            arguments=params.get("arguments") if method == "tools/call" else params,
            result=result,
            error=error_message,
            latency_ms=latency_ms,
        )
        if is_notification:
            return None
        return response

    @staticmethod
    def _ok(request_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(
        request_id: Any,
        code: int,
        message: str,
        data: Any = None,
    ) -> dict[str, Any]:
        error: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        return {"jsonrpc": "2.0", "id": request_id, "error": error}
