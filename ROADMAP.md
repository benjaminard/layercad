# Roadmap and status

**Keep this file current.** When you finish something, move it to Done; when you find a
problem you don't fix, add it to Known issues. It's how the next person (or AI session)
picks up where you stopped.

Last updated: 2026-12-07 (0.1.12 released: 0.1.11's security pass plus the ornament check fixes; repo is public: github.com/benjaminard/layercad, see Done). Scan rig (docs/scan-rig.md) is built and tested on synthetic
photos only: print it and scan with real iPhone photos next; the MakerWorld listing waits
for the owner's go-ahead. Still to do: look at the new app controls on screen (Known
issues, first item). Worth printing first: the fit gauge, then `gear_bearing` and
`flexi_fish`, whose gaps are measured in software but haven't been printed.

## Done

- Checks after the 2026 ornament: raised relief on another colour's body is held (no
  "moving parts"), and low relief (<= 2 mm) with sub-2-perimeter strokes is an info note.
- Engine core: `Params`, `Scene`/`Body`, build123d backend with line-numbered errors and hints.
- Profiles: Bambu P1S, X1C, A1, A1 mini, generic FDM; PLA, PETG, ABS/ASA, TPU with fits.
- Print layer (`lib/`): ISO screw holes (clearance/close/tap, socket and countersunk heads),
  heat-set insert holes, nut traps, `hole(d, fit=...)`, `on(face, at=)`, `face(part, facing, pick)`,
  `top`/`bottom`, verified selector generation.
- Threads: `threaded_rod` (ISO coarse M3–M36 or custom d/pitch), `tap` (internal), FDM clearance.
- Phase-matched stacking threads (2026-11-29, from the MV7 prism stand's twisted
  extensions): `thread_stud(z, …)` / `thread_socket(part, z, …)` mesh at the same joint z,
  so stacked parts line up at their modelled angle when screwed tight.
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
- Ready to be public (2026-12-06): history scanned for secrets (none; commits use the
  GitHub noreply address); the server refuses non-local Host names and WebSockets from
  non-local pages (DNS rebinding could read the token from `/`); on macOS the worker, CLI
  build/export and eval scoring run model code in the OS sandbox (`sandbox.confine_process`:
  no network, writes only to models/exports/cache/temp, no programs outside Python and
  /Applications, no LaunchServices/AppleEvents); Bambu Studio's CLI, which aborts in the
  sandbox, runs in the parent via `Worker._host_job`; Vite updated (dev-server advisory);
  SECURITY.md. Made public the same day, with private vulnerability reporting, Dependabot
  alerts and fixes, and secret scanning with push protection on.
