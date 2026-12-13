from __future__ import annotations

import argparse
import json

from .http_transport import serve
from .permissions import PermissionRegistry
from .server import McpServer
from .stdio_transport import serve_stdio
from .store import Store
from .tools import build_registry


def build_server(db_path: str) -> McpServer:
    store = Store(db_path)
    return McpServer(
        registry=build_registry(store),
        store=store,
        permissions=PermissionRegistry.from_env(),
    )


def demo() -> None:
    store = Store(":memory:")
    server = McpServer(
        registry=build_registry(store),
        store=store,
        permissions=PermissionRegistry.from_env(),
    )
    requests = [
        ("demo-read-key", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
        ("demo-read-key", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        (
            "demo-read-key",
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "search_docs",
                    "arguments": {"query": "scoped permissions", "limit": 2},
                },
            },
        ),
        (
            "demo-read-key",
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "create_ticket",
                    "arguments": {"title": "Cannot reset password", "priority": "high"},
                },
            },
        ),
        (
            "demo-write-key",
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "create_ticket",
                    "arguments": {"title": "Cannot reset password", "priority": "high"},
                },
            },
        ),
        (
            "demo-read-key",
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "get_exchange_rate",
                    "arguments": {"base": "USD", "quote": "INR", "simulate_failures": 1},
                },
            },
        ),
    ]
    for key, request in requests:
        print(json.dumps({"request": request, "response": server.handle(request, key)}, indent=2))
    print(json.dumps({"audit": store.list_audit()}, indent=2))
    store.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="MCP tool server")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve_parser = subparsers.add_parser("serve")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8001)
    serve_parser.add_argument("--db", default="mcp_tools.db")

    stdio_parser = subparsers.add_parser("stdio")
    stdio_parser.add_argument("--db", default="mcp_tools.db")

    subparsers.add_parser("demo")
    args = parser.parse_args()

    if args.command == "demo":
        demo()
        return

    server = build_server(args.db)
    if args.command == "serve":
        serve(args.host, args.port, server)
    else:
        serve_stdio(server)


if __name__ == "__main__":
    main()
