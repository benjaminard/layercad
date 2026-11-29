# mcp/ — Printwright for AI assistants

`server.py` defines an MCP server (Python MCP SDK 2.x, `MCPServer`) with tools that call
the engine API. If `~/.printwright/server.json` points to a running engine it connects
over WebSocket (so the app follows along live); otherwise it runs a `Hub` in-process.

Tools, setup and the recommended AI loop are documented in [docs/mcp.md](../../../../docs/mcp.md).
Adding a tool: [docs/recipes/add-an-mcp-tool.md](../../../../docs/recipes/add-an-mcp-tool.md).

Tool outputs are written for a model to read: short text summaries first (`summary`),
images where seeing helps (`render_views`), selectors ready to paste.