- Tests: 35 pytest tests (incl. support-free: verdict, bridges, orientation, teardrops, code patching, end to end) (engine, checks, export structure, server security, threads/joints fit).
- Swing check (2026-11-29, from the garage's back doors hitting the ramp): `Body(swing=
  Swing(origin, direction, range, step))`, `hinge_swing(d, range)` for pin_hinge's moving
  leaf; `swing_collisions` turns each hinged body through its range in the assembled scene
  and reports the obstacle, the angles and the free range (runs in build_model/check_print).

## Next, in order of importance

Goal: the best tool for designing printable parts with AI. Items marked (wishlist) came
from Ben's wishlist on 2026-11-29.

### Tier 1: quality foundation (makes everything after it measurably better)

1. **AI evals + requirement briefs.** MOSTLY DONE: 34 tasks with reference solutions (CI
   scores them 100%), functional expectations (`evalgeom.py`: holds, hole_spacing, lean…),
   `layercad eval`, `evals/run_agent.py`, MCP prompt `design_part`.
   First real agent run 2026-12-05 (Claude Code, default model): 98% on 34 tasks; the
   misses were over-strict tests, fixed. 2026-12-06: 8 harder tasks (remix an STL, a lid
   for a downloaded jar, a fold-away hook that must swing 90 deg, a 220 mm saucer on an A1
   mini, scan-rig photos -> bin, parametric comb, 3-colour sign), tasks can start from
   fixture files, runner records tool calls/errors. First full run: 98.9% on 42 tasks, 39 perfect,
   ~$16 of usage (evals/results/2026-12-06-full.json). What the runs taught LayerCAD:
   find_thread / thread_cutter / as_mesh (jar lid 51 tool calls -> 9), two-way
   split_to_fit, sliver-free mesh booleans, a counterbore check, list_faces on trimmed
   cylinders, clean tool errors, Pi board thickness/part heights in sizes. After re-running
   the three misses: 100% on all 42. Next: harder tasks still (imperial threads,
   multi-part kits with fits, a real-photo scan once the rig is printed).
   Original plan: `evals/`: ~30 plain-language requests scored
   automatically (builds, watertight, checks pass, dimensions, no supports), run in CI.
   Plus an MCP prompt `design_part` that asks the right questions (what it attaches to,
   key dimensions, load, printer, material, colours) so requests produce great results.
   (wishlist: easy way to input requirements)
2. MOSTLY DONE (strength-aware orientation; slicer in the loop via OrcaSlicer's CLI with
   Bambu's presets: `slice_check`, time/grams/cost/supports per piece in every export;
   Bambu's own CLI segfaults on macOS. Next: show it in the app, read slicer warnings,
   slice multi-colour objects with their filaments): **Quality gate every time.** Slicer in the loop (OrcaSlicer CLI or fixed Bambu CLI) for
   real time/filament/support/slicer errors; a one-page preflight report; strength-aware
   orientation (layers not split by the load, e.g. hooks). (wishlist: check system,
   best prints possible)
3. PARTLY DONE (intents -> walls/infill/shells/brim/ironing in the 3MF; ASA, PCTG, PC,
   PLA-CF, PETG-CF, PA-CF; per-part materials not yet): **Print recipe embedded in the 3MF.** Model states intent (strong / flexible /
   cosmetic / fast); LayerCAD picks infill %, pattern, walls, layer height, brim and writes
   them into the project. More materials (PCTG, ASA, PC, PLA-CF, PETG-CF, PA-CF, TPU
   grades) and per-part materials with compatibility checks. (wishlist: embedded infill,
   embedded materials)

3b. DONE 2026-12-02: **Will it hold?** `strength_check` (strength.py): stress simulation of the
   part as printed, and what would help. Next: several load cases, measured strengths per
   filament, and a real break test to calibrate it (nothing has been broken on purpose yet).

### Tier 2: what people actually print

4. DONE (drag-and-drop, `import_model`, `remix()`): **Import, remix and edit.** STL / 3MF / STEP in (drag and drop, `import_model` tool),
   then modify: cut, add holes/features, resize, combine. MakerWorld: no public API and
   its terms don't allow bulk downloading, so the user downloads the file and drops it in
   (we can open the page); keep license and attribution from the 3MF. (wishlist: import
   from file / MakerWorld, edit existing files)
5. **Text, labels and designs.** Emboss/deboss/multi-colour text helpers with stroke
   checks; SVG logos. (wishlist)
6. PARTLY DONE (Gridfinity to the spec, drawer baseplates, bins fitted to objects traced
   from a photo on paper or measured in the printed scan rig; SKADIS mount, sizes table + lookup_size; openGrid/Multiboard,
   Gridfinity lite bins, half-grid and baseplate connectors still to do): **Frameworks and real-world sizes.** Gridfinity, openGrid / Multiboard-style wall grids,
   IKEA Skadis pegboard: helpers that make custom pieces fit the system. A reference
   library of measurements (IKEA Kallax/Alex/Skadis, common devices, batteries, hardware).
   Built from published specs, respecting each project's license. (wishlist)
7. DONE (needs a GUI check of the pause in Bambu Studio): **Magnets and embedded hardware.** `magnet_pocket("6x2")` with press-fit sizes for
   common magnets, captive pockets sealed over during printing, and an automatic
   pause-at-height written into the 3MF so you can drop them in. Same for nuts and
   inserts. (wishlist)
8. MOSTLY DONE (split_to_fit / split_part with sliding dovetails across X/Y and pins across
   Z; multi-plate layout; keyed puzzle joints and joints for curved cuts not yet): **Big parts.** Automatic splitting of anything too big, with strong connectors
   (dovetails, pins, keyed puzzle joints) that work whatever the shapes; plate layout and
   copies. (wishlist: joints to connect multiple pieces)
9. PARTLY DONE (gears and planetary sets, `articulate` flexi links, `ball_joint`,
   `living_hinge`, swing check, fit calibration): **Print-in-place perfection and tolerances.**
   A checker that every moving part is free; a calibration wizard
   that learns your printer's real fits from the fit test and stores them in your
   profile. (wishlist: print in place, tolerances)
10. DONE: **Undo and history for AI edits.** (History panel in the app; `list_history` /
    `restore_version` for Claude; outside edits versioned while the app runs. Headless MCP
    without the app can't see edits made by other editors.) Every change Claude makes is snapshotted; one
    click to compare or roll back. A safety net for "make edits to existing files".

### Tier 3: sharing and reach

11. PARTLY DONE (`publish_package`: a MakerWorld-ready 3MF checked with Bambu's own slicer,
    `listing.md` with every MakerWorld field ready to paste, STEP + STLs, 4:3 and 3:4
    covers, photos/ folder, LayerCAD credit): **Export anywhere.**
    Still to do: a Publish button in the app (no MakerWorld upload API exists, so: make the
    package, open the folder and MakerWorld's upload page); the AI's listing kept in the
    model file; Printables-specific listing; OrcaSlicer and PrusaSlicer exports verified;
    `flush_volumes_matrix` is a flat 280 mm3 (Bambu computes it from the colours); credit
    link: https://github.com/benjaminard/layercad.
12. **Public release** — *repo public (2026-12-06)*. Still to do: publish to PyPI, docs
    site, gallery.
13. **Desktop app** — *partly done (2026-11-29)*: LayerCAD.app for macOS (Tauri 2 +
    bundled Python, .dmg, Connect to Claude, engine lifecycle; desktop/README.md).
    Auto-update done (signed updates from benjaminard/layercad-releases).
    Left: an Apple Developer ID to sign and notarize, engine-only updates, Windows and Linux
    builds, a smaller download (358 MB dmg; trim unused build123d dependencies).
14. **OpenSCAD backend** (`.scad` with BOSL2).
15. **Constraint 2D sketcher** (planegcs; sketches saved as code).
16. **Polish.** Colour picker per body in the app (edits the code); Python autocomplete;
    faster previews (parallel workers); browser demo. (wishlist: preview colour)

### Research (small, alongside)

- **Study MakerWorld's most-liked models**: categories, what makes them popular (no
  supports, print-in-place, multi-colour, clear instructions, print profiles), to decide
  which templates and library parts to build first. Browse public pages by hand; no
  scraping. (wishlist)

### Already done from the wishlist

- Screenshots in Claude without the app: `render_views` returns images to Claude, and
  you can paste photos or screenshots into Claude directly.
- Easy export to Bambu Studio: `open_in_slicer`, and 3MF opens as a project.
- Embedded colours: body colours land on filament slots.
- Tolerances: named fits per printer and material, plus `examples/fit_test.py`.

## Known issues

- App: the cutaway view (Cut X / Y / Z, stencil caps in `Viewer.tsx`) and the "Open in Bambu
  Studio" button were built with the Mac's display off (2026-12-02): typechecked and the
  engine side tested, but nobody has looked at them on screen yet.

- Stacking threads (`thread_stud`/`thread_socket`) work along Z only, stud pointing up
  into a socket in the part above; a sideways or upside-down joint needs its parts built
  upright and rotated afterwards.
- Swing check: one body moves at a time (two doors swinging into each other are each
  checked against the other's closed pose); obstacles thinner than a `step` can slip between
  steps; ~/LayerCAD/garage.py doesn't declare its doors' swings yet.
- Support-free: a teardrop where two holes cross leaves a sub-0.1 mm sliver (reported as
  a small-details warning); gusset fix only for straight inside corners.

- Jar example: thread run-out ends are thinner than a layer (reported as a small-detail warning).
- macOS ignores the worker's memory limit (`RLIMIT_AS`); the timeout is the real backstop.
- OS sandbox for model code is macOS-only. Linux and Windows have just the Python guard,
  which code can switch off; Linux could use Landlock (writes; TCP from ABI 4) next.
- Selectors assume the user's shape variable is named `part`.
- `describe_faces`/`describe_edges` list at most 60/80 items for the AI.
- Single worker process: builds are serialized.
- Not on PyPI yet, so installs come from GitHub.
- Dependabot flags `glib` 0.18 in desktop/src-tauri/Cargo.lock (GTK, Linux-only; Tauri pins
  it). The macOS app never builds it; it clears when Tauri moves to gtk-rs 0.20.
- `layercad setup claude` without the `claude` CLI edits ~/.claude.json directly; Claude
  Code may rewrite that file while running, so restart Claude afterwards.
- `open_in_slicer` / `open_in_app` tested on macOS only.
- The plate packer works in rows of bounding boxes: odd shapes don't nest into each other.
- Real-world tests 2026-11-29: MakerWorld MV7 stand imported and extended with a
  screw-on 1 inch extension (threads copied from the original, zero interference);
  Hot Wheels garage with a roll-up door designed from a description. Neither printed yet.
- MV7 stand threads: the original had 0.05 mm radial clearance (very tight); the model now
  loosens every thread by 0.1 mm per side (0.25 mm total, `thread_clearance` param) with
  `MeshPart.loosen_thread`. Not printed yet; LayerCAD.app needs a rebuild to have it.
