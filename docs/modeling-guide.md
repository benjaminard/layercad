# Modeling guide

Models are Python files. Units are millimetres, Z is up, the print bed is the XY plane.
This guide is for people; the compact version the AI reads is
[`engine/src/layercad/docs/llms.txt`](../engine/src/layercad/docs/llms.txt).

## Shape of a model file

```python
from layercad import *          # build123d + LayerCAD's print layer

params = Params(                   # optional: sliders in the app, overridable by AI/CLI
    width=Param(40, min=10, max=120, help="overall width"),
    rounded=Param(True),
    screw=Param("M3", options=["M3", "M4"]),
)

def model(p):                      # p.width, p.rounded, p.screw
    part = Box(p.width, 20, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    ...
    return Scene(Body(part, name="base", color="#2C6FD3", filament=1))
```

`model()` may return a Scene, a single Body, or a bare shape.

## Building shapes (build123d algebra mode)

- Solids: `Box`, `Cylinder`, `Sphere`, `Cone`, `Torus`, `Wedge`. They are **centred** by
  default; use `align=(Align.CENTER, Align.CENTER, Align.MIN)` to sit on the bed.
- 2D: `Rectangle`, `Circle`, `Polygon(*pts, align=None)`, `RegularPolygon`, `SlotOverall`,
  `Text`. Then `extrude(face, h, dir=(0, 0, 1))`, `revolve`, `loft`, `sweep`.
  **Always pass `dir=(0, 0, 1)` when extruding a Polygon** — clockwise points extrude
  downward otherwise.
