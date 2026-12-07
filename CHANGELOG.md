# Changelog

## 0.1.12

- **Raised lettering in another colour checks out clean.** Letters or icons standing on a
  body of another colour (a name on a medallion) are held by it, so the print check no
  longer calls them "moving parts". Low relief (up to 2 mm tall) with strokes thinner than
  two perimeters is an info note, "raised details", not a weak-wall warning.
- Guide: use a heavy font (`font="Arial Black"`) for small labels.

## 0.1.11

- **Model code runs in the macOS sandbox.** The worker that runs models (in the app, over
  MCP, `layercad build` / `export`, and `layercad eval`) is locked down by the operating
  system: no network, no writes outside the models, export, cache and temp folders, no
  starting programs outside Python and /Applications, no launching apps. The old Python
  guard stays for clear error messages. `LAYERCAD_NO_OS_SANDBOX=1` turns it off.
- **The engine answers only to local pages.** Requests must use 127.0.0.1 / localhost, and
  browser WebSockets must come from a local page, so a website can't use DNS rebinding to
  read the session token.
- SECURITY.md: how model code is fenced in, its limits, and how to report a problem.

## 0.1.10

- **3MFs upload to MakerWorld.** With Bambu Studio installed, the 3MF carries the complete
  settings Bambu Studio saves itself (it had preset names only, which Bambu's slicing
  engine, and so MakerWorld, crashed on: "Please refresh the page and try again").
  Multi-colour plates keep room for the prime tower. Filament slot 2+ show their preset
  names.
- `publish_package` checks the 3MF with Bambu's own slicer and writes `listing.md`:
  MakerWorld's form field by field, ready to paste (the AI writes the title, description,
  tags and print profile text). Also STEP, a 3:4 app cover, a `photos/` folder, and
  LayerCAD credit in the description and the 3MF.

## 0.1.9

- Tighter plate packing: small pieces fill the gaps on earlier plates instead of starting
  a new one (the scan rig drops from 13 plates to 12 on 256 mm beds).

## 0.1.8

- **Scan rig**: a printable photo stage with markers and phone docks (`examples/scan_rig.py`,
  [docs/scan-rig.md](docs/scan-rig.md)). Drop its 2-3 photos on the app (or use the
  `scan_photos` MCP tool) for a fitted bin with every outline and height measured:
  nothing to measure by hand. 111 pieces, no supports, no AMS, fits an A1 mini.
- `scan_photos()`: outlines and heights from rig photos (visual hull, lens solved from the
  markers); pockets come out 0.2-0.9 mm over size, never under.
- `Scene(one_color_per_plate=True)`: each colour on plates of its own, for two-colour
  prints without an AMS.


## 0.1.7

- Gridfinity to the spec (gridfinity-rebuilt): exact foot, lip support, baseplate
  pocket; press-fit magnets, screws, label tabs, scoops, dividers both ways.
- `gridfinity_drawer()`: baseplates that fill a drawer, split into pieces for the printer.
- `gridfinity_fit()`: bins with pockets shaped to the things they hold, finger notches,
  engraved names, smallest grid picked automatically.
- `trace_photo()`: trace objects from a photo on Letter/A4 paper; drop a photo on the
  app (or `trace_photo` MCP tool) for a fitted bin and a check image.

## 0.1.6

- 34 design tests for AI (23 new), scored on whether the part does its job: things fit
  inside, hole patterns match, angles are right. The runner no longer touches an open app.
- Gears that run as printed: `gear_pair`, `gear`, `rack`, `ring_gear`, and `planetary` gear
  bearings that print assembled.
- Flexi parts: `articulate` cuts any flat-bottomed shape into captive links; `ball_joint`,
  `living_hinge`.
- Keyhole hangers, French cleats, honeycomb panels and knurled grips.
- Cases: `enclosure` with a snap or screw lid, `standoffs`, `port`, `vents`.
- `render_views` shows cutaways (`section:x`), sizes and hole diameters, and "printed" views
  lay the pieces out as on the plate instead of on top of each other.
- App: "Open in Bambu Studio" exports and opens the design in your printer's slicer in one
  click (and says why if the print checks stop it); Cut X / Y / Z looks inside the model.
- New print checks: thin pillars that would wobble or get knocked over, supports that could
  never be pulled out, and parts standing on tiny spots (those get a brim).
- Moving parts in different colours are checked for fused gaps too, and the check is up to 70x
  faster (a gear bearing: 25 s -> 0.4 s).
- Will it hold? Say what holds a part and what pulls on it (`Body(fixed=, loads=[Load(...)])`)
  and `strength_check` simulates it as printed: how many kg break it, where, whether the layers
  pull apart, with a stress picture. Also in the app ("Will it hold?").
- The 3MF turns pieces a quarter turn when that saves a plate or is the only way they fit.
- `measure_fits`: the real gap between every two pieces as assembled, named as a fit, and how far
  a lid can move each way. `write_model` now tells Claude which checks prove a model right.
- `publish_package`: a folder with the 3MF, STLs, pictures and description for MakerWorld or
  Printables.
- `test_parameters`: tries every slider at its limits and says which settings break the model.
- Model code can no longer use the network, start programs, or write and delete files.
- New starter models: gear bearing, flexi fish, project box, load hook.
- Inlaid letters that sit close together are no longer reported as loose pieces.

