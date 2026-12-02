"""Small features people print all the time, done so they print well the first time.

    plate -= on(face(plate, "-Y")) * keyhole("M4")          # hang it on two screws
    wall_part, hung_part = french_cleat(120)                # lifts on and off, carries weight
    panel -= on(top(panel)) * honeycomb(80, 50)             # light, airy, still stiff
    knob = knurl(d=30, h=12)                                # a grip that prints cleanly
"""

from __future__ import annotations

import math

from build123d import (Align, Box, Cone, Cylinder, Part, Plane, Polygon, Pos, RegularPolygon, Rot,
                       Solid, extrude)

from ..profiles import profile
from .holes import SCREWS, _comp

_TOP = (Align.CENTER, Align.CENTER, Align.MAX)
_MIN = (Align.CENTER, Align.CENTER, Align.MIN)


def keyhole(screw: str = "M4", *, head_d: float | None = None, slot: float = 8,
            depth: float | None = None, plate: float = 2.0) -> Part:
    """A keyhole hanger to cut into the back of a part: part -= on(back) * keyhole("M4").

    The screw head goes in the round opening and slides `slot` mm up (the tool's +Y, which on()
    points at world up on side faces, so the part drops down onto the screw). `plate` mm of
    material holds the head; `depth` is the total depth (default: fits the head). The inner
    ceiling is cut at 45 degrees, so it prints without support lying on its back or standing up.
    Leave 1 mm or more of material behind it: the part must be thicker than depth + 1.
    """
    if screw not in SCREWS:
        raise ValueError(f"screw must be one of {list(SCREWS)}")
    s = SCREWS[screw]
    head = _comp((head_d or s["head_d"]) + 1.0)
    shaft = _comp(s["clearance"] + 0.3)
    if plate < 2 * profile().min_wall - 0.5:
        raise ValueError("plate= needs about 1.2 mm or more to hold the screw head")
    head_h = s["head_h"] + 0.6
    lean = (head - shaft) / 2                       # the 45 degree shoulder the head sits on
    total = depth or plate + lean + head_h
    if total < plate + lean + 0.8:
        raise ValueError(f"depth must be at least {plate + lean + 0.8:.1f} mm for {screw}")
    deep = total - plate - lean

    def run(shape):                                 # sweep a round tool along the slot
        return shape + Pos(0, slot, 0) * shape

    entry = Pos(0, 0, 0.01) * Cylinder(head / 2, total + 0.01, align=_TOP)
    neck = run(Pos(0, 0, 0.01) * Cylinder(shaft / 2, total + 0.01, align=_TOP)) + \
        Pos(0, slot / 2, 0.01) * Box(shaft, slot, total + 0.01, align=_TOP)
    # under the plate: a trough as wide as the head with 45 degree shoulders
    shoulder = run(Pos(0, 0, -plate) * Cone(head / 2, shaft / 2, lean, align=_TOP))
    flank = Plane.XZ * Polygon((-shaft / 2, -plate), (shaft / 2, -plate), (head / 2, -plate - lean),
                               (-head / 2, -plate - lean), align=None)
    shoulder += extrude(flank, slot, dir=(0, 1, 0))
    room = run(Pos(0, 0, -plate - lean) * Cylinder(head / 2, deep, align=_TOP)) + \
        Pos(0, slot / 2, -plate - lean) * Box(head, slot, deep, align=_TOP)
    # a 45 degree peak at the top end, so the pocket needs no support in an upright wall
    c, up = head / 2 / math.sqrt(2), slot + head / 2 * math.sqrt(2)
    peak = Polygon((-c, slot + c), (c, slot + c), (0, up), align=None)
    room += Pos(0, 0, -total) * extrude(peak, deep, dir=(0, 0, 1))
    return Part((entry + neck + shoulder + room).wrapped)


