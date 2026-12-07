# server/ — the engine API

- `app.py` — Starlette app. `Hub.handle(method, params, source)` implements every API
  method (see [docs/engine-api.md](../../../../docs/engine-api.md)). WebSocket `/ws`
  requires `?token=` matching `~/.layercad/server.json`; `client=mcp` marks AI calls so
  the app gets `focus` events. Writes are confined to the workspace. A watcher broadcasts
  `file_changed`. `/` serves the built app with the token injected.
- `pool.py` — `Worker`: a spawned process that owns an `Engine`. Calls have a timeout;
  on timeout or crash the process is killed and restarted. Memory limit is best effort
  (ignored on macOS).

## Security model

Model files are code. They never run in the server process: they run in the worker
(`pool.py`), which on macOS is in the OS sandbox (`sandbox.confine_process`: no network, writes
only to the models folder, cache and temp, no programs outside Python and /Applications, no
launching apps). The worker can ask its parent for two Bambu Studio jobs only
(`Worker._host_job`), because Bambu's command line can't run sandboxed.

The token stops other websites in your browser from reaching the local server; `LocalOnly`
refuses requests that don't name the server by a local host name and WebSockets from non-local
pages, so DNS rebinding can't read the page that carries the token. Still to do: an OS
sandbox on Linux and Windows, and per-call memory limits on macOS. See [SECURITY.md](../../../../SECURITY.md).
