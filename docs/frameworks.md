# Frameworks and real-world sizes

## Gridfinity

Open-source modular storage by Zack Freedman: 42 mm grid, 7 mm height units.

- `gridfinity_bin(x, y, units, wall=1.2, floor=1.0, lip=True, magnets=False, dividers=0,
  solid=False)`: feet use the standard profile (0.8 at 45°, 1.8 vertical, 2.15 at 45°;
  41.5 mm per cell, 0.25 mm clearance), stacking lip 4.4 mm with a 45° shelf under it so
  bins print without supports, optional 6.5 × 2.4 mm magnet pockets at ±13 mm.
  `solid=True` gives a block with the Gridfinity outside to cut custom pockets into
  (see `examples/gridfinity_bin.py`).
- `gridfinity_baseplate(x, y, thickness=0)`: 4.65 mm profile, 42 mm cells.

## IKEA SKADIS

`skadis_mount(width, height, thickness)`: a back plate with hooks that go through the
board (5 × 15 mm slots, 5 mm board). Build your accessory on its +Y face and print it on
its back (`print_orientation = (-90, 0, 0)`). Hooks are placed every 40 mm along one row;
slot spacing varies a little between boards, so print one before a batch.

## Not yet

openGrid / Multiboard-style wall grids (planned), IKEA drawer inserts.

## Real-world sizes

`size("aa_battery").d`, `find_size("battery")`; MCP tool `lookup_size`. The table is
`engine/src/layercad/reference/sizes.toml` (batteries, USB plugs, cards, bearings, 2020
extrusion, LEGO, Raspberry Pi, Arduino, NEMA 17, KALLAX, SKADIS, Gridfinity, balls…). Each
entry is marked `spec` (published standard) or `typical` (varies: measure). Users add their
own in `~/.layercad/sizes.toml`.