def french_cleat(length: float = 100, *, height: float = 40, thickness: float = 12,
                 screw: str = "M4", screws: int | None = None) -> tuple[Part, Part]:
    """Two rails with matching 45 degree hooks: (screw this one to the wall, build this one into
    or onto your part). They're returned hooked together, the wall at y=0, so the assembly check
    and measure_fits work; give each its own group=. Both print lying on their backs.

    The wall rail has countersunk holes. The hanging rail's flat front is at y = 2 * thickness
    + gap: build your part onto it, or make it thicker.
    """
    from .holes import hole

    if thickness < 6 or height < 2 * thickness:
        raise ValueError("a cleat needs thickness 6 mm or more and a height of at least twice that")
    gap = profile().fit("loose")
    t, h = float(thickness), float(height)
    # wall rail, side view (y, z): the top slopes up and away from the wall, leaving a pocket
    wall = Polygon((0, 0), (t, 0), (t, h), (0, h - t), align=None)
    g = gap * math.sqrt(2)
    # hanging rail: its hook drops into that pocket, its body stands in front of the wall rail
    # (clear of it by `gap`), and everything is `gap` off along the slope too
    y0 = t + gap
    hang = Polygon((gap, h - t + g + gap), (gap, h + t), (y0 + t, h + t), (y0 + t, 0), (y0, 0),
                   (y0, h + g), (t, h + g), align=None)
    a = Part(extrude(Plane.YZ * wall, length / 2, both=True).wrapped)
    b = Part(extrude(Plane.YZ * hang, length / 2, both=True).wrapped)
    n = screws or max(2, int(length // 80) + 1)
    for i in range(n):
        x = 0 if n == 1 else (i / (n - 1) - 0.5) * (length - 2 * max(12.0, t))
        a -= Pos(x, t, (h - t) * 0.5) * Rot(-90, 0, 0) * hole(screw=screw, through=True,
                                                              head="countersunk")
    return Part(a.wrapped), Part(b.wrapped)


def honeycomb(width: float, height: float, *, cell: float = 8, wall: float = 1.6,
              depth: float = 20) -> Part:
    """Hexagonal holes filling width x height, to cut out of a panel with on(...). Only whole
    cells, so the edge stays solid. One corner points up (the tool's +Y), so on an upright wall
    every hole prints without support. cell = across flats, wall = material between holes."""
    if wall < profile().min_wall:
        raise ValueError(f"walls between cells need {profile().min_wall} mm or more")
    if cell < 3:
        raise ValueError("cells under 3 mm close up when printed")
    pitch = cell + wall
    row = pitch * math.sqrt(3) / 2
    tall = cell / math.cos(math.pi / 6)                    # corner to corner
    rows = int((height - tall) // row) + 1
    if rows < 1 or width < cell:
        raise ValueError(f"a {cell:g} mm cell doesn't fit in {width:g} x {height:g} mm")
    hexagon = RegularPolygon(cell / 2, 6, major_radius=False, rotation=30)
    up = max(abs(v.Y) for v in hexagon.vertices())
    if abs(up - tall / 2) > 1e-6:                          # corner up, whatever the default is
        hexagon = Rot(0, 0, 30) * hexagon
    one = Pos(0, 0, -depth) * extrude(hexagon, depth + 1, dir=(0, 0, 1))
    full = int((width - cell) // pitch) + 1
    tools = []
    for j in range(rows):
        # every other row sits half a cell over, with one cell fewer so it stays inside
        n = full - j % 2
        y = (j - (rows - 1) / 2) * row
        tools += [Pos((i - (n - 1) / 2) * pitch, y, 0) * one for i in range(n)]
    out = tools[0]
    if len(tools) > 1:
        out = tools[0].fuse(*tools[1:])
    return Part(out.wrapped)


def knurl(d: float, h: float, *, pitch: float = 3.0, depth: float = 0.8,
          twist: float = 30) -> Part:
    """A gripped cylinder standing on z=0, `d` across the crests: V grooves all round, leaning
    `twist` degrees (0 = straight, grips turning; 30 = spiral, also grips pulling). Prints without
    supports, unlike the crossed knurling of metal parts."""
    if pitch < 4 * profile().nozzle:
        raise ValueError(f"pitch must be at least {4 * profile().nozzle:g} mm on this nozzle")
    if depth > pitch / 2:
        raise ValueError("depth can't be more than half the pitch")
    if abs(twist) > 45:
        raise ValueError("twist over 45 degrees overhangs; use 45 or less")
    n = max(8, round(math.pi * d / pitch))
    pts = []
    for i in range(2 * n):
        a, q = math.pi * i / n, d / 2 - (depth if i % 2 else 0)
        pts.append((q * math.cos(a), q * math.sin(a)))
    star = Polygon(*pts, align=None)
    if not twist:
        return Part(extrude(star, h, dir=(0, 0, 1)).wrapped)
    turn = math.degrees(h * math.tan(math.radians(twist)) / (d / 2))
    return Part(Solid.extrude_linear_with_rotation(star.face(), (0, 0, 0), (0, 0, h), turn).wrapped)


__all__ = ["french_cleat", "honeycomb", "keyhole", "knurl"]
