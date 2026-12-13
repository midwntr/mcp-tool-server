from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .server import McpServer


class McpHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], mcp_server: McpServer):
        self.mcp_server = mcp_server
        super().__init__(address, McpRequestHandler)


class McpRequestHandler(BaseHTTPRequestHandler):
    server: McpHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send_json(200, {"status": "ok"})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/mcp":
            self._send_json(404, {"error": "not found"})
            return

        header = self.headers.get("authorization", "")
        api_key = header[7:].strip() if header.lower().startswith("bearer ") else None
        if not api_key:
            self._send_json(
                401,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "unauthorized"}},
            )
            return

        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length)
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            self._send_json(
                400,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}},
            )
            return

        response = self.server.mcp_server.handle(payload, api_key)
        if response is None:
            self.send_response(204)
            self.end_headers()
            return

        status = 200
        if isinstance(response, dict):
            code = response.get("error", {}).get("code")
            if code == -32001:
                status = 401
            elif code in {-32600, -32700}:
                status = 400
        self._send_json(status, response)


def make_server(host: str, port: int, mcp_server: McpServer) -> McpHTTPServer:
    return McpHTTPServer((host, port), mcp_server)


def serve(host: str, port: int, mcp_server: McpServer) -> None:
    httpd = make_server(host, port, mcp_server)
    print(f"listening on http://{host}:{httpd.server_address[1]}/mcp")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
