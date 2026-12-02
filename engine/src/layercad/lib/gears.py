"""Gears that run when they come off the printer.

    a, b = gear_pair(20, 40, module=1.5, thickness=8, bore=5)     # meshed, B at +X
    g = gear(24, module=2, thickness=8, bore=5, helix=25)         # herringbone
    r = rack(12, module=1.5, thickness=8)                         # meshes with gear(...)
    sun, planets, ring = planetary(sun=12, planet=12, planets=4)  # prints in place

Involute teeth, thinned by half the profile's "sliding" fit on every flank, so a pair at the
textbook centre distance turns freely instead of binding. A `helix` makes herringbone teeth:
quieter, stronger, self-centring, and they can't slide apart along the axis. Gears stand on
z=0 with a tooth on +X. Print them flat; modules under 1 are too fine for a 0.4 nozzle.
"""

from __future__ import annotations

import math
import warnings

from build123d import (Align, Box, Circle, Cylinder, Edge, Face, Part, Plane, Polygon, Pos, Rot,
                       Solid, Vector, Wire, extrude)

from ..profiles import profile
from .holes import hole

PRESSURE = math.radians(20)
_MIN = (Align.CENTER, Align.CENTER, Align.MIN)


def _thin(backlash: float | None) -> float:
    """How far each flank is moved in from the textbook tooth."""
    return profile().fit("sliding") / 2 if backlash is None else backlash / 4


def _check(teeth: int, module: float, least: int = 8) -> int:
    if teeth != int(teeth) or teeth < least:
        raise ValueError(f"a gear needs a whole number of teeth, at least {least} (got {teeth})")
    if module < 2.4 * profile().nozzle:
        warnings.warn(f"module {module:g} teeth are only {math.pi * module / 2:.1f} mm thick: too "
                      f"fine for a {profile().nozzle:g} mm nozzle; use module "
                      f"{2.5 * profile().nozzle:g} or more", stacklevel=3)
    return int(teeth)


def _outline(teeth: int, module: float, inset: float, tip: float, root: float) -> Face:
    """The gear's 2D shape. Flanks inset by `inset` mm (negative = fatter: a cutter for a
    ring gear); tip and root radii given."""
    rp = teeth * module / 2
    rb = rp * math.cos(PRESSURE)
    inv = math.tan(PRESSURE) - PRESSURE
    half = math.pi / (2 * teeth) - inset / (rp * math.cos(PRESSURE))   # half tooth at rp

    def ang(r: float) -> float:
        """Half the tooth's angle at radius r (radial flank below the base circle)."""
        if r <= rb:
            return half + inv
        a = math.acos(rb / r)
        return half + inv - (math.tan(a) - a)

    if ang(tip) <= 0.02 * module / tip:      # pointed tooth: stop where it's still a line wide
        lo, hi = rp, tip
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if ang(mid) * mid > 0.1 * module else (lo, mid)
        tip = lo
    start = max(root, rb)
    rs = [start + (tip - start) * (i / 6) for i in range(7)]

    def pt(r: float, a: float) -> Vector:
        return Vector(r * math.cos(a), r * math.sin(a), 0)

    edges = []
    step = 2 * math.pi / teeth
    for k in range(teeth):
        c = k * step
        up = [pt(r, c - ang(r)) for r in rs]
        down = [pt(r, c + ang(r)) for r in reversed(rs)]
        if root < start - 1e-6:
            edges.append(Edge.make_line(pt(root, c - ang(root)), up[0]))
        edges.append(Edge.make_spline(up))
        edges.append(Edge.make_three_point_arc(up[-1], pt(tip, c), down[0]))
        edges.append(Edge.make_spline(down))
        if root < start - 1e-6:
            edges.append(Edge.make_line(down[-1], pt(root, c + ang(root))))
        edges.append(Edge.make_three_point_arc(pt(root, c + ang(root)), pt(root, c + step / 2),
                                               pt(root, c + step - ang(root))))
    return Face(Wire(edges))


