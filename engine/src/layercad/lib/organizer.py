"""Gridfinity bins with pockets shaped to the things they hold.

    items = [item_box(85, 55, 18, "battery bank"), item_round(25, 60, "glue stick"),
             item_outline(points_mm, 12, "pliers")]          # or trace_photo(...)
    fit = gridfinity_fit(items)                              # picks the smallest bin
    return Scene(Body(fit.bin, name="organizer"))
    print(fit.summary())                                     # cells, height, layout

Each outline is turned so its long side runs along the bin, the outlines are packed
(shelf packing, longest first), and the bin is the smallest grid that holds them. Every
pocket is the outline plus `clearance`, as deep as the object is tall (so it sits flush
with the top), with a finger notch on its long side to lift it out. Names can be engraved
next to the pockets (labels=True). Pockets keep 7 mm of base under them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from build123d import Align, Cylinder, Kind, Part, Polygon, Pos, Rot, extrude, offset

from . import gridfinity as gf

POCKET_GAP = 3.0      # plastic between neighbouring pockets
EDGE = 1.5            # plastic between a pocket and the inside of the wall
FLOOR_UNDER = 1.2     # floor under the deepest pocket, above the 7 mm base
LABEL_BAND = 6.0      # room under a pocket for its engraved name


@dataclass
class Item:
    """Something to hold: its outline seen from above (mm, any position) and height."""
    outline: list[tuple[float, float]]
    height: float
    name: str = ""
    clearance: float | None = None      # None: the fit's default

    def size(self) -> tuple[float, float]:
        a = np.asarray(self.outline)
        return tuple(a.max(0) - a.min(0))


def item_box(width: float, depth: float, height: float, name: str = "",
             corner: float = 0.0) -> Item:
    """A rectangular thing (a battery bank, a deck of cards)."""
    w, d = width / 2, depth / 2
    if corner <= 0:
        pts = [(-w, -d), (w, -d), (w, d), (-w, d)]
    else:
        pts = []
        for cx, cy, a0 in ((w - corner, -d + corner, -90), (w - corner, d - corner, 0),
                           (-w + corner, d - corner, 90), (-w + corner, -d + corner, 180)):
            for k in range(9):
                a = math.radians(a0 + k * 90 / 8)
                pts.append((cx + corner * math.cos(a), cy + corner * math.sin(a)))
    return Item(pts, height, name)


def item_round(diameter: float, height: float, name: str = "") -> Item:
    """A round thing standing up (a jar, a spool) or a coin."""
    r = diameter / 2
    return Item([(r * math.cos(2 * math.pi * k / 72), r * math.sin(2 * math.pi * k / 72))
                 for k in range(72)], height, name)


def item_outline(points: list[tuple[float, float]], height: float, name: str = "") -> Item:
    """Any outline, in mm, e.g. from trace_photo()."""
    return Item([(float(x), float(y)) for x, y in points], height, name)


# --- geometry helpers --------------------------------------------------------------------

def _cross(a, b) -> float:
    return float(a[0] * b[1] - a[1] * b[0])


def _hull(pts: np.ndarray) -> np.ndarray:
    pts = np.unique(pts, axis=0)
    if len(pts) < 3:
        return pts
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]

    def half(ps):
        out = []
        for p in ps:
            while len(out) >= 2 and _cross(out[-1] - out[-2], p - out[-2]) <= 0:
                out.pop()
            out.append(p)
        return out
    lo, hi = half(pts), half(pts[::-1])
    return np.array(lo[:-1] + hi[:-1])


def _upright(pts: np.ndarray) -> np.ndarray:
    """Turned so the smallest bounding rectangle is axis-aligned, long side along X."""
    hull = _hull(pts)
    best, best_a = None, 0.0
    for i in range(len(hull)):
        e = hull[(i + 1) % len(hull)] - hull[i]
        a = -math.atan2(e[1], e[0])
        r = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        q = hull @ r.T
        area = np.prod(q.max(0) - q.min(0))
        if best is None or area < best:
            best, best_a = area, a
    r = np.array([[math.cos(best_a), -math.sin(best_a)], [math.sin(best_a), math.cos(best_a)]])
    out = pts @ r.T
    w, d = out.max(0) - out.min(0)
    if d > w:
        out = out @ np.array([[0, -1], [1, 0]]).T
    return out - out.min(0)


@dataclass
class _Placed:
    item: Item
    pts: np.ndarray           # outline in bin coordinates (mm), upright and placed
    w: float
    d: float
    x: float = 0.0            # lower-left of the item's box (pocket outline is bigger)
    y: float = 0.0


def _pack(boxes: list[_Placed], width: float) -> float | None:
    """Shelf-pack into `width`; returns the depth used (None if something is too wide).
    Tries each item turned 90 degrees when that fits a shelf better."""
    x = y = row = 0.0
    for b in sorted(boxes, key=lambda b: -b.d):
        w, d = b.w, b.d
        if w > width:
            if d <= width:                           # turn it
                b.pts = b.pts @ np.array([[0, -1], [1, 0]]).T
                b.pts -= b.pts.min(0)
                b.w, b.d = d, w
                w, d = b.w, b.d
            else:
                return None
        if x > 0 and x + w > width:
            x, y, row = 0.0, y + row + POCKET_GAP, 0.0
        b.x, b.y = x, y
        x += w + POCKET_GAP
        row = max(row, d)
    return y + row


def _notch_r(w: float, d: float) -> float:
    """Finger notch radius for an item w x d (mm)."""
    return min(9.0, max(6.0, min(w, d) * 0.3))


@dataclass
class Fit:
    bin: Part
    cells: tuple[int, int]
    units: int
    pockets: list[dict] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"{self.cells[0]} x {self.cells[1]} cells, {self.units} units "
                 f"({self.units * 7} mm) tall, {len(self.pockets)} pocket(s):"]
        for p in self.pockets:
            lines.append(f"- {p['name'] or 'item'}: {p['w']:.0f} x {p['d']:.0f} mm, "
                         f"{p['depth']:.0f} mm deep")
        return "\n".join(lines)


def gridfinity_fit(items: list[Item], *, clearance: float = 1.0, cells: tuple[int, int] | None = None,
                   units: int | None = None, max_cells: int = 6, notch: bool = True,
                   labels: bool = False, flush: bool = True, magnets: bool | str = False,
                   wall: float = 1.2) -> Fit:
    """The smallest Gridfinity bin with a pocket for each item (see the module doc).

    clearance: gap all round each pocket, mm (1.0 suits traced photos; 0.4-0.6 for
    measured parts). cells / units: force a size. flush: pockets as deep as the items
    are tall (False: half as deep, easier to grab). labels: engrave names beside pockets.
    """
    if not items:
        raise ValueError("give at least one item")
    margin = clearance + EDGE
    deep = max(i.height for i in items)
    placed = []
    for it in items:
        c = clearance if it.clearance is None else it.clearance
        p = _upright(np.asarray(it.outline, float))
        w, d = p.max(0)
        # room for the name strip below and the finger notch above, reserved in the packing
        extra = (LABEL_BAND if labels and it.name else 0) + (_notch_r(w, d) if notch else 0)
        placed.append(_Placed(it, p, w + 2 * c, d + 2 * c + extra))
    # smallest grid (fewest cells, then squarest) whose inside holds the packing
    options = [cells] if cells else sorted(
        ((cx, cy) for cx in range(1, max_cells + 1) for cy in range(1, max_cells + 1)),
        key=lambda c: (c[0] * c[1], abs(c[0] - c[1])))
    chosen = None
    for cx, cy in options:
        inner_w = cx * gf.PITCH - 2 * gf.GAP - 2 * wall - 2 * EDGE
        inner_d = cy * gf.PITCH - 2 * gf.GAP - 2 * wall - 2 * EDGE
        trial = [_Placed(b.item, b.pts.copy(), b.w, b.d) for b in placed]
        used = _pack(trial, inner_w)
        if used is not None and used <= inner_d:
            chosen = (cx, cy, inner_w, inner_d, trial)
            break
    if chosen is None:
        big = max(placed, key=lambda b: b.w * b.d)
        raise ValueError(f"these don't fit in {max_cells} x {max_cells} cells (largest: "
                         f"{big.item.name or 'an item'}, {big.w:.0f} x {big.d:.0f} mm); "
                         "split them over several bins or raise max_cells")
    cx, cy, inner_w, inner_d, boxes = chosen
    depth_of = (lambda it: it.height) if flush else (lambda it: max(it.height / 2, 5.0))
    need = gf.BASE_H + FLOOR_UNDER + max(depth_of(i) for i in items)
    u = units or max(2, math.ceil(need / gf.UNIT_H))
    if u * gf.UNIT_H < need:
        raise ValueError(f"{u} units is too short for a {deep:.0f} mm deep pocket; "
                         f"use {math.ceil(need / gf.UNIT_H)}")
    H = u * gf.UNIT_H
    part = gf.gridfinity_bin(cx, cy, u, solid=True, wall=wall, magnets=magnets)
    # centre the packing in the bin
    used_w = max(b.x + b.w for b in boxes)
    used_d = max(b.y + b.d for b in boxes)
    ox, oy = -used_w / 2, -used_d / 2
    pockets = []
    half_w, half_d = inner_w / 2, inner_d / 2
    for b in boxes:
        it = b.item
        c = clearance if it.clearance is None else it.clearance
        band = LABEL_BAND if labels and it.name else 0.0
        w0, d0 = b.pts.max(0)                        # the item itself, before clearance
        nr = _notch_r(w0, d0) if notch else 0.0
        x0, y0 = b.x + ox, b.y + oy + band          # the pocket's box (clearance included)
        x1, y1 = x0 + b.w, y0 + (b.d - band - nr)
        pts = b.pts + np.array([x0 + c, y0 + c])
        depth = depth_of(it)
        face = offset(Polygon(*[tuple(p) for p in pts], align=None), c, kind=Kind.ARC)
        part -= Pos(0, 0, H - depth) * extrude(face, depth + 0.01, dir=(0, 0, 1))
        cxy = pts.mean(0)
        if notch:
            # a finger notch in the room reserved above the pocket's long side
            nz = min(depth, 15.0)
            part -= Pos((x0 + x1) / 2, y1, H - nz) * Cylinder(
                nr, nz + 0.01, align=(Align.CENTER, Align.CENTER, Align.MIN))
        if labels and it.name:
            from .text import engrave

            part -= Pos((x0 + x1) / 2, y0 - band / 2, H) * engrave(it.name[:24], size=4,
                                                               depth=0.6)
        pockets.append({"name": it.name, "w": x1 - x0, "d": y1 - y0, "depth": depth,
                        "at": (float(cxy[0]), float(cxy[1]))})
    return Fit(bin=part, cells=(cx, cy), units=u, pockets=pockets)


__all__ = ["Fit", "Item", "gridfinity_fit", "item_box", "item_outline", "item_round"]
