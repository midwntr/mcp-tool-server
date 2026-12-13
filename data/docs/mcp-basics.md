# MCP basics

The Model Context Protocol, or MCP, standardizes how an AI client discovers and calls external capabilities. A server exposes tools, resources, and prompts through JSON-RPC 2.0 messages.

A tool has a name, a description, and a JSON Schema for its input. The client lists tools with tools/list and invokes one with tools/call. The server returns content blocks and an isError flag.

MCP is transport-agnostic. The same server logic can be exposed over stdio, HTTP, or server-sent events. Authentication and authorization belong at the transport and server boundary, not inside the model prompt.
