# Roadmap and status

**Keep this file current.** When you finish something, move it to Done; when you find a
problem you don't fix, add it to Known issues. It's how the next person (or AI session)
picks up where you stopped.

Last updated: 2026-11-29.

## Done

- Engine core: `Params`, `Scene`/`Body`, build123d backend with line-numbered errors and hints.
- Profiles: Bambu P1S, X1C, A1, A1 mini, generic FDM; PLA, PETG, ABS/ASA, TPU with fits.
- Print layer (`lib/`): ISO screw holes (clearance/close/tap, socket and countersunk heads),
  heat-set insert holes, nut traps, `hole(d, fit=...)`, `on(face, at=)`, `face(part, facing, pick)`,
  `top`/`bottom`, verified selector generation.
- Threads: `threaded_rod` (ISO coarse M3–M36 or custom d/pitch), `tap` (internal), FDM clearance.
- Joints: print-in-place `pin_hinge`, `snap_hook`, `peg`.
- Print checks: watertight, build volume, overhang (with bridges, reach, neighbour support),
  wall thickness (walls vs layers, parallel-wall test), sealed cavity, bed contact,
  overlapping colours, print-in-place gaps (fused_gaps); small harmless items merged.
- Export: Bambu project 3MF (verified in Bambu Studio 2.09 GUI: opens as project, colours on
  filament slots, slices in two colours), STL, STEP with names/colours.
- Headless renderer (PNG views with check highlights).
- Engine server (token auth, workspace confinement, file watching, live events) + sandboxed worker.
- MCP server with 10 tools; works through a running server (app follows live) or headless.
- CLI: `serve`, `mcp`, `build`, `export`.
- App: editor with live preview from unsaved code, sliders, face/edge picking → selector,
  one-click Fillet / Chamfer / Hole-here, print-check panel with hover highlight,
  overhang view, export buttons, follows Claude's MCP edits.
- Examples: bracket, coaster (2 colours), hinge (print-in-place), jar (threads, 2 objects), fit_test.
- Normal-user install: `uv tool install git+…#subdirectory=engine` gives a `layercad` command
  with the app bundled; `layercad` opens the app (reuses a running one, finds a free port);
  `~/LayerCAD` models folder with starters; `~/.layercad/config.toml` (workspace, printer,
  material via `layercad config`); `layercad setup claude` registers Claude Code + Claude
  desktop app; build/export by model name; exports to `exports/`.
- MCP: models by name, `open_in_app`, `open_in_slicer`, `list_printers_and_materials`,
  `layercad://guide` resource, readable tool errors, reconnects when the app starts/stops.
- Support-free printing: support verdict in every check report; strict `support_free`
  setting (config, app toggle, MCP); print orientation (`print_orientation` /
  `Body(orientation=)`) used by checks, export, renders and viewer; best-orientation
  search (support/orient.py); fixes: teardrop (`teardrop()`, `hole(teardrop=True)`),
  gussets via inside-corner chamfer, advice for bottom fillets; engine `support_free`,
  MCP `make_support_free`, app badge + "Make support-free" panel + Teardrop button;
  selector code uses each body's real variable name. Bridges now require support at both
  ends; tessellated cylinders no longer count as flat ceilings.
- Tests: 35 pytest tests (incl. support-free: verdict, bridges, orientation, teardrops, code patching, end to end) (engine, checks, export structure, server security, threads/joints fit).

## Next (in rough order)

0. **Real-user trial** — install from GitHub, `layercad setup claude`, design and print
   something through Claude from an unrelated folder; fix every rough edge found.
1. **Constraint 2D sketcher** — planegcs (PyPI `planegcs` for headless, npm `@salusoft89/planegcs`
   in the app); sketches saved as readable code (points + constraints); extrude/revolve.
2. **OpenSCAD backend** — `.scad` files via the OpenSCAD CLI (nightly, Manifold) with BOSL2
   bundled; produces mesh Bodies; params from the OpenSCAD customizer syntax.
3. **Python autocomplete in the editor** — basedpyright language server proxied by the engine.
4. **Slicer in the loop** — headless slicing for real time/filament/support numbers
   (Bambu CLI currently segfaults on our files; try OrcaSlicer CLI, or full flattened presets).
5. **OrcaSlicer and PrusaSlicer** 3MF verification; Orca dialect check.
6. **Evals** — `evals/`: plain-language part requests scored automatically (builds,
   watertight, passes checks, dimensions); run against CADGenBench too; track over time in CI.
7. **Desktop app** — Tauri shell with bundled Python (uv / python-build-standalone);
   signed + notarized on macOS; Windows/Linux from the same build.
8. More library: text/emboss helpers, teardrop holes, ball joints, living hinges, gears
   (bd_warehouse), Gridfinity, magnets; auto-orient; plate layout; splitting big parts.
9. Import STL/3MF/STEP for remixing (mesh Bodies via a backend).
10. Browser-only demo (OCP compiled to WebAssembly) — no foundation changes needed.

## Known issues

- Support-free: a teardrop where two holes cross leaves a sub-0.1 mm sliver (reported as
  a small-details warning); gusset fix only for straight inside corners.

- Bambu filament slot 2+ shows as "(file.3mf)" instead of the preset name; values are correct.
- Bambu Studio CLI `--slice` segfaults on our 3MF (GUI fine).
- Jar example: thread run-out ends are thinner than a layer (reported as a small-detail warning).
- macOS ignores the worker's memory limit (`RLIMIT_AS`); the timeout is the real backstop.
  Network access from model code is not blocked yet.
- Selectors assume the user's shape variable is named `part`.
- `describe_faces`/`describe_edges` list at most 60/80 items for the AI.
- Single worker process: builds are serialized.
- Not on PyPI yet (repo is private), so installs come from GitHub.
- `layercad setup claude` without the `claude` CLI edits ~/.claude.json directly; Claude
  Code may rewrite that file while running, so restart Claude afterwards.
- `open_in_slicer` / `open_in_app` tested on macOS only.
