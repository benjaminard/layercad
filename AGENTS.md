# AGENTS.md — working on LayerCAD

Read this first if you are an AI coding agent (Claude Code, Codex, Cursor, …) or a human
who wants to make a change quickly and correctly. `CLAUDE.md` points here.

## The 60-second map

```
engine/                     Python package `layercad` (uv project, Python 3.12)
  src/layercad/
    api/        Params, Scene, Body           — what every model returns
    backends/   run model files -> Scene      — build123d today; OpenSCAD next
    scene/      tessellation + PNG renderer   — B-rep -> triangles, pictures for the AI
    checks/     print checks -> Findings      — overhang, walls, cavity, gaps, ...
    strength.py will it hold? finite-element estimate of the part as printed
    sandbox.py  what model code may do (no network, programs or file writes)
    evalgeom.py geometry questions for evals and drawings (fits inside? hole spacing? lean?)
    export/     3MF (Bambu/Orca), STL, STEP
    lib/        the print layer for model authors: holes, fits, threads, joints, placement,
                selectors, text, magnets, remix (import), split, frameworks (Gridfinity, SKADIS)
    support/    make_support_free: orientation search (+strength), teardrop/gusset fixes
    reference/  sizes.toml real-world dimensions; size(), find()
    history.py  version history of model files (undo)
    evals.py    score a model against an eval task (evals/)
    codeedit.py safe ast-based edits to model source (orientation, fix lines)
    profiles/   printer + material data (TOML) and the active-profile context
    config.py   user settings (~/.layercad/config.toml) and the models folder (~/LayerCAD)
    setup_claude.py  `layercad setup claude`: registers the MCP server with Claude
    ui/ starters/    COPIES of app/dist and examples/ shipped in the package — never edit;
                     run scripts/sync-package-assets.sh
    engine.py   every operation (build, render, check, topology, selector, export) behind one cache
    server/     WebSocket JSON-RPC server + sandboxed worker process
    mcp/        MCP server for Claude (wraps the same API)
    cli.py      `layercad` (open app) | setup | config | build | export | serve | mcp
    docs/llms.txt  the modeling guide the AI reads (served by the get_api_docs tool)
  tests/        pytest
app/                        React + TypeScript + Vite UI (Monaco editor, three.js viewer)
desktop/                    LayerCAD.app (Tauri 2 shell + bundled Python); desktop/README.md
examples/                   example models; also used by the tests and shipped as starters
evals/                      eval tasks (requests + checkable expectations), reference solutions, agent runner
scripts/                    sync-package-assets.sh (build app, copy UI + starters into the package)
docs/                       guides, API reference, decisions (ADRs), recipes
```

Every source folder has a `README.md` explaining its files and how to extend it. Read the
one for the folder you're changing.

## Commands

```bash
cd engine && uv sync                       # install
cd engine && uv run pytest -q              # all engine tests (must pass)
cd engine && uv run layercad build ../examples/bracket.py     # build + checks summary
cd engine && uv run layercad serve ../examples                # app at :8765
cd app && npm install && npx tsc -b && npx vite build            # typecheck + build UI
./scripts/sync-package-assets.sh   # after changing app/ or examples/ (a test enforces it)
cd engine && uv build --wheel      # the installable package (UI, starters, profiles inside)
desktop/scripts/build-mac.sh       # LayerCAD.app + .dmg (needs Rust); see desktop/README.md
scripts/set-version.sh X.Y.Z && desktop/scripts/release-mac.sh "notes"   # ship an update
```

## How a request flows

model file (.py) -> `backends.evaluate()` -> `EvalResult(scene, params...)` ->
`Engine` caches it -> `checks.run_checks(scene, profile)` / `scene.render` /
`export.export` -> returned to the app over WebSocket or to Claude over MCP.
Model code always runs in the **worker process** (`server/pool.py`), never in the server.

## Invariants — don't break these

1. **The Scene is the contract.** Every backend returns a `Scene` of `Body`s; every check,
   exporter, renderer and tool consumes only `Scene`. New backends and features plug in there.
2. **One API, two clients.** Anything the app can do goes through `server/app.py`'s
   `Hub.handle`, and the MCP tools call the same methods. Add a capability once, in
   `engine.py` + `Hub.handle`, then expose it in `mcp/server.py` and the app.
3. **Profiles, not constants.** Print-related numbers (overhang limits, walls, fits,
   build volume) come from `profiles.profile()`. Never hard-code 0.4 mm or 45°.