- Combine: `a + b`, `a - b`, `a & b`. Move: `Pos(x, y, z) * shape`. Rotate: `Rot(x, y, z) * shape`.
- Full reference: [build123d docs](https://build123d.readthedocs.io/).

## Selecting faces and edges

```python
face(part, "+Z", "largest")      # facing +X -X +Y -Y +Z -Z; pick largest/smallest/outermost/innermost
top(part), bottom(part)
part.edges().filter_by(Axis.Z)               # vertical edges
part.edges().group_by(Axis.Z)[-1]            # edges on the highest level
part.edges().sort_by_distance((x, y, z))[0]  # the edge nearest a point
```

In the app, click a face or edge to get a verified selector for it.

## Fillets and chamfers

`part = fillet(edges, r)`, `part = chamfer(edges, d)`. On edges that touch the bed prefer
a chamfer: a 45° chamfer prints cleanly, a fillet overhangs.

## Placing features on faces

`on(face, at=(right, up), spin=deg)` is a location on a flat face with +Z pointing out.
`at` is measured from the face centre as you'd see it looking at the face; on side faces
"up" is world +Z, on top/bottom faces "right" is world +X. Cut tools point into the face:

```python
part -= on(face(part, "-X", "largest"), at=(0, 10)) * hole(screw="M4", through=True)
```

## Hardware and fits

| Call | Makes |
|---|---|
| `hole(screw="M3", through=True)` | clearance hole (ISO 273) |
| `hole(screw="M3", fit="close" / "tap", depth=8)` | locating hole / pilot for self-tapping |
| `hole(screw="M4", head="socket" / "countersunk", through=True)` | counterbore / 90° countersink |
| `hole(d=5, depth=6, fit="snug")` | hole a 5 mm peg fits with that clearance |
| `insert_hole("M3")` | heat-set insert pocket |
| `nut_trap("M3")` | hex nut pocket |
| `peg(d=5, h=6)` | chamfered peg |
| `fit("sliding")` | radial clearance (mm) for press / snug / sliding / loose / print_in_place |

All sizes adapt to the active printer and material, including compensation for printed
holes coming out small. Calibrate your own printer with `examples/fit_test.py`.

## Print settings and materials

Say what the part is for at the top of the file, and LayerCAD picks the slicer settings,
reports them in every build, and writes them into the 3MF:

```python
printer = "bambu_p1p"                               # the printer this model is for
print_settings = PrintSettings("strong")            # 4 walls, 40% gyroid, 6/5 shells
print_settings = PrintSettings("cosmetic", infill=10)
```

| Intent | For | Walls | Infill |
|---|---|---|---|
| standard | everyday parts | 2 | 15% grid |
| strong | load-bearing: brackets, hooks | 4 | 40% gyroid |
| light | prototypes, fit tests | 2 | 8% grid |
| flexible | TPU, bendy parts | 2 | 10% gyroid |
| cosmetic | display pieces: ironed top | 3 | 12% gyroid |
| watertight | cups, planters | 4 (6 top/bottom) | 20% gyroid |

Tall parts on small bases get a 5 mm brim automatically (`brim=0` to turn off).

**Strength.** Printed parts are several times weaker when the layers are pulled apart. Tell
LayerCAD which way the main force pushes, in model coordinates:
`PrintSettings("strong", load=(0, 0, -1))` (e.g. a towel hanging on a hook). The
`layer_strength` check warns when the load runs across the layers, and Make support-free /
`make_support_free` picks an orientation that keeps the load along them.
Materials: PLA, PETG, ABS, ASA, PCTG, PC, PLA-CF, PETG-CF, PA-CF, TPU
(`layercad config material petg`); each has its own overhang limits and fits.

## Text, labels and logos

| Call | Makes |
|---|---|
| `on(face) * text("HI", size=8, height=0.8)` | raised letters (add with `+=`) |
| `on(face) * engrave("HI", size=8, depth=0.6)` | engraved letters (cut with `-=`) |
| `on(face) * inlay("HI", size=8, depth=0.6)` | flush letters for a second colour: cut it from the part and return it as its own Body |
| `on(face) * logo("logo.svg", width=30)` | raised SVG artwork (filled paths), path relative to the model |

Text smaller than about 4 mm (bold) has strokes thinner than the nozzle; LayerCAD warns
with the line number. `examples/nameplate.py` shows a two-colour inlay.

For small labels (4-5 mm) a heavy font (`font="Arial Black"`) prints much more solidly than
the default bold. Raised relief up to 2 mm tall with strokes under two perimeters is reported
as an info note ("raised details"), not a weak wall: it's decoration. Letters standing on a
body of another colour are held by it, so they're never called moving parts.

## Importing and remixing

Drop an STL, 3MF, OBJ or STEP file onto the app (or ask Claude to `import_model` a path).
LayerCAD copies it into `imports/` and creates a model that loads it with `remix()`:

- **STEP** becomes a normal solid: fillets, selectors, `on(face)`, everything works.
- **Meshes** (STL/3MF/OBJ) become a `MeshPart`: add, cut and intersect with solids (put
  the mesh on the left: `m - hole(...)`), move with `Pos`/`Rot`, `scaled()`, `resized(z=40)`,
  `cut_below(z)`, and place things on its bounding box with `m.at("+Z", at=(x, y))`.
  Meshes that aren't closed solids are refused with a hint to repair them in the slicer.
- **Threads that are too tight** as downloaded: `m.loosen_thread(origin, axis, length=,
  d=, external=True/False)` thins a bolt or widens a hole by `by=` mm per side (default
  half the sliding fit), keeping the author's pitch and phase. Do both mating parts.

MakerWorld and Printables don't offer downloads to other apps, so download the file
yourself; keep the license and credit the author when you share a remix.

## Parts bigger than the printer

`split_to_fit(part)` cuts a part into the fewest pieces that fit the active printer (with
10 mm to spare), choosing the axis that needs the fewest cuts. `split_part(part, "Z",
at=[160, 320])` cuts where you say. Every cut gets blind holes on both faces and a
separate round pin per hole (printed lying down, with a flat so it doesn't roll), sized
from the cut face and the profile's snug fit. `Split.bodies(name)` gives Scene bodies:
each piece is its own object, plus the pins. See `examples/big_sign.py`.

## Magnets and sealed inserts

- `magnet_pocket("6x3")`: open pocket (cut from a face with `on()`), press fit;
  `fit="glue"` for a looser pocket.
- `magnet_pocket("8x2", captive=True)` / `captive_nut("M3")`: a sealed pocket placed
  inside the part with `Pos()`. LayerCAD recognises it, reports "the print pauses at
  3.00 mm", and writes that pause into the 3MF (Bambu Studio format), so the printer stops
  for you to drop the magnet in. See `examples/fridge_magnet.py`.

## Threads

```python
bolt = threaded_rod("M8", length=20)
nut = tap(Box(14, 14, 8, align=(Align.CENTER, Align.CENTER, Align.MIN)), on(top(...)), "M8", depth=8)
lid_thread = threaded_rod(d=60, pitch=4, length=10)   # big coarse threads print best
```

Pitches under ~0.7 mm don't print well on a 0.4 mm nozzle; use inserts instead.

**Stacked parts that must line up** (a twisted or faceted column in screw-on sections):
`threaded_rod`/`tap` leave the thread phase to chance, so the outsides end up at a random
angle. Use the phase-matched pair at the same joint height `z`, in assembled coordinates:

```python
lower = column + thread_stud(45, d=16, pitch=3, length=10)       # stud up from z=45
upper = thread_socket(segment, 45, d=16, pitch=3, depth=11)     # socket up from z=45
```

Screwed home, the parts sit at the angle you modelled them. The socket is about 1 mm
deeper than the stud so the joint closes on its shoulder; its thread is raised by most of
its axial play (`seat=0.8`) so it bears when tightened (`seat=0` centres it). Clearance
per side defaults to a bit over half `fit("sliding")`; pass `clearance=` to change it.
The socket gets a lead-in chamfer and a 45° cone roof, so it prints without a bridge.

## Joints

- `pin_hinge(length, d, leaf, thickness, knuckles, gap)` — prints flat in one piece.
- `hinge_swing(d, range)` — the `Swing` of a pin_hinge's moving leaf. Put the moving leaf
  and what it carries (door, lid) in its own Body with `swing=place * hinge_swing(...)`
  (same `Pos`/`Rot` as the hinge; `swing.mirror(Plane.YZ)` for a mirrored copy), or give any
  axis with `Swing(origin, direction, range=(0, 90), step=10)`. The `swing` check turns the
  body through its range in the assembled scene and reports what it hits, at what angle.
- `snap_hook(length, width, thickness, catch)` — cantilever latch.
- Print-in-place parts must keep at least `fit("print_in_place")` of gap; the
  `fused_gaps` check enforces it.

## Will it hold?

Say what holds the part and what pulls on it, with faces of the finished shape in the pose it's
used in:

```python
Body(hook, name="hook", fixed=screw_seats, loads=[Load(seat_face, kg=5)])
```

`strength_check` (or "Will it hold?" in the app) simulates it as printed: solid perimeters, sparse
infill, and bonds between layers that are weaker than the plastic. It reports the breaking load,
the weakest spot, what would help, and a stress picture. It agrees with beam theory within about
5%; the real uncertainty is the plastic and the print, so aim for 3x the load. See
`examples/load_hook.py`.

## Gears, flexi parts and boxes

- `gear_pair(20, 40, module=1.5, thickness=8, bore=5)` gives two meshed gears; `gear`, `rack`,
  `ring_gear` and `gear_distance` are the pieces. `helix=25` makes herringbone teeth.
- `planetary(sun=12, planet=12, planets=4)` is a gear bearing that prints assembled
  (`examples/gear_bearing.py`).
- `articulate(part, at=[...], axis="X")` cuts a solid into print-in-place links
  (`examples/flexi_fish.py`); `ball_joint()` and `living_hinge()` swivel and fold.
- `keyhole("M4")`, `french_cleat(120)`, `honeycomb(80, 50)` and `knurl(30, 12)`: hang it up, make
  it light, make it grippy.
- `enclosure(90, 60, 25, lid="snap" | "screws")` makes a box and a lid that fits, with
  `standoffs`, `port` and `vents` to finish it (`examples/project_box.py`).

## Colours and multiple parts

```python
return Scene(
    Body(base, name="coaster", color="#222222", filament=1),
    Body(inlay, name="star", color="#F2B705", filament=2),
)
```

- Cut the inlay out of the base so bodies don't overlap (the `overlap` check warns).
- Bodies share one slicer object unless given different `group=`; use groups for pieces
  printed separately (a jar and its lid).
- `role="modifier" | "support_blocker" | "support_enforcer"` for slicer helper volumes.

## Print checks

Builds report: watertight, sealed cavities, build volume, overhangs (bridges and tiny
ones are info), wall/layer thickness, print-in-place gaps, bed contact, overlapping
colours, pieces colliding where they're assembled (`assembly`), and hinged bodies that hit
something as they swing open (`swing`). Exports refuse on errors unless forced.
