"""Boxes with lids that fit, for electronics and everything else.

    case = enclosure(90, 60, 25)                         # inside size; a lid that snaps on
    case = enclosure(90, 60, 25, lid="screws")           # four M3 screws in the corners
    case.box += case.floor * standoffs("raspberry_pi_4") # screw posts under a board
    case.box -= on(face(case.box, "+X")) * port(12, 7)   # opening for a plug
    case.lid -= on(top(case.lid)) * vents(50, 30)        # cooling slots
    return Scene(*case.bodies(color="#2C6FD3"))          # box + lid, each lying printably

Everything is in assembled coordinates: the box stands on z=0, the lid sits on it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from build123d import (Align, Axis, Box, Cylinder, Location, Part, Plane, Polygon, Pos,
                       RectangleRounded, Rot, chamfer, extrude)

from ..api import Body
from ..profiles import profile
from .holes import hole, insert_hole

_MIN = (Align.CENTER, Align.CENTER, Align.MIN)


def _rr(w: float, d: float, r: float, h: float, z: float = 0) -> Part:
    r = min(r, w / 2 - 0.01, d / 2 - 0.01)
    face = RectangleRounded(w, d, r) if r > 0.05 else None
    s = extrude(face, h, dir=(0, 0, 1)) if face is not None else Box(w, d, h, align=_MIN)
    return Part((Pos(0, 0, z) * s).wrapped)


@dataclass
class Enclosure:
    """box and lid (change them with += and -=), and where things are."""

    box: Part
    lid: Part
    inside: tuple[float, float, float]
    outside: tuple[float, float, float]
    wall: float

    @property
    def floor(self) -> Location:
        """The middle of the inside floor: case.box += case.floor * standoffs(...)"""
        return Location((0, 0, self.wall))

    def bodies(self, color: str = "#2C6FD3", lid_color: str | None = None,
               name: str = "") -> list[Body]:
        """Box and lid as separate pieces; the lid prints upside down, so no supports."""
        pre = f"{name} " if name else ""
        return [Body(self.box, name=f"{pre}box", color=color, group=f"{pre}box"),
                Body(self.lid, name=f"{pre}lid", color=lid_color or color, group=f"{pre}lid",
                     orientation=(180, 0, 0))]


def _ridge(length: float, r: float) -> Part:
    """A 45 degree ridge along X, centred: prints on an upright wall without support."""
    prof = Plane.YZ * Polygon((0, -r), (r, 0), (0, r), (-r, 0), align=None)
    return Part(extrude(prof, length / 2, both=True).wrapped)


def enclosure(length: float, width: float, height: float, *, wall: float = 2.0,
              lid: str = "snap", radius: float = 3.0, screw: str = "M3",
              inserts: bool = False, snap: float = 0.35) -> Enclosure:
    """A box with `length` x `width` x `height` mm of clear space inside, and its lid.

    lid="snap": a skirt with ridges that click into grooves (snap = mm of grip per side; more
    holds tighter). lid="screws": countersunk screws into corner posts, which stand outside the
    clear space; inserts=True sizes the posts for heat-set inserts. radius rounds the upright
    corners, as far as the inside space allows.
    """
    prof = profile()
    if min(length, width, height) < 8:
        raise ValueError("the inside must be at least 8 mm in every direction")
    if wall < 2 * prof.min_wall - 0.5:
        raise ValueError(f"walls need about {2 * prof.min_wall - 0.5:.1f} mm or more for the lid "
                         "to hold")
    if lid not in ("snap", "screws"):
        raise ValueError('lid must be "snap" or "screws"')
    gap = prof.fit("sliding")
    skirt = max(1.2, prof.min_wall)
    if lid == "screws":
        hole_d = insert_hole(screw).bounding_box().size.X if inserts else \
            hole(screw=screw, fit="tap", depth=5).bounding_box().size.X
        post = hole_d + 2 * max(1.6, 1.5 * prof.min_wall)
        il, iw, skirt_h = length + 2 * post + 0.1, width, 2.0
        if width < 2 * post + 2:
            raise ValueError(f"too narrow for {screw} corner posts; make it {2 * post + 2:.0f} mm "
                             "wide or use lid=\"snap\"")
        ih = height + skirt_h
    else:
        post = 0.0
        skirt_h = 5.0
        # the skirt hangs inside the walls, so the clear space starts inside it
        il, iw = length + 2 * (skirt + gap), width + 2 * (skirt + gap)
        ih = height
    ol, ow, oh = il + 2 * wall, iw + 2 * wall, ih + wall
    # Corners only as round as leaves the inside clear (and the corner posts whole); a rounder
    # outside over a squarer inside would leave the corners too thin.
    ri = min(max(0.0, radius - wall), 0.9 * post if post else 3.0 * (skirt + gap))
    radius = min(radius, ri + wall) if radius >= 1 else 0.0
    box = _rr(ol, ow, radius, oh)
    box = chamfer([e for e in box.edges().group_by(Axis.Z)[0]], 0.4)     # no elephant's foot
    box -= _rr(il, iw, ri, ih + 1, wall)
    top_ = _rr(ol, ow, radius, wall, oh)
    top_ = chamfer([e for e in top_.edges().group_by(Axis.Z)[-1]], 0.4)
    if lid == "screws":
        for sx in (-1, 1):
            for sy in (-1, 1):
                x, y = sx * (il - post) / 2, sy * (iw - post) / 2
                box += Pos(x, y, wall - 0.01) * Box(post + 0.02, post + 0.02, ih + 0.01, align=_MIN) \
                    & _rr(ol - 0.2, ow - 0.2, max(radius - 0.1, 0), oh)
                cut = insert_hole(screw) if inserts else \
                    hole(screw=screw, fit="tap", depth=min(ih - 1, 12))
                box -= Pos(x, y, oh) * cut
                top_ -= Pos(x, y, oh + wall) * hole(screw=screw, through=True, head="countersunk")
        # a lip between the posts keeps the lid centred
        inner = length - 2 * gap
        lip = _rr(inner, iw - 2 * gap, 0, skirt_h, oh - skirt_h) - \
            _rr(inner - 2 * skirt, iw - 2 * gap - 2 * skirt, 0, skirt_h, oh - skirt_h)
        top_ += lip
    else:
        sl, sw = il - 2 * gap, iw - 2 * gap
        top_ += _rr(sl, sw, max(ri - gap, 0), skirt_h, oh - skirt_h) - \
            _rr(sl - 2 * skirt, sw - 2 * skirt, max(ri - gap - skirt, 0), skirt_h, oh - skirt_h)
        r = snap + gap
        z = oh - skirt_h + 1.6
        run = 0.5 * (il - 2 * ri)
        for s in (-1, 1):
            top_ += (Pos(0, s * sw / 2, z) * _ridge(run, r))
            box -= Pos(0, s * iw / 2, z) * _ridge(run + 2, r - gap + 0.1 if r - gap > 0.3 else r)
        # a fingernail notch to open it
        box -= Pos(ol / 2, 0, oh) * Rot(0, 45, 0) * Box(1.6, 14, 1.6)
    return Enclosure(Part(box.wrapped), Part(top_.wrapped), (length, width, height),
                     (ol, ow, oh + wall), wall)


def _board(name: str) -> tuple[list[tuple[float, float]], str]:
    from ..reference import size

    b: Any = size(name)
    if not hasattr(b, "hole_spacing_x"):
        raise ValueError(f"'{name}' has no mounting holes in the size table; pass points=[(x, y), …]")
    x0, y0 = -b.width / 2 + b.hole_inset, -b.height / 2 + b.hole_inset
    pts = [(x0 + i * b.hole_spacing_x, y0 + j * b.hole_spacing_y) for i in (0, 1) for j in (0, 1)]
    return pts, "M2.5" if b.hole_d < 3 else "M3"


def standoffs(points: str | list[tuple[float, float]], height: float = 5, *,
              screw: str | None = None, d: float | None = None) -> Part:
    """Posts that screws thread into, standing on z=0: standoffs("raspberry_pi_4") centres the
    board on the origin, or give the hole positions: standoffs([(0, 0), (30, 0)], screw="M3").
    The hole goes the post's full height."""
    if isinstance(points, str):
        points, s = _board(points)
        screw = screw or s
    screw = screw or "M3"
    cut = hole(screw=screw, fit="tap", depth=height)
    od = d or cut.bounding_box().size.X + 2 * max(1.6, 2 * profile().min_wall)
    out = None
    for x, y in points:
        p = Pos(x, y, 0) * Cylinder(od / 2, height, align=_MIN) - Pos(x, y, height) * cut
        out = p if out is None else out + p
    return Part(out.wrapped)