4. **Selectors, not IDs.** Code we generate refers to faces/edges by selector expressions
   (`lib/selectors.py`), verified by evaluation. Never emit `faces()[17]` unless no
   selector exists.
5. **Errors are for the AI.** Raise `ModelError` / `ValueError` with what went wrong,
   where (line), and what to try. Check findings carry a `hint`.
6. **Model files stay plain Python** and work without the app (`layercad build`).
7. **Never bundle slicer data.** Bambu/Orca presets are read from the user's install
   (`export/bambu_presets.py`).
8. **Units are millimetres, Z is up, the bed is XY.**
9. **Nothing depends on the repo checkout at runtime.** Installed users have only the
   package: find files with `importlib.resources`, settings with `config.py`, never
   `Path(__file__).parents[...]` into the repo (except the dev fallback in `config.ui_dir`).
10. **Model code runs only in the sandboxed worker** (`server/pool.py`), never in the server,
   the MCP server or the CLI. Don't loosen `sandbox.macos_profile` to make a feature work:
   if something can't run sandboxed (Bambu Studio's CLI), add a narrow job to
   `Worker._host_job` that takes plain arguments and runs no model code. New server routes
   stay behind `LocalOnly` and the token. See SECURITY.md.

## Recipes (step-by-step, with the exact files to touch)

| Task | Recipe |
|---|---|
| New print check | [docs/recipes/add-a-print-check.md](docs/recipes/add-a-print-check.md) |
| New library feature (hole type, joint, thread…) | [docs/recipes/add-a-library-feature.md](docs/recipes/add-a-library-feature.md) |
| New model language / backend (OpenSCAD, CadQuery, STL import) | [docs/recipes/add-a-backend.md](docs/recipes/add-a-backend.md) |
| New export format or slicer dialect | [docs/recipes/add-an-exporter.md](docs/recipes/add-an-exporter.md) |
| New MCP tool / engine operation | [docs/recipes/add-an-mcp-tool.md](docs/recipes/add-an-mcp-tool.md) |
| New printer or material | [docs/recipes/add-a-printer-or-material.md](docs/recipes/add-a-printer-or-material.md) |
| New app panel or viewer feature | [docs/recipes/add-an-app-feature.md](docs/recipes/add-an-app-feature.md) |

## Definition of done for any change

- `uv run pytest -q` passes; new behaviour has a test (a known-good and a known-bad case
  for checks).
- If the change is visible to model authors: update `engine/src/layercad/docs/llms.txt`
  (the AI's guide) and `docs/modeling-guide.md`.
- If it adds an engine operation: document it in `docs/engine-api.md` and, if exposed to
  Claude, `docs/mcp.md`.
- Update the folder's `README.md` and [ROADMAP.md](ROADMAP.md) (move items to Done, add
  known issues you found).
- UI changes: `npx tsc -b` passes and you looked at it running.
- Changed `app/` or `examples/`: run `scripts/sync-package-assets.sh` and commit the copies.
- User-facing change: try it as a user would (`uv tool install` the wheel, `layercad`,
  `layercad setup claude`), and update `docs/getting-started.md`.

## Lessons built in (every real-model test turns its lessons into code)

When a real model teaches something, make the software enforce it (a check, a library
function, a tool, a guide rule), add a test, and add a row here.

