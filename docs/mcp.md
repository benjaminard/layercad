# LayerCAD for AI assistants (MCP)

## Setup

**Easiest:** open this repository in Claude Code. The checked-in `.mcp.json` registers
the `layercad` server (approve it when asked); it works on `examples/` by default — change
`LAYERCAD_WORKSPACE` in `.mcp.json` to point at your own models folder.

Claude Code from anywhere (CLI):
```bash
claude mcp add layercad -- uv run --project /path/to/layercad/engine layercad mcp
```
Claude Desktop (`claude_desktop_config.json`):
```json
{"mcpServers": {"layercad": {"command": "uv",
  "args": ["run", "--project", "/path/to/layercad/engine", "layercad", "mcp"],
  "env": {"LAYERCAD_WORKSPACE": "/path/to/your/models"}}}}
```
If the app is running (`layercad serve <folder>`), tools go through it and the app
follows along live; otherwise the engine runs headless in the MCP process, using
`LAYERCAD_WORKSPACE` (default: current directory).

## Tools

| Tool | Does |
|---|---|
| `get_api_docs` | Returns the modeling guide (`llms.txt`). Call first. |
| `list_models` | Model files in the workspace |
| `read_model(path)` | Source of a model |
| `write_model(path, code, params?)` | Write, build, return sizes + errors + print checks |
| `build_model(path, params?, printer?, material?)` | Build and report |
| `render_views(path, params?, views?)` | PNG views (iso/front/right/top default); problems in orange |
| `list_faces(path, body?)` / `list_edges(...)` | Geometry with ready-to-paste selectors |
| `check_print(path, params?, printer?, material?)` | Print checks only |
| `export_model(path, out, params?, printer?, material?, force?)` | 3MF / STL / STEP; checks first |

## The loop that works

1. `get_api_docs` once.
2. `write_model` → read errors (they include line numbers and hints).
3. `render_views` → actually look; compare with the request.
4. `list_edges` / `list_faces` to target fillets, holes, features.
5. Fix until `check_print` has no errors or warnings you can't justify.
6. `export_model` to `.3mf` for multi-colour prints.

## Prompts that work well

"A wall hook for 8 mm towels, two M4 countersunk screws, PETG, print it on its back."
Say the printer and material if not a Bambu P1S with PLA. Ask for parameters you'll want
to tweak later ("make the rod size a parameter").
