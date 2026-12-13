from __future__ import annotations

import json
import time
import unittest

from mcp_tool_server import (
    McpServer,
    PermissionRegistry,
    Principal,
    Store,
    ToolExecutionError,
    ToolNotFound,
    ToolRegistry,
    ToolSpec,
    TransientError,
    build_registry,
)


class McpServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        self.server = McpServer(
            registry=build_registry(self.store),
            store=self.store,
            permissions=PermissionRegistry(
                {
                    "read-key": ["read:docs", "read:weather", "read:rates"],
                    "write-key": [
                        "read:docs",
                        "read:weather",
                        "read:rates",
                        "write:tickets",
                    ],
                }
            ),
        )

    def tearDown(self) -> None:
        self.store.close()

    def call(self, method: str, params: dict | None = None, api_key: str = "read-key", request_id: int = 1) -> dict:
        request = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            request["params"] = params
        response = self.server.handle(request, api_key)
        assert response is not None
        return response

    def test_initialize(self) -> None:
        response = self.call("initialize", {})
        self.assertEqual(response["result"]["serverInfo"]["name"], "mcp-tool-server")

    def test_tools_list_filters_by_scope(self) -> None:
        read_tools = {
            tool["name"] for tool in self.call("tools/list")["result"]["tools"]
        }
        write_tools = {
            tool["name"]
            for tool in self.call("tools/list", api_key="write-key")["result"]["tools"]
        }
        self.assertIn("search_docs", read_tools)
        self.assertNotIn("create_ticket", read_tools)
        self.assertIn("create_ticket", write_tools)

    def test_search_docs(self) -> None:
        response = self.call(
            "tools/call",
            {"name": "search_docs", "arguments": {"query": "scoped permissions"}},
        )
        payload = json.loads(response["result"]["content"][0]["text"])
        self.assertEqual(payload["results"][0]["doc_id"], "security")

    def test_permission_denied_is_audited(self) -> None:
        response = self.call(
            "tools/call",
            {
                "name": "create_ticket",
                "arguments": {"title": "Cannot reset password", "priority": "high"},
            },
        )
        self.assertEqual(response["error"]["code"], -32001)
        audit = self.store.list_audit()
        self.assertEqual(audit[-1]["allowed"], 0)
        self.assertEqual(audit[-1]["tool"], "create_ticket")

    def test_schema_validation_rejects_missing_field(self) -> None:
        response = self.call(
            "tools/call",
            {"name": "create_ticket", "arguments": {"title": "Missing priority"}},
            api_key="write-key",
        )
        self.assertEqual(response["error"]["code"], -32602)
        self.assertIn("priority", response["error"]["message"])

    def test_create_ticket_and_audit(self) -> None:
        response = self.call(
            "tools/call",
            {
                "name": "create_ticket",
                "arguments": {
                    "title": "Cannot reset password",
                    "priority": "high",
                    "description": "User is locked out.",
                },
            },
            api_key="write-key",
        )
        payload = json.loads(response["result"]["content"][0]["text"])
        self.assertEqual(payload["status"], "open")
        self.assertEqual(payload["priority"], "high")
        audit = self.store.list_audit()
        self.assertEqual(audit[-1]["actor"], "write-key")
        self.assertEqual(audit[-1]["allowed"], 1)

    def test_retry_transient_failure(self) -> None:
        attempts = {"count": 0}

        def flaky(arguments: dict) -> dict:
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise TransientError("temporary")
            return {"ok": True}

        registry = ToolRegistry(
            [
                ToolSpec(
                    name="flaky",
                    description="test",
                    input_schema={"type": "object"},
                    required_scope="read:test",
                    handler=flaky,
                    max_retries=3,
                    retry_backoff=0,
                )
            ]
        )
        result = registry.call("flaky", {}, Principal("test", frozenset({"read:test"})))
        self.assertEqual(result, {"ok": True})
        self.assertEqual(attempts["count"], 3)

    def test_timeout_returns_tool_error(self) -> None:
        def slow(arguments: dict) -> dict:
            time.sleep(0.05)
            return {}

        registry = ToolRegistry(
            [
                ToolSpec(
                    name="slow",
                    description="test",
                    input_schema={"type": "object"},
                    required_scope="read:test",
                    handler=slow,
                    timeout_seconds=0.01,
                    max_retries=0,
                )
            ]
        )
        with self.assertRaises(ToolExecutionError):
            registry.call("slow", {}, Principal("test", frozenset({"read:test"})))

    def test_unknown_tool(self) -> None:
        with self.assertRaises(ToolNotFound):
            ToolRegistry([]).call("missing", {}, Principal("test", frozenset({"*"})))

    def test_notification_has_no_response(self) -> None:
        response = self.server.handle(
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            "read-key",
        )
        self.assertIsNone(response)


if __name__ == "__main__":
    unittest.main()