def port(width: float, height: float, *, depth: float = 20, radius: float = 1.0,
         clearance: float = 0.5) -> Part:
    """A rounded opening for a plug or switch; cut it with on(face(box, "+X"), at=(x, up)).
    Sized width x height plus `clearance` per side. Openings wider than the material can
    bridge get a 45 degree peaked top, so they print without support."""
    w, h = width + 2 * clearance, height + 2 * clearance
    tool = Pos(0, 0, -depth) * extrude(
        RectangleRounded(w, h, min(radius, w / 2 - 0.01, h / 2 - 0.01)), depth + 1, dir=(0, 0, 1))
    if w > profile().material.max_bridge_mm:
        tip = min(w / 2, 8.0)
        roof = Polygon((-w / 2, h / 2 - radius), (w / 2, h / 2 - radius), (w / 2 - tip, h / 2 + tip - radius),
                       (-w / 2 + tip, h / 2 + tip - radius), align=None) if w > 2 * tip else \
            Polygon((-w / 2, h / 2 - radius), (w / 2, h / 2 - radius), (0, h / 2 + w / 2 - radius), align=None)
        tool += Pos(0, 0, -depth) * extrude(roof, depth + 1, dir=(0, 0, 1))
    return Part(tool.wrapped)


def vents(width: float, height: float, *, slot: float = 2.0, bar: float = 2.0,
          depth: float = 20) -> Part:
    """Cooling slots filling width x height; cut them into a lid or wall with on(...). The slots
    run along the height, so on an upright wall only their 2 mm ends are bridged."""
    if slot < 1 or bar < profile().min_wall:
        raise ValueError(f"slots need 1 mm or more and bars {profile().min_wall} mm or more")
    n = max(1, int((width + bar) // (slot + bar)))
    out = None
    for i in range(n):
        x = (i - (n - 1) / 2) * (slot + bar)
        s = Pos(x, 0, -depth) * extrude(RectangleRounded(slot, height, slot / 2 - 0.01), depth + 1,
                                        dir=(0, 0, 1))
        out = s if out is None else out + s
    return Part(out.wrapped)


__all__ = ["Enclosure", "enclosure", "port", "standoffs", "vents"]