## 0.1.5

- With LayerCAD.app installed, LayerCAD never opens in a browser by itself: `layercad open`
  run from the app's own Python starts the app too, and Claude is told to use `open_in_app`.
- The packaged UI no longer contains a session token from the machine that built it.

## 0.1.4

- Stacked screw-on parts line up when screwed tight: `thread_stud(z, ...)` and
  `thread_socket(part, z, ...)` are phase-matched threads at a shared joint height, for
  twisted or faceted columns built in sections (from the MV7 prism stand).

## 0.1.3

- Split parts join with sliding dovetails (vertical cuts): locked sideways, slide in from the
  top, print without supports, no pins to glue. Cuts across Z keep pins. `joint=` chooses.

## 0.1.2

- First update delivered through the app's own updater (tests the update path).

## 0.1.1

- The desktop app updates itself: signed releases from benjaminard/layercad-releases,
  Update & Restart with download progress, LayerCAD > Check for Updates….
  `scripts/set-version.sh`, `desktop/scripts/release-mac.sh`.

## 0.1.0

- LayerCAD.app for macOS: a .dmg with its own Python; starts and stops the engine,
  offers to connect Claude, menus for the models folder and engine log. `layercad open`
  and `open_in_app` bring the app forward instead of opening a browser.
- 3MF export packs objects over as many plates as needed (a multi-plate Bambu project),
  clear of the printer's bed exclusion zone (P1S/P1P/X1C purge corner).
- Fit calibration: the fit gauge (examples/fit_test.py, `fit_gauge()`), `layercad calibrate`,
  the app's Fits panel and the `calibrate_fits` MCP tool. Three readings set all five fits,
  stored per printer + material + nozzle and used by every model. `hole(fit=0.15)` takes an
  exact gap.
- Slicer in the loop: `slice_check` MCP tool, `Engine.slice`, export summaries with real
  print time, grams, cost and support material per piece (OrcaSlicer CLI + Bambu presets).
- Island check (regions starting in mid-air), part of the supports verdict; 3MF export turns
  supports on for pieces that still need them; `print_orientations` per piece; the
  support-free planner only searches pieces that need it.
- Viewer: Assembled | Print plate switch (the plate view is exactly the export layout).
- Assembly check: separate pieces that collide where the model puts them.
- `rollup_door()` / `rollup_track()`: roll-up doors with a bend-strain check per material
  (`max_flex_strain`).
- Watertight check also runs on the export-resolution mesh.
- `app_snapshot` MCP tool (see the app without screen control); `render_views(layout=)`.
- Viewer: Colours shows the model as designed (assemblies look assembled); Overhangs
  shows each part as it lies on the bed. Overlap checks only compare bodies of one object.
- A model can name its printer (`printer = "bambu_p1p"`); the app's menu follows it.
- Bambu Lab P1P and P3C profiles; Bambu preset names resolved against the installed Bambu Studio.
- Multi-part 3MF import (MakerWorld / Bambu Studio files): `remix_parts()`, one body per
  part, read with lib3mf (follows sub-files, skips modifier and negative volumes). 3MF
  import was broken in installs before (trimesh's reader needed networkx + lxml and mixed
  up parts stored in shared sub-files).
- Upgrades add new starter models to ~/LayerCAD (never overwriting or re-adding).
- Fixes: the app page is never cached (stale token), the connection status no longer
  misses an early connect, a page with an old token reloads itself.

Overnight session 2026-11-29:
- Evals (`evals/`, `layercad eval`, agent runner) and the `design_part` MCP prompt.
- Text: `text()`, `engrave()`, `inlay()`, `logo()` (SVG); build warnings with line numbers.
- Undo: version history for every change (incl. outside editors); History panel;
  `list_history` / `restore_version`.
- Magnets: `magnet_pocket()` (open / captive), `captive_nut()`; automatic pause in the 3MF.
- Import and remix STL/3MF/OBJ/STEP: `remix()`, `import_model`, drag-and-drop.
- Gridfinity bins and baseplates, IKEA SKADIS mount, real-world sizes (`lookup_size`).
- Print settings by intent written into the 3MF; ASA, PCTG, PC, PLA-CF, PETG-CF, PA-CF.
- Split oversized parts with alignment pins; 3MF objects packed onto the plate.
- Strength-aware orientation (`load=`) and the `layer_strength` check.
- Fixes: bridges judged per point, tap() through-skin, Manifold status checks,
  narrow towers get a brim, History panel layout.

- Installable as a normal tool: bundled app, `layercad` opens it, ~/LayerCAD models folder
  with starters, `layercad config`, `layercad setup claude`, build/export by name.
- MCP: models by name, open_in_app, open_in_slicer, guide resource, readable errors.

First working version: build123d engine, print layer (holes, fits, threads, joints,
placement, selectors), printer/material profiles, print checks, Bambu-project 3MF / STL /
STEP export, headless renderer, engine server with sandboxed worker, MCP server for
Claude, CLI, and the browser app (editor, live 3D preview, sliders, picking, checks,
export). See [ROADMAP.md](ROADMAP.md) for details.
