.PHONY: test demo serve stdio clean

test:
	python3 -m unittest discover -s tests -v

demo:
	python3 -m mcp_tool_server.cli demo

serve:
	python3 -m mcp_tool_server.cli serve

stdio:
	MCP_API_KEY=demo-read-key python3 -m mcp_tool_server.cli stdio

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -f mcp_tools.db
