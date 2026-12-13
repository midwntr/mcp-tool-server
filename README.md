# MCP Tool Server

A small Model Context Protocol server with schema-validated tools, scoped API keys, an SQLite audit log, timeouts, and bounded retries. It implements the JSON-RPC surface directly, so there are no SDK or framework dependencies.

## What it does

- Handles MCP `initialize`, `ping`, `tools/list`, and `tools/call` messages over HTTP or stdio.
- Exposes five tools: `search_docs`, `create_ticket`, `list_tickets`, `get_weather`, and `get_exchange_rate`.
- Validates every tool call against a JSON Schema subset before execution.
- Authorizes calls with scopes such as `read:docs`, `read:weather`, `read:rates`, and `write:tickets`.
- Writes an audit event for every request, including denied calls.
- Runs tool handlers with a timeout and retries transient failures with bounded backoff.
- Returns tool execution failures as MCP `isError` results, while protocol and authorization failures use JSON-RPC errors.

## Architecture

```text
HTTP /mcp or stdio
        |
        v
JSON-RPC dispatcher
        |
        +--> authenticate API key -> scoped principal
        |
        +--> tools/list -> only tools the principal can call
        |
        +--> tools/call
                |
                +--> schema validation
                +--> permission check
                +--> timeout + retry wrapper
                +--> tool handler
        |
        v
SQLite audit_events
```

## Quickstart

No third-party packages are required.

```bash
python3 -m unittest discover -s tests -v
python3 -m mcp_tool_server.cli demo
```

The demo shows a successful read-only call, a denied write call, an authorized ticket creation, and a retried exchange-rate lookup. It also prints the audit trail.

### HTTP

```bash
python3 -m mcp_tool_server.cli serve --host 127.0.0.1 --port 8001
```

```bash
curl -s http://127.0.0.1:8001/mcp \
  -H 'content-type: application/json' \
  -H 'authorization: Bearer demo-read-key' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search_docs","arguments":{"query":"scoped permissions"}}}'
```

### stdio

```bash
MCP_API_KEY=demo-read-key python3 -m mcp_tool_server.cli stdio
```

An MCP client can use this command as a stdio server:

```json
{
  "mcpServers": {
    "portfolio-tools": {
      "command": "python3",
      "args": ["-m", "mcp_tool_server.cli", "stdio"],
      "env": {"MCP_API_KEY": "demo-read-key"}
    }
  }
}
```

## Tools

| Tool | Scope | Purpose |
| --- | --- | --- |
| `search_docs` | `read:docs` | Search the local markdown docs |
| `list_tickets` | `read:docs` | List tickets from SQLite |
| `get_weather` | `read:weather` | Return deterministic weather data |
| `get_exchange_rate` | `read:rates` | Return a rate; `simulate_failures` exercises retries |
| `create_ticket` | `write:tickets` | Create an open ticket |

## Authentication

The demo keys are intentionally fake:

```text
demo-read-key   -> read:docs, read:weather, read:rates
demo-write-key  -> read scopes + write:tickets
admin-key       -> *
```

Override them with JSON:

```bash
export MCP_API_KEYS='{"read-key":["read:docs"],"write-key":["read:docs","write:tickets"]}'
```

Do not ship the demo keys. In production, put the server behind TLS, use OAuth or short-lived credentials, and keep admin scopes off public endpoints.

## Audit log

Every request writes an `audit_events` row with:

- request ID, method, and tool name
- actor key ID and whether permission was granted
- arguments, result or error, and latency
- timestamp

Denied calls are recorded too, which makes permission regressions visible.

## Tests

The suite covers:

- initialize, tools/list, and tools/call
- scope filtering and permission denial
- schema validation failures
- ticket creation and audit persistence
- transient retry behavior
- handler timeouts
- HTTP 401 and 400 responses
- stdio-compatible notification handling

```text
Ran 14 tests ... OK
```

## Limitations and next steps

- Replace the demo key map with OAuth resource-server validation.
- Add the MCP resources and prompts surfaces, not just tools.
- Add SSE or streamable HTTP transport.
- Use a migration tool instead of creating tables at startup.
- Add per-key rate limits and idempotency keys for write tools.
- Add OpenTelemetry spans for tool latency and error rate.

## Sources

- [MCP specification, 2025-06-18](https://modelcontextprotocol.io/specification/2025-06-18)
- [MCP server concepts](https://modelcontextprotocol.io/docs/learn/server-concepts)
- [JSON-RPC 2.0 specification](https://www.jsonrpc.org/specification)
