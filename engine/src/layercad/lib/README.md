# lib/ — the print layer for model authors

Everything here is exported from `layercad/__init__.py` and documented for the AI in
`docs/llms.txt`. Cut tools have their top at z=0 and point down -Z so
`part -= on(face) * tool` cuts into a face.

| File | Provides |
|---|---|
| `place.py` | `on(face, at=(right, up), spin=)` → Location with +Z out of the face; `face(part, facing, pick)`; `top()`, `bottom()` |
| `holes.py` | `hole(d=… or screw="M3", fit=, depth=/through=, head="socket"/"countersunk")`, `insert_hole()`, `nut_trap()`, `SCREWS` table (ISO 273/4762/10642/4032 + common inserts) |
| `threads.py` | `threaded_rod(size or d+pitch, length)`, `tap(part, at, size, depth)`, `thread_stud(z, …)` / `thread_socket(part, z, …)` (phase-matched pair for stacked parts that must line up screwed tight), `ISO_COARSE` (bd_warehouse IsoThread with FDM compensation) |
| `joints.py` | `pin_hinge(...)` (print-in-place), `hinge_swing(...)` (its moving leaf's `Swing`, for the `swing` check), `snap_hook(...)`, `peg(...)` |
| `gears.py` | `gear()`, `gear_pair()`, `rack()`, `ring_gear()`, `planetary()` (prints assembled); involute flanks inset by half the sliding fit, so meshing gap = `fit("sliding")` |
| `flex.py` | `articulate()` (flexi links: barrel knuckle in a C socket), `ball_joint()`, `living_hinge()` (length from `max_flex_strain`) |
| `everyday.py` | `keyhole()` hangers, `french_cleat()`, `honeycomb()` panels, `knurl()` grips |
| `enclosure.py` | `enclosure()` → `Enclosure(box, lid)`, `standoffs()`, `port()`, `vents()` |
| `text.py` | `text()` raised, `engrave()` cut, `inlay()` flush second-colour letters, `logo()` from SVG; warns when strokes are thinner than the nozzle |
| `magnets.py` | `magnet_pocket()` open or captive, `captive_nut()`, `MAGNETS` sizes; `match_captive()` lets the cavity check recognise sealed inserts and the exporter add a pause |
| `remix.py` | `remix(path)`: STEP → solid, STL/3MF/OBJ → `MeshPart` (Manifold booleans, move/scale/trim, `at(side)` placement, `loosen_thread` for too-tight imported threads) |
| `frameworks.py` | `gridfinity_bin()`, `gridfinity_baseplate()`, `skadis_mount()` |
| `split.py` | `split_to_fit()` / `split()` (exported as `split_part`): cut oversized parts; vertical cuts get sliding dovetails, cuts across Z get pin holes and pins |
| `selectors.py` | `face_selector`, `edge_selector`, `describe_faces/edges` — verified selector code for picked geometry |

## Conventions

- All sizes in mm; clearances come from `profiles.profile()` (`fit("sliding")` etc.), and
  printed-hole shrink from `profile().material.hole_shrink_mm`.
- Validate inputs and raise `ValueError` with the allowed values.
- Docstrings start with usage lines; the AI reads them through `llms.txt` updates you make.
- New features need a test in `engine/tests/test_lib.py` proving parts fit together.

Recipe: [docs/recipes/add-a-library-feature.md](../../../../docs/recipes/add-a-library-feature.md).
