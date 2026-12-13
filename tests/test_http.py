from __future__ import annotations

import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from mcp_tool_server import McpServer, PermissionRegistry, Store, build_registry
from mcp_tool_server.http_transport import make_server


class HttpTransportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        self.mcp = McpServer(
            registry=build_registry(self.store),
            store=self.store,
            permissions=PermissionRegistry(
                {"read-key": ["read:docs", "read:weather", "read:rates"]}
            ),
        )
        self.httpd = make_server("127.0.0.1", 0, self.mcp)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.store.close()

    def post(self, payload: dict, key: str | None = "read-key") -> tuple[int, dict]:
        headers = {"content-type": "application/json"}
        if key:
            headers["authorization"] = f"Bearer {key}"
        request = Request(
            f"{self.base}/mcp",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urlopen(request, timeout=2) as response:
            return response.status, json.loads(response.read())

    def test_health(self) -> None:
        with urlopen(f"{self.base}/health", timeout=2) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read()), {"status": "ok"})

    def test_initialize(self) -> None:
        status, body = self.post(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["protocolVersion"], "2025-06-18")

    def test_missing_auth_returns_401(self) -> None:
        with self.assertRaises(HTTPError) as context:
            self.post({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, key=None)
        self.assertEqual(context.exception.code, 401)
        context.exception.close()

    def test_parse_error_returns_400(self) -> None:
        request = Request(
            f"{self.base}/mcp",
            data=b"{not json",
            headers={
                "content-type": "application/json",
                "authorization": "Bearer read-key",
            },
            method="POST",
        )
        with self.assertRaises(HTTPError) as context:
            urlopen(request, timeout=2)
        self.assertEqual(context.exception.code, 400)
        context.exception.close()


if __name__ == "__main__":
    unittest.main()
