# Frameworks and real-world sizes

## Gridfinity

Open-source modular storage by Zack Freedman: 42 mm grid, 7 mm height units. Code in
`engine/src/layercad/lib/gridfinity.py` (bins, baseplates, drawers), `organizer.py` (bins
fitted to objects) and `trace.py` (objects traced from a photo). Tests:
`tests/test_gridfinity.py` (bins seat, stack, can't slide), `tests/test_trace.py`.

### The spec we follow

From [gridfinity-rebuilt-openscad](https://github.com/kennetek/gridfinity-rebuilt-openscad)
(MIT), the reference most published bins are made with (`src/core/standard.scad`,
`gridfinity-baseplate.scad`, `base.scad`, `wall.scad`):

| | |
|---|---|
| Pitch / bin size | 42 mm / 41.5 mm (0.25 mm gap per side), corner radius 3.75 |
| Height | `units` × 7 mm, plus the lip; inside floor at 7 mm |
| Foot | 0.8 at 45°, 1.8 vertical, 2.15 at 45° (4.75), bridge to 7 mm |
| Baseplate pocket | 0.35 straight, 0.7 at 45°, 1.8 vertical, 2.15 at 45° (5 mm), corner radius 4 |
| Stacking lip | 0.7 at 45°, 1.8 vertical, 1.9 at 45° (4.4), on a 1.2 mm vertical support and a 45° shelf |
| Magnets | 6 × 2 mm in 6.5 × 2.4 mm holes; "press": 8 crush ribs to 5.9 mm |
| Holes | 13 mm from the cell centre in X and Y; M3 screws |

Our changes: the lip's knife-edge top is cut to a 0.4 mm flat (it prints; the rebuilt
project fillets it), so bins are `units × 7 + 4.0` mm tall. The label tab's underside is
45° (rebuilt uses 36°, which overhangs). The magnet baseplate floor is 3.4 mm with the
middle of each cell hollowed out.

### What you can make

- `gridfinity_bin(x, y, units, magnets="press", screws, dividers, dividers_y, label,
  scoop, solid)`. `solid=True`: cut your own pockets down from `units × 7`.
- `gridfinity_baseplate(x, y, magnets, screws)`: an open 5 mm frame, or with a magnet
  floor.
- `gridfinity_drawer(width, depth, magnets, align)`: fills a drawer (its inside size)
  with whole cells and a border that takes up the slack, cut into even pieces that fit
  the printer (and its purge corner). The pieces butt together; the drawer holds them.
- `gridfinity_fit(items, clearance, labels)`: a bin with a pocket shaped to each item
  (`item_box`, `item_round`, `item_outline`), flush with the top, each with a finger
  notch, names engraved below. Picks the smallest grid that holds them.
- `trace_photo(path, paper="letter", height)`: objects lying on a sheet of paper, photo
  from above → outlines in mm. The paper's known size undoes the camera's angle and
  scale; a large max-filter evens out the light. About ±1 mm square-on. Drop a photo on
  the app's 3D view (or use the `trace_photo` MCP tool) to get a fitted bin model and a
  check image of the outlines.
- `scan_photos(paths)`: 2-3 photos from the printed scan rig's docks → outlines and
  heights, nothing to measure. Pockets 0.2-0.9 mm over size, never under. See
  [scan-rig.md](scan-rig.md); the `scan_photos` MCP tool, or drop the photos together.

## IKEA SKADIS

`skadis_mount(width, height, thickness)`: a back plate with hooks that go through the
board (5 × 15 mm slots, 5 mm board). Build your accessory on its +Y face and print it on
its back (`print_orientation = (-90, 0, 0)`). Hooks are placed every 40 mm along one row;
slot spacing varies a little between boards, so print one before a batch.

## Not yet

openGrid / Multiboard-style wall grids (planned). Gridfinity "lite" bins (hollow feet),
baseplate connectors, half-grid (21 mm) bins.

## Real-world sizes

`size("aa_battery").d`, `find_size("battery")`; MCP tool `lookup_size`. The table is
`engine/src/layercad/reference/sizes.toml` (batteries, USB plugs, cards, bearings, 2020
extrusion, LEGO, Raspberry Pi, Arduino, NEMA 17, KALLAX, SKADIS, Gridfinity, balls…). Each
entry is marked `spec` (published standard) or `typical` (varies: measure). Users add their
own in `~/.layercad/sizes.toml`.