def _raise(face: Face, thickness: float, rp: float, helix: float) -> Part:
    if not helix:
        return Part(extrude(face, thickness, dir=(0, 0, 1)).wrapped)
    turn = math.degrees(thickness / 2 * math.tan(math.radians(helix)) / rp)
    lower = Solid.extrude_linear_with_rotation(face, (0, 0, 0), (0, 0, thickness / 2), turn)
    upper = Pos(0, 0, thickness) * lower.mirror(Plane.XY)
    return Part(lower.fuse(upper).wrapped)


def gear(teeth: int, module: float = 1.5, thickness: float = 8, bore: float = 0, *,
         helix: float = 0, bore_fit: str = "sliding", backlash: float | None = None,
         hub: tuple[float, float] | None = None) -> Part:
    """A spur gear standing on z=0, or herringbone with helix=15..30 degrees (mating gears
    need opposite signs; gear_pair does that).

    bore: shaft diameter; bore_fit="press" grips a motor shaft, "sliding" turns freely.
    hub=(diameter, height): a boss on top. Size: pitch diameter = teeth * module,
    outside = (teeth + 2) * module. Centre distance: gear_distance().
    """
    teeth = _check(teeth, module)
    if abs(helix) > 40:
        raise ValueError("helix angles over 40 degrees don't print well; use 15-30")
    rp = teeth * module / 2
    root = rp - 1.25 * module
    if bore and bore / 2 > root - profile().min_wall:
        raise ValueError(f"a {bore:g} mm bore leaves no material under the teeth (root diameter "
                         f"{2 * root:.1f} mm): use more teeth or a bigger module")
    g = _raise(_outline(teeth, module, _thin(backlash), rp + module, root), thickness, rp, helix)
    top = thickness
    if hub:
        g += Pos(0, 0, thickness) * Cylinder(hub[0] / 2, hub[1], align=_MIN)
        top += hub[1]
    if bore:
        g -= Pos(0, 0, top) * hole(d=bore, through=True, fit=bore_fit)
    return g


def gear_distance(teeth_a: int, teeth_b: int, module: float = 1.5) -> float:
    """Distance between the shafts of two meshing gears."""
    return module * (teeth_a + teeth_b) / 2


def _mesh_turn(teeth_a: int, teeth_b: int, at: float, turn_a: float = 0.0) -> float:
    """How far to turn gear B, placed in direction `at` (degrees) from gear A, so a tooth of
    one meets a gap of the other."""
    phase = (at - turn_a) * teeth_a / 360
    return at + 180 - (0.5 - phase) * 360 / teeth_b


def gear_pair(teeth_a: int, teeth_b: int, module: float = 1.5, thickness: float = 8,
              bore: float = 0, *, helix: float = 0, at: float = 0,
              bore_fit: str = "sliding") -> tuple[Part, Part]:
    """Two meshing gears: A at the origin, B at gear_distance() in direction `at` degrees.
    Give each Body its own group= so they print as separate pieces."""
    a = gear(teeth_a, module, thickness, bore, helix=helix, bore_fit=bore_fit)
    b = gear(teeth_b, module, thickness, bore, helix=-helix, bore_fit=bore_fit)
    d, t = gear_distance(teeth_a, teeth_b, module), math.radians(at)
    return a, Pos(d * math.cos(t), d * math.sin(t), 0) * \
        Rot(0, 0, _mesh_turn(int(teeth_a), int(teeth_b), at)) * b


