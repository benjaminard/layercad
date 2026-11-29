# printwright (engine package)

The Python package behind everything. `from printwright import *` gives model authors
build123d plus the print layer; the rest of the package builds, checks, renders and
exports models, and serves them to the app and to AI assistants.

| Folder / file | What it is |
|---|---|
| [api/](api/README.md) | `Params`, `Scene`, `Body` — the contract every model returns |
| [backends/](backends/README.md) | Run a model file and get a Scene (build123d today) |
| [scene/](scene/README.md) | Tessellation (B-rep → triangles) and the PNG renderer |
| [checks/](checks/README.md) | Print checks → Findings |
| [export/](export/README.md) | 3MF (Bambu/Orca project), STL, STEP |
| [lib/](lib/README.md) | Print layer for model authors: holes, fits, threads, joints, placement, selectors |
| [profiles/](profiles/README.md) | Printer and material data, the active profile |
| [server/](server/README.md) | WebSocket API server and the sandboxed worker |
| [mcp/](mcp/README.md) | MCP server for Claude |
| `engine.py` | All operations behind one cache: build, meshes, render, check, topology, selector, export |
| `cli.py` | `printwright serve / mcp / build / export` |
| `docs/llms.txt` | The modeling guide the AI reads via `get_api_docs`. Keep it in sync with `lib/` and `api/`. |
| `__init__.py` | Public API: re-exports build123d and the print layer. Anything model authors use must be exported here. |

## engine.py in one paragraph

`Engine` takes a `ModelRef` (path, optional unsaved code, param overrides, printer,
material, nozzle). `_build()` hashes the ref, evaluates through `backends.evaluate` with
the right profile active, and keeps the last 8 results. Every public method (`build`,
`meshes`, `render`, `check`, `topology`, `selector`, `export`) reuses that cache, so
asking for a build, then a render, then an export evaluates the model once. `export()`
always runs print checks first and refuses on errors unless `force=True`.
To add an operation see [docs/recipes/add-an-mcp-tool.md](../../../docs/recipes/add-an-mcp-tool.md).
