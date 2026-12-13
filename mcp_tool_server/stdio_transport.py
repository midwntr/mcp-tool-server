from __future__ import annotations

import json
import os
import sys

from .server import McpServer


def serve_stdio(mcp_server: McpServer) -> None:
    api_key = os.getenv("MCP_API_KEY")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "parse error"},
            }
        else:
            response = mcp_server.handle(payload, api_key)
        if response is not None:
            sys.stdout.write(json.dumps(response, default=str) + "\n")
            sys.stdout.flush()
