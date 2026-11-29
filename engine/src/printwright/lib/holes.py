"""Holes for real hardware, sized for printing.

Every tool here is a solid to *subtract*. Its top sits at z=0 and it goes down into -Z,
so `part -= on(face) * hole(...)` drills into the face. Diameters include the active
material's hole-shrink compensation, so a printed M3 clearance hole really fits an M3 screw.
"""

from __future__ import annotations

import math

from build123d import Align, Cone, Cylinder, Part, Pos, RegularPolygon, extrude

from ..profiles import profile

_TOP = (Align.CENTER, Align.CENTER, Align.MAX)
_EPS = 0.01  # tools poke this far above the surface so cuts never leave a skin

# ISO 273 clearance holes, ISO 4762 socket heads, ISO 10642 countersunk heads,
# ISO 4032 hex nuts, and common brass heat-set inserts (hole diameter, depth).
SCREWS: dict[str, dict[str, float]] = {
    "M2":   dict(d=2.0, close=2.2, clearance=2.4, tap=1.7, head_d=3.8, head_h=2.0, csk_d=4.4,  nut_af=4.0,  nut_h=1.6, insert_d=3.2, insert_h=4.0),
    "M2.5": dict(d=2.5, close=2.7, clearance=2.9, tap=2.1, head_d=4.5, head_h=2.5, csk_d=5.5,  nut_af=5.0,  nut_h=2.0, insert_d=3.6, insert_h=5.7),
    "M3":   dict(d=3.0, close=3.2, clearance=3.4, tap=2.5, head_d=5.5, head_h=3.0, csk_d=6.72, nut_af=5.5,  nut_h=2.4, insert_d=4.0, insert_h=5.7),
    "M4":   dict(d=4.0, close=4.3, clearance=4.5, tap=3.3, head_d=7.0, head_h=4.0, csk_d=8.96, nut_af=7.0,  nut_h=3.2, insert_d=5.6, insert_h=8.1),
    "M5":   dict(d=5.0, close=5.3, clearance=5.5, tap=4.2, head_d=8.5, head_h=5.0, csk_d=11.2, nut_af=8.0,  nut_h=4.7, insert_d=6.4, insert_h=9.5),
    "M6":   dict(d=6.0, close=6.4, clearance=6.6, tap=5.0, head_d=10., head_h=6.0, csk_d=13.44, nut_af=10., nut_h=5.2, insert_d=8.0, insert_h=12.7),
    "M8":   dict(d=8.0, close=8.4, clearance=9.0, tap=6.8, head_d=13., head_h=8.0, csk_d=17.92, nut_af=13., nut_h=6.8, insert_d=9.7, insert_h=12.7),
}

THROUGH = 1000.0


def _screw(screw: str) -> dict[str, float]:
    if screw not in SCREWS:
        raise ValueError(f"unknown screw '{screw}'; choose one of {list(SCREWS)}")
    return SCREWS[screw]


def _comp(d: float) -> float:
    """Printed holes come out small; widen by the material's measured shrink."""
    return d + profile().material.hole_shrink_mm


def hole(
    d: float | None = None,
    *,
    screw: str | None = None,
    fit: str | None = None,
    depth: float | None = None,
    through: bool = False,
    head: str = "none",
) -> Part:
    """A round hole tool.

    hole(d=5, depth=10)                         plain 5 mm hole, 10 mm deep
    hole(screw="M3", through=True)              M3 clearance hole all the way through
    hole(screw="M3", fit="tap", depth=8)        pilot hole an M3 screw threads into
    hole(screw="M4", head="socket", through=True)      counterbored for a socket-head cap screw
    hole(screw="M4", head="countersunk", through=True) 90 degree countersink

    For screws, fit is "clearance" (default; screw slides through), "close" (locates the
    screw) or "tap" (screw cuts its own thread in plastic).
    For plain diameters, fit names a profile fit so a d mm peg goes in:
    hole(d=5, depth=6, fit="press" | "snug" | "sliding" | "loose" | "print_in_place").
    """
    if (d is None) == (screw is None):
        raise ValueError("give exactly one of d= (diameter in mm) or screw= (e.g. 'M3')")
    if depth is None and not through:
        raise ValueError("give depth= in mm, or through=True")
    if depth is not None and depth <= 0:
        raise ValueError("depth must be positive")
    depth = THROUGH if through else depth
    s = _screw(screw) if screw else None
    if s:
        fit = fit or "clearance"
        if fit not in ("clearance", "close", "tap"):
            raise ValueError("screw holes take fit='clearance', 'close' or 'tap'")
        dia = _comp(s[fit])
    else:
        dia = _comp(d + (2 * profile().fit(fit) if fit else 0.0))
    tool = Pos(0, 0, _EPS) * Cylinder(dia / 2, depth + _EPS, align=_TOP)
    if head != "none":
        if not s:
            raise ValueError("head= needs screw=, so the head size is known")
        if head == "socket":
            hd = _comp(s["head_d"]) + 0.4
            tool += Pos(0, 0, _EPS) * Cylinder(hd / 2, s["head_h"] + 0.2 + _EPS, align=_TOP)
        elif head == "countersunk":
            cd = _comp(s["csk_d"])
            h = (cd - dia) / 2  # 90 degree cone
            tool += Pos(0, 0, _EPS) * Cylinder(cd / 2, _EPS, align=_TOP)
            tool += Cone(dia / 2, cd / 2, h, align=_TOP)  # wide end at the surface
        else:
            raise ValueError("head must be 'none', 'socket' or 'countersunk'")
    return tool


def insert_hole(screw: str = "M3", *, extra_depth: float = 1.0) -> Part:
    """Hole for a brass heat-set insert, with room below for melted plastic."""
    s = _screw(screw)
    depth = s["insert_h"] + extra_depth
    return Pos(0, 0, _EPS) * Cylinder(s["insert_d"] / 2, depth + _EPS, align=_TOP)


def nut_trap(screw: str = "M3", *, depth: float | None = None, fit: str = "snug") -> Part:
    """Hexagonal pocket a nut drops into (points down -Z from z=0)."""
    s = _screw(screw)
    gap = profile().fit(fit)
    af = s["nut_af"] + 2 * gap  # across flats
    depth = depth if depth is not None else s["nut_h"] + 0.2
    circ_r = af / 2 / math.cos(math.pi / 6)
    hexa = RegularPolygon(circ_r, 6)
    return Pos(0, 0, _EPS - depth - _EPS) * extrude(hexa, depth + _EPS)


__all__ = ["SCREWS", "THROUGH", "hole", "insert_hole", "nut_trap"]