def rack(teeth: int, module: float = 1.5, thickness: float = 8, *, back: float = 4,
         backlash: float | None = None) -> Part:
    """A straight rack along X on z=0, teeth pointing +Y with the pitch line at y=0 and a
    gap centred on x=0. It meshes with a gear(...) turned -90 degrees (tooth down) at
    (0, teeth * module / 2). One turn of the gear moves it pi * module * gear teeth."""
    teeth = _check(teeth, module, least=2)
    p, t = math.pi * module, math.tan(PRESSURE)
    thin = _thin(backlash) / math.cos(PRESSURE)
    tip = p / 4 - module * t - thin
    root = p / 4 + 1.25 * module * t - thin
    x0 = -(teeth // 2) * p + p / 2
    pts = [(x0 - p / 2, -1.25 * module - back), (x0 - p / 2, -1.25 * module)]
    for k in range(teeth):
        c = x0 + k * p
        pts += [(c - root, -1.25 * module), (c - tip, module), (c + tip, module),
                (c + root, -1.25 * module)]
    end = x0 + (teeth - 0.5) * p
    pts += [(end, -1.25 * module), (end, -1.25 * module - back)]
    return Part(extrude(Polygon(*pts, align=None), thickness, dir=(0, 0, 1)).wrapped)


def ring_gear(teeth: int, module: float = 1.5, thickness: float = 8, *, wall: float = 4,
              helix: float = 0, backlash: float | None = None, tip: float = 0.8) -> Part:
    """An internal gear (teeth pointing in) on z=0, with a gap on +X. A pinion runs inside it
    at module * (ring teeth - pinion teeth) / 2, with the same helix sign. tip: how far the teeth
    reach in past the pitch circle, in modules (shorter for pinions under 12 teeth)."""
    teeth = _check(teeth, module, least=20)
    rp = teeth * module / 2
    cut = _outline(teeth, module, -_thin(backlash), rp + 1.25 * module, rp - tip * module)
    body = Cylinder(rp + 1.25 * module + wall, thickness, align=_MIN)
    return Part((body - _raise(cut, thickness, rp, helix)).wrapped)


def planet_counts(sun: int, planet: int, module: float = 1.5) -> list[int]:
    """How many planets fit evenly around this sun without touching each other."""
    c = gear_distance(sun, planet, module)
    return [n for n in range(2, 13) if (2 * sun + 2 * planet) % n == 0
            and 2 * c * math.sin(math.pi / n) >= (planet + 2) * module + 0.5]


def planetary(sun: int = 12, planet: int = 12, planets: int = 4, module: float = 1.5,
              thickness: float = 12, *, bore: float = 0, planet_bore: float = 0,
              helix: float = 25, wall: float = 4) -> tuple[Part, Part, Part]:
    """A planetary gear set (a gear bearing) that prints assembled: (sun, planets, ring).

    The herringbone teeth hold it together, so it needs no carrier or screws; twist it
    once to free it. The ring gets sun + 2 * planet teeth. With the ring held still and a
    carrier in the planets' bores, the carrier turns 1 + ring/sun times slower than the sun.
    Put all three in one Body (a fidget, a bearing) or give them colours in one group.
    """
    sun, planet = _check(sun, module), _check(planet, module)
    if abs(helix) < 10:
        raise ValueError("a printed-in-place set needs herringbone teeth (helix 15-30) or the "
                         "planets fall out")
    ring = sun + 2 * planet
    ok = planet_counts(sun, planet, module)
    if planets not in ok:
        why = "can't be spaced evenly" if (sun + ring) % planets else "don't fit without touching"
        raise ValueError(f"{planets} planets {why} around a {sun} tooth sun with {planet} tooth "
                         f"planets; use {ok} planets or other tooth counts")
    c = gear_distance(sun, planet, module)
    # every flank gets half the print-in-place gap, so the set can't fuse
    # (slanted teeth come closer than their end view shows, hence the cosine)
    play = 2 * profile().fit("print_in_place") / math.cos(math.radians(helix))
    s = gear(sun, module, thickness, bore, helix=helix, backlash=play)
    one = gear(planet, module, thickness, planet_bore, helix=-helix, backlash=play)
    ps = []
    for k in range(planets):
        at = 360 * k / planets
        t = math.radians(at)
        ps.append(Pos(c * math.cos(t), c * math.sin(t), 0) *
                  Rot(0, 0, _mesh_turn(sun, planet, at)) * one)
    # the ring's gap must meet the first planet's outer tooth
    turn = (planet - 1) / 2 * 360 / ring
    r = Rot(0, 0, turn) * ring_gear(ring, module, thickness, wall=wall, helix=-helix,
                                    backlash=play, tip=0.8 if planet >= 12 else 0.6)
    from .joints import _compound

    return s, _compound(*ps), r


__all__ = ["gear", "gear_distance", "gear_pair", "planet_counts", "planetary", "rack", "ring_gear"]
