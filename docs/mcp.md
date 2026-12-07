# LayerCAD for AI assistants (MCP)

## Setup

```bash
layercad setup claude          # Claude Code (user scope) + Claude desktop app
layercad setup claude --dry-run / --remove
```

It runs `claude mcp add --scope user` when the Claude Code CLI exists, otherwise edits
`~/.claude.json`; for the desktop app it edits `claude_desktop_config.json`. The server
command is the absolute path of the installed `layercad` executable plus `mcp`, because GUI
apps don't have your shell's PATH. Files are backed up as `*.layercad-backup`.

If the LayerCAD app is running, tools go through it and the app follows along live;
otherwise the engine runs headless on the models folder (`layercad config workspace`,
default ~/LayerCAD; `LAYERCAD_WORKSPACE` overrides). Contributors: the repo's `.mcp.json`
defines `layercad-dev`, which runs the checkout's code on `examples/`.

## Tools

Models are referred to by name: `"hook"` means `hook.py` in the models folder.

| Tool | Does |
|---|---|
| `get_api_docs` | The modeling guide (also the `layercad://guide` resource). Call first. |
| `list_models` | Models in the folder, plus the default printer and material |
| `list_printers_and_materials` | Valid `printer=` / `material=` ids |
| `read_model(name)` | Source of a model |
| `write_model(name, code, params?)` | Write, build, return sizes + errors + print checks |
| `build_model(name, params?, printer?, material?)` | Build and report |
| `render_views(name, params?, views?)` | PNG views with sizes and hole diameters; print problems in orange; cuts with `section:x`, `section:z=4` |
| `list_faces(name, body?)` / `list_edges(...)` | Geometry with ready-to-paste selectors |
| `check_print(name, params?, printer?, material?)` | Print checks only |
| `export_model(name, format=3mf, out?, ...)` | 3MF / STL / STEP into `exports/`; checks first |
| `lookup_size(query)` | Real-world sizes (batteries, boards, IKEA, hardware…) with how sure each is |
| `import_model(file_path, name?)` | Copy an STL/3MF/OBJ/STEP into the models folder and create a remix model |
| `list_history(name)` | Earlier versions (saved before every change by you, Claude, a fix, or an outside editor) |
| `restore_version(name, version?)` | Undo: restore a version (default: undo the last change); the current one is kept |
| `open_in_app(name)` | Show the model in the app (starts the app if needed) |
| `strength_check(name, params?)` | Stress simulation: how many kg break it, where, and a stress picture |
| `measure_fits(name, params?)` | Gaps between pieces as assembled, named as fits |
| `publish_package(name, title=, description=, tags=, category=, license=, profile_title=, profile_description=)` | a folder ready for MakerWorld: 3MF checked with Bambu's own slicer, STEP + STLs, covers, `listing.md` (every form field, ready to paste); the AI writes the listing (uploads nothing) |
| `test_parameters(name)` | Builds and checks the model at every parameter's limits and options |
| `open_in_slicer(name, slicer?)` | Export a 3MF and open it in Bambu Studio / OrcaSlicer / PrusaSlicer |

Errors come back as readable messages (e.g. "no model 'x' in ~/LayerCAD").

## Prompt

`design_part(request)`: an MCP prompt (in Claude Code: type `/` and pick it) that turns a
plain-language request into a design brief: it asks for missing requirements (what it
fits, sizes, loads, printer, colours, what to make adjustable), then runs the loop below.

## The loop that works

1. `get_api_docs` once.
2. `write_model` → read errors (they include line numbers and hints).
3. `render_views` → actually look; compare with the request.
4. `list_edges` / `list_faces` to target fillets, holes, features.
5. Fix until `check_print` has no errors or warnings you can't justify.
6. `export_model` (3MF for multi-colour), or `open_in_slicer` when the user wants to print.

## Prompts that work well

"A wall hook for 8 mm towels, two M4 countersunk screws, PETG, print it on its back."
Say the printer and material if not a Bambu P1S with PLA. Ask for parameters you'll want
to tweak later ("make the rod size a parameter").