| Learned on | Lesson | Built in as |
|---|---|---|
| Hot Wheels garage | Passed build checks, failed at export (hole in the fine mesh) | watertight check also runs at export resolution |
| Two-story garage | Ramp collided with wall trim; found by hand | `assembly` check (pieces colliding where placed) |
| Garage | Door swing collisions checked by hand (back doors hit the ramp rails at 10–70°) | `Body(swing=Swing(...))`, `hinge_swing()`, `swing` check (turns the body through its range) |
| Two-story garage | Eight pieces piled on one plate; one in the purge corner | multi-plate 3MF export; printers' `bed_exclude` zones |
| Two-story garage | Assembled preview shown dropped on the bed | viewer Assembled / Print plate; `render_views(layout=)` |
| Two-story garage | Checking the app needed screen control | `app_snapshot(view=)` MCP tool (can switch to the plate view) |
| Garage door | Roll-up door built by hand | `rollup_door` / `rollup_track`, `max_flex_strain` per material |
| Two-story garage | Ramp's hook tab started in mid-air; Bambu called it a floating region | `island` check; counts as needing supports; 3MF turns supports on per piece |
| Two-story garage | Planner found the fix but couldn't patch Bodies built in a loop | `print_orientations = {piece: rot}` fallback; planner skips pieces that are fine |
| Garage export | Bambu Studio found problems only after the file was opened | slicer in the loop: `slice_check`, export reports time/grams/supports (OrcaSlicer CLI with Bambu's presets) |
| Garage | 92 mm lintel too wide to bridge | guide: flat-printed door panels in slots |
| Garage | Plane.YZ extrude went the wrong way | guide: always pass `dir=` |
| Garage | Knob floating 0.01 mm off the wall | `fused_gaps`: under 0.05 mm it's "a separate piece floats", with both fixes |
| MV7 stand | Redrawn threads rarely fit | guide: copy mating geometry from the original |
| MV7 stand | 3MF import missing deps / mixed-up parts | lib3mf reader, `remix_parts` |
| MV7 stand | Copied threads fit, but the original's 0.05 mm clearance was far too tight | `MeshPart.loosen_thread` (moves only surface facing the mate, so run-outs don't collide) |
| MV7 prism stand | Stacked twisted parts need phase-matched threads (`threaded_rod`/`tap` mesh at a random angle; an internal IsoThread at the same z is half a turn out) | `thread_stud(z, …)` / `thread_socket(part, z, …)`: turned 180°, socket raised by 80% of its play so facets line up screwed tight, chamfer cut after the teeth (no floating tooth), cone roof (no bridge) |
| P3C / P1P | Preset names differ per printer | presets resolved against Bambu Studio |
| Gear pair eval | No gear library; hand-made involutes bind at the textbook distance | `gear_pair`, `planetary`…: flanks thinned by the sliding fit; tests roll them through the mesh |
| Gear bearing example | Four slider settings broke it, unnoticed | `test_parameters` / `Engine.sweep` tries every parameter's limits |
| Gear pair eval | Hand-made gears meshed with 0.05 mm of gap, unnoticed | `measure_fits` measures every pair of pieces as assembled |
| 236 random settings | Big corner radii made lids collide; M6 keyhole needed support; small planets too tight | fixed, with the failing settings as tests; fuzz new library functions the same way (print pose, checks, `best_hold`) |
| Project box | "As printed" pictures drew every piece on top of the others | `render_views(layout="printed")` uses the 3MF's plate layout |
| Key tag eval | Inlaid letters 0.04 mm apart were called loose pieces | `fused_gaps` skips solids set into a neighbouring body |
| Phone stand eval | The reference leaned at 86 deg, not 65, and scored 100% | functional eval expectations (`holds`, `lean`, `hole_spacing`, …) |
| Daily use | LayerCAD kept opening in a browser though LayerCAD.app was installed | `layercad open` / `open_in_app` use the app whenever it's installed, also from its own Python; MCP instructions tell the AI never to open the local address |
| Towel hook | "Fix orientation" result shown off-screen | plan card under the button, scrolled into view |
| Scan rig (synthetic photos) | A side camera above the object can't measure its height (silhouette rays skim a wedge over flat tops) | rig's side dock is level at object height; `_height` takes min(first, last) footprint crossing; hull capped at that height |
| Scan rig | A top photo alone makes tall things too big, and a level front camera can't trim floor-level slivers | front dock looks down 40 deg; `_on_the_floor` + `_seen_from_above` trim the footprint; never smaller than the object (tested) |
| Scan rig | Printing a two-colour rig shouldn't need an AMS | `Scene(one_color_per_plate=True)`: the 3MF packs each filament on its own plates; marker inlays press in from behind |
| Scan rig | A square socket tilted 50 deg needs support; a dock clamp's flat bar overhangs | `diamond=True` sockets/tenons (33 deg ceilings); tongue under the whole bar; gable-roofed sleeve; `test_scanrig` asserts no supports |
| Scan rig | One photo from above found nothing: the carve slab was thinner than the coarse step | `_carve` always keeps one layer; with a known height the slab sits at the object's top |
| First agent eval run | 5 of 34 "failures" were good designs (wedge nameplate, scooped bin) that the tests were too strict for | expectations test the job, not one shape; render every miss before blaming the agent |
| Agent eval run | Scores alone hid where the agent struggled; a plan usage limit scored 31 tasks 0% | `run_agent.py` records tool calls and build errors per task and stops at a usage limit |
| Jar lid eval | `cap - neck` with `cap = neck + cylinder` left paper-thin slivers that printed as mid-air islands | `MeshPart` booleans drop separate bits under 0.05 mm^3; `loosen_thread` errors say what `d` to try |
| Saucer eval | A 220 mm round tray on an A1 mini needs cuts both ways; `split_to_fit` gave up | `split_to_fit` cuts across X then Y (or Y then X) when one axis isn't enough |
| Remix eval | The scorer found holes only in B-rep solids, never in remixed STLs | `evalgeom.mesh_holes` slices meshes along X, Y and Z |
| Jar lid eval | The agent took 51 tool calls: probe models to measure the thread, 8 rounds of fit tuning | `MeshPart.find_thread()` measures it, `thread_cutter()` cuts the mating thread with the fit, `as_mesh(shape)` for shape-minus-mesh |
| Fold hook eval | The runner scored a scratch test model the agent saved last | `run_agent.py` scores the model the agent's final answer names first |
| NEMA 17 eval | A 5 mm foot with M5 socket counterbores had no shank left: the heads would pull through, and no check said so | `counterbore` check |
| Fold hook eval | `list_faces` crashed on trimmed cylinder faces (build123d's `Face.radius` is None for them) and tool errors leaked engine tracebacks to the AI | radius read from the OCP surface; MCP errors cut at the traceback |
| Jar lid / towel hook evals | The runner took "your jar" for the model `jar`; a task demanded a param name the request never gave | runner prefers names written as code; prompts name any param the scorer checks |
| MV7 prism stand on MakerWorld | Upload failed ("Please refresh the page and try again") in every browser: our 3MF had preset names only, and Bambu's slicing engine, which MakerWorld runs on uploads, segfaults on that; multi-colour plates then put the prime tower on the model | 3MF carries the complete settings Bambu Studio writes itself (`bambu_presets.project_config`); `bambu_check` slices every plate with Bambu's engine; packing keeps room for the prime tower; `publish_package` checks the 3MF and writes `listing.md` (the MakerWorld form, field by field), STEP, 3:4 cover, `photos/`, LayerCAD credit; `test_3mf_passes_bambus_own_slicer` |
| SKADIS backpack hook | `SKADIS_SLOT`/`SKADIS_BOARD` were in `frameworks.__all__` but not re-exported, so a model drawing its own tabs got NameError | exported from `layercad`; `test_skadis_constants_exported` |
| 2026 ornament | Letters standing on a medallion of another colour were called "moving parts 0.26 mm apart" (the inlay test only matched corners set *into* a body) | `fused_gaps` also counts solids whose underside lies on another body's surface as held; `test_raised_details_on_another_colour_are_held_and_not_weak` |
| 2026 ornament | 1 mm raised lettering with 0.6-0.8 mm strokes was called "weak" (a warning), against the guide's own 0.5 mm text rule | `wall_thickness`: thin walls no taller than `RELIEF_HEIGHT` (2 mm) are "raised details", info only; guide: heavy font for small labels |

## Gotchas we already hit (save yourself the time)

- **A running MCP server keeps the code it started with.** After updating LayerCAD, quit and
  reopen Claude, or its old LayerCAD processes keep the old behaviour.
- **Desktop app:** see desktop/README.md "Gotchas" (hidden WebKit windows don't paint;
  never cache the page; "Connect to Claude" edits your real Claude settings).
- **uv's Python folders are symlinks** (`cpython-3.12-macos-...` -> `cpython-3.12.16-...`):
  copy with `cd "$dir" && pwd -P` first, or you'll modify uv's own Python.

- **Polygon winding:** `extrude(Polygon(...clockwise...), h)` goes *down*. Always pass
  `dir=(0, 0, 1)`. The `cavity` check exists because of this.
- **build123d primitives are centred** by default; use `align=(Align.CENTER, Align.CENTER, Align.MIN)` to sit on the bed.
- **Starlette is 1.x**: use `lifespan`, not `on_startup`.
- **MCP SDK is 2.x**: `from mcp.server.mcpserver import MCPServer, Image` (FastMCP was renamed).
- **multiprocessing uses spawn**: scripts that start the server need an `if __name__ == "__main__":` guard.
- **Bambu Studio** opens our 3MF as "geometry only" unless `Metadata/project_settings.config`
  exists, and its slicing engine (what MakerWorld runs) segfaults unless those settings are
  complete. "The app opens it" is not enough: check with `bambu_check`.
  See [docs/3mf-and-slicers.md](docs/3mf-and-slicers.md).
- **Manifold reports bad meshes through `status()`**, not exceptions; always check it.
- **build123d `scale()` on a located shape** can lose the move; scale first, then move.
- **A tessellated cylinder has a flat strip on top**: decide "flat ceiling" from the whole
  face, not its flattest triangle.
- **Library warnings** (`warnings.warn`) are captured per build and shown with the model's
  line number: use them for "this works but is risky" messages.
