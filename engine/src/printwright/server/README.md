# server/ — the engine API

- `app.py` — Starlette app. `Hub.handle(method, params, source)` implements every API
  method (see [docs/engine-api.md](../../../../docs/engine-api.md)). WebSocket `/ws`
  requires `?token=` matching `~/.printwright/server.json`; `client=mcp` marks AI calls so
  the app gets `focus` events. Writes are confined to the workspace. A watcher broadcasts
  `file_changed`. `/` serves the built app with the token injected.
- `pool.py` — `Worker`: a spawned process that owns an `Engine`. Calls have a timeout;
  on timeout or crash the process is killed and restarted. Memory limit is best effort
  (ignored on macOS).

## Security model

Model files are code. They never run in the server process. The token stops other
websites in your browser from reaching the local server. Still to do: block network
access from model code, and per-call memory limits on macOS.
