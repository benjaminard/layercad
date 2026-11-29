# mcp/ — LayerCAD for AI assistants

`server.py` defines an MCP server (Python MCP SDK 2.x, `MCPServer`) with tools that call
the engine API. If `~/.layercad/server.json` points to a running engine it connects
over WebSocket (so the app follows along live); otherwise it runs a `Hub` in-process.

Tools, setup and the recommended AI loop are documented in [docs/mcp.md](../../../../docs/mcp.md).
Adding a tool: [docs/recipes/add-an-mcp-tool.md](../../../../docs/recipes/add-an-mcp-tool.md).

Models are referred to by name ("hook" → hook.py). `_engine()` re-checks for a running app
on every call, so starting or closing the app mid-conversation just works. Engine errors are
re-raised as `ToolError` with a readable message. `open_in_app` starts the app (detached)
when it isn't running; `open_in_slicer` exports a 3MF and opens it with the OS.

Tool outputs are written for a model to read: short text summaries first (`summary`),
images where seeing helps (`render_views`), selectors ready to paste.
