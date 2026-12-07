# Engine API

The engine server (`layercad serve`, `engine/src/layercad/server/app.py`) speaks
JSON-RPC over a WebSocket at `ws://127.0.0.1:<port>/ws?token=<token>&client=<app|mcp>`.
The port and token are in `~/.layercad/server.json` (mode 600). The app and the MCP
server both use this API. The server refuses HTTP requests whose Host isn't 127.0.0.1,
localhost or ::1 (403), and WebSockets whose Origin, when sent, isn't one of those (see
SECURITY.md).

Request: `{"id": 1, "method": "build", "params": {...}}`
Reply: `{"id": 1, "result": ...}` or `{"id": 1, "error": {"message": "..."}}`
Events (no id): `{"event": "file_changed", "path": "...", "by": "mcp"?}` and
`{"event": "focus", "model": {...}, "by": "mcp"}`.

## The model reference

Most methods take `model`:

```json
{"path": "bracket.py", "code": "optional unsaved source", "params": {"width": 50},
 "printer": "bambu_p1s", "material": "pla", "nozzle": 0.4}
```

Relative paths resolve against the workspace, and a bare name means a `.py` file ("hook" → `hook.py`). A model that doesn't exist is an error unless `code` is given. Calls with `client=mcp` broadcast a
`focus` event so the app shows the model the AI is working on.

## Methods

| Method | Params | Result |
|---|---|---|
| `info` | — | `{workspace, version, printer, material}` (defaults from the user's config) |
| `profiles` | — | `{printers: {id: {name, build_volume, nozzles}}, materials: {id: {name, max_overhang_deg}}}` |
| `list_models` | — | relative paths of `.py` / `.scad` files in the workspace |
| `read_model` | `path` | `{path, code}` |
| `write_model` | `path, code` | `{path, bytes}`; confined to the workspace; emits `file_changed` |
| `focus` | `model` | tells the app to show a model |
| `import_file` | `filename, data_base64, name?` | `{model, file}`: saves to `imports/` and creates `<name>.py` that loads it with `remix()` |
| `history` | `path` | `{versions: [{id, time, by, note, lines}]}`, newest first |
| `history_read` | `path, version` | `{code}` of a saved version |
| `restore` | `path, version` | puts a version back (saving the current one first); emits `file_changed` |
| `build` | `model, checks?` | `{ok, params, values, bodies, warnings, logs, build_seconds, checks, checks_summary, summary}` or `{ok: false, error: {kind, message, line, hint, trace}, summary}` |
| `meshes` | `model, quality?` | `{bodies: [{name, color, filament, role, positions, indices, face_ids, edges}]}` — base64 little-endian float32 / uint32 |
| `open_in_slicer` | `model, slicer?, force?` | exports `exports/<model>.3mf` and opens it in the printer's slicer; like `export` plus `opened_in` |
| `sweep` | `model` | tries every parameter at its limits: `{tested, broken: [{params, kind, problem}], summary}` |
| `strength` | `model, picture?` | stress simulation of bodies with `fixed`/`loads`: `{bodies: [{factor, breaks_kg, at, across_layers, moves_mm, verdict, png_base64?}], summary}` |
| `fits` | `model` | smallest gap between every two nearby pieces as assembled: `{pairs: [{a, b, gap_mm, overlap_mm3}], summary}` |
| `publish` | `model`, `listing?` | a folder for MakerWorld / Printables: 3MF (checked with Bambu's slicer), STEP, STLs, pictures, `listing.md`, description: `{folder, files, bambu_check, notes, summary}` |
| `render` | `model, views?, size?` | `{png_base64}` — contact sheet with dimensions, check problems painted orange; views include `section:x`, `section:y=12.5` |
| `check` | `model` | `{verdict, profile, findings, summary}` |
| `topology` | `model, body?, kind: faces/edges` | faces/edges with type, size, centre, normal and selector |
| `selector` | `model, body, kind, index` | `{selector, type, area/length, flat}` for one picked face/edge |
| `export` | `model, out?, format?, force?` | `{ok, exported, checks, summary}`; default `exports/<name>.<format>` next to the model; relative `out` goes next to the model |

Finding: `{check, severity, body, message, value, limit, faces, hint}`.

Adding a method: [recipes/add-an-mcp-tool.md](recipes/add-an-mcp-tool.md).
