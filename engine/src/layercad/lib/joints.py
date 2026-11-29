"""Joints that print in place or snap together, sized from the active profile's fits.

    hinge = pin_hinge(length=40, d=8, leaf=18)          # prints flat, moves off the bed
    Body(lid, swing=hinge_swing(d=8, range=(0, 110)))    # the swing check turns it
    hook = snap_hook(length=10, width=6)                 # cantilever snap-fit latch
    part += peg(d=5, h=6); other -= on(f) * hole(d=5, depth=7, fit="snug")
"""

from __future__ import annotations

from build123d import Align, Axis, Box, Cylinder, Part, Plane, Polygon, Pos, Rot, extrude

from ..api import Swing
from ..profiles import profile

_MIN = (Align.MIN, Align.MIN, Align.MIN)


def pin_hinge(length: float = 40, d: float = 8, leaf: float = 15, thickness: float = 2.4,
              knuckles: int = 5, gap: float | None = None) -> Part:
    """A print-in-place hinge lying flat on the bed, axis along X at y=0.

    Leaf A (y < 0) carries the pin through every knuckle; leaf B (y > 0) knuckles turn
    around it. `gap` is the clearance between moving surfaces (default: the profile's
    print_in_place fit). Returns one Part of two separate solids.
    """
    if knuckles < 3 or knuckles % 2 == 0:
        raise ValueError("knuckles must be an odd number, at least 3")
    if thickness > d:
        raise ValueError("leaf thickness can't exceed the knuckle diameter")
    prof = profile()
    g = gap if gap is not None else max(prof.fit("print_in_place"), 2 * prof.layer_height)
    r = d / 2
    pin_r = r * 0.5
    if r - (pin_r + g) < prof.min_wall:
        raise ValueError(f"d={d} is too small: knuckle walls would be under {prof.min_wall} mm; "
                         "use a larger d")
    seg = (length - (knuckles - 1) * g) / knuckles
    if seg < 2 * prof.min_wall:
        raise ValueError("knuckles are too short; use fewer knuckles or a longer hinge")
    axis_z = r

    def knuckle(i: int) -> Part:
        x0 = i * (seg + g)
        return Pos(x0, 0, axis_z) * Rot(0, 90, 0) * Cylinder(r, seg, align=(Align.CENTER, Align.CENTER, Align.MIN))

    def span(i: int) -> tuple[float, float]:
        return i * (seg + g), seg

    clear = r + g  # plates stay this far from the axis so the other leaf's knuckles turn
    a = Pos(0, -leaf - clear, 0) * Box(length, leaf, thickness, align=_MIN)
    b = Pos(0, clear, 0) * Box(length, leaf, thickness, align=_MIN)
    for i in range(knuckles):
        x0, w = span(i)
        k = knuckle(i)
        if i % 2 == 0:  # leaf A
            a += k + Pos(x0, -clear, 0) * Box(w, clear, thickness, align=_MIN)
        else:
            b += k + Pos(x0, 0, 0) * Box(w, clear, thickness, align=_MIN)
    pin = Pos(0, 0, axis_z) * Rot(0, 90, 0) * Cylinder(pin_r, length, align=(Align.CENTER, Align.CENTER, Align.MIN))
    bore = Pos(-1, 0, axis_z) * Rot(0, 90, 0) * Cylinder(pin_r + g, length + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
    a += pin
    b -= bore
    return _compound(a, b)


def hinge_swing(d: float = 8, range: tuple[float, float] = (0, 180), step: float = 10) -> Swing:
    """The Swing of a pin_hinge(d=d)'s leaf B (the y > 0 leaf, without the pin): it turns
    about the knuckle axis (along X at z = d/2); positive angles lift it off the bed.

    Give it the same moves as the hinge, then hand it to the Body that carries leaf B, so
    the `swing` check can turn that body through `range` and find what it hits:

        place = Pos(10, 0, 0) * Rot(0, 0, 90)
        hinge = place * pin_hinge(d=8)
        Body(lid, name="lid", swing=place * hinge_swing(d=8, range=(0, 110)))
    """
    return Swing((0.0, 0.0, d / 2), (1.0, 0.0, 0.0), range, step)


def _compound(*parts: Part) -> Part:
    from build123d import Compound

    return Part(Compound([s for p in parts for s in p.solids()]).wrapped)


def snap_hook(length: float = 10, width: float = 6, thickness: float | None = None,
              catch: float = 1.0) -> Part:
    """A cantilever snap-fit hook standing on z=0, catch pointing +Y at the top.

    Deflection is kept within PLA's ~2% strain: thickness defaults to length / 6.
    Pair it with a window or ledge in the other part `catch` mm deep.
    """
    t = thickness if thickness is not None else max(length / 6, profile().min_wall)
    beam = Box(width, t, length, align=(Align.CENTER, Align.MIN, Align.MIN))
    # Wedge-shaped catch: flat underside to hold, 30 degree lead-in on top.
    lead = catch / 0.577
    # Drawn in the YZ plane (local x -> Y, local y -> Z), extruded along +X.
    prof = Plane.YZ * Polygon((0, 0), (t + catch, 0), (t, lead), (0, lead), align=None)
    tip = Pos(-width / 2, 0, length - lead) * extrude(prof, width, dir=(1, 0, 0))
    return beam + tip


def peg(d: float = 5, h: float = 6, chamfer: float = 0.4) -> Part:
    """A round alignment/press peg standing on z=0. Pair with hole(d=d, fit=...)."""
    from build123d import chamfer as _chamfer

    p = Cylinder(d / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    if chamfer:
        p = _chamfer(p.edges().group_by(Axis.Z)[-1], chamfer)
    return p


__all__ = ["hinge_swing", "pin_hinge", "snap_hook", "peg"]
