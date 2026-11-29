# 0003 — One API, two clients

**Context.** People and AI assistants work on the same models, often at the same time.

**Decision.** The engine server exposes one JSON-RPC API; the app and the MCP server are
both clients. MCP calls emit `focus` events and file writes emit `file_changed`, so the
app follows the AI live. Without a running server, MCP runs the same `Hub` in-process.

**Consequences.** Features are implemented once (engine + Hub) and exposed twice. The
local server needs authentication (session token) because model files are code.
