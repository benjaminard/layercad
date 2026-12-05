"""Gridfinity, to the spec: bins, baseplates, and baseplates that fill your drawer.

Gridfinity (open source, by Zack Freedman) is a 42 mm grid of baseplates that bins drop
into. Dimensions follow gridfinity-rebuilt-openscad (MIT), the reference implementation
most bins on MakerWorld and Printables are made with (see docs/frameworks.md):

    pitch 42 mm, bins 41.5 mm (0.25 mm gap per side), height units of 7 mm
    foot:  45 deg 0.8, vertical 1.8, 45 deg 2.15 (4.75 tall), bridge to 7 mm
    plate: 45 deg 0.7, vertical 1.8, 45 deg 2.15 (4.65) on a 0.35 mm straight section
    lip:   45 deg 0.7, vertical 1.8, 45 deg 1.9 (4.4), on a 1.2 mm vertical support
    magnets 6 x 2 mm in 6.5 x 2.4 mm holes, 13 mm from each cell centre, M3 screws

    gridfinity_bin(2, 1, 6)                         2 x 1 cells, 6 units (42 mm) + lip
    gridfinity_bin(1, 1, 3, magnets="press", label="left", scoop=True, dividers=2)
    gridfinity_bin(2, 2, 6, solid=True)             then cut pockets into the top
    gridfinity_baseplate(4, 3)                      a 4 x 3 frame (5 mm, open pockets)
    gridfinity_baseplate(4, 3, magnets=True)        with a floor holding magnets
    plate = gridfinity_drawer(width=380, depth=505) fills a drawer: whole cells plus a
                                                    border that takes up the slack, cut
                                                    into pieces that fit your printer
    return Scene(*plate.bodies("baseplate"))
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from build123d import (Align, Box, Cylinder, Part, Polygon, Pos, RectangleRounded, Rot,
                       extrude)

from ..profiles import profile

PITCH = 42.0          # grid pitch
UNIT_H = 7.0          # height unit
GAP = 0.25            # bin clearance per side (41.5 mm for a 1 x 1)
FOOT_H = 4.75         # foot profile height
BASE_H = 7.0          # foot + bridge: the bin's inside floor sits here
BIN_R = 3.75          # outer corner radius of a bin
LIP_H = 4.4           # stacking lip, nominal
LIP_DEPTH = 2.6       # lip from the outer wall to its inner tip
LIP_SUPPORT = 1.2     # vertical section under the lip's inner tip
LIP_TOP_FLAT = 0.4    # the lip's knife-edge top is cut to a printable 0.4 mm flat
PLATE_H = 5.0         # thin baseplate: 4.65 profile on 0.35 straight
PLATE_PROFILE_H = 4.65
PLATE_R = 4.0         # outer corner radius of a baseplate
MAGNET_D, MAGNET_DEPTH = 6.5, 2.4
MAGNET_RIB_D = 5.9    # crush ribs: inner diameter of the 8 ribs (press fit, no glue)
SCREW_D, SCREW_DEPTH = 3.0, 6.0
HOLE_OFFSET = 13.0    # magnet/screw holes from the cell centre in X and Y
PLATE_FLOOR = 3.4     # magnet baseplate floor: 2.4 hole + 1 mm under it
TAB_DEPTH = 13.0      # label tab: how far it reaches into the bin (12 mm label + edge)

_BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)


def _rr(w: float, d: float, r: float):
    return RectangleRounded(w, d, max(min(r, w / 2 - 0.01, d / 2 - 0.01), 0.05))


def _slab(w: float, d: float, r: float, z0: float, h: float, taper: float = 0.0) -> Part:
    """A rounded-rectangle prism from z0, h tall; taper > 0 shrinks going up (degrees)."""
    return Pos(0, 0, z0) * extrude(_rr(w, d, r), h, taper=taper, dir=(0, 0, 1))


def _cells(x: int, y: int):
    for i in range(x):
        for j in range(y):
            yield (i - (x - 1) / 2) * PITCH, (j - (y - 1) / 2) * PITCH


# --- bins ------------------------------------------------------------------------------

def _foot() -> Part:
    """One cell's foot: 45 / vertical / 45, from 35.6 mm at the bottom to 41.5 at 4.75."""
    w = PITCH - 2 * GAP - 2 * (0.8 + 2.15)          # 35.6
    a = _slab(w, w, 0.8, 0, 0.8, -45)
    b = _slab(w + 1.6, w + 1.6, 1.6, 0.8, 1.8)
    c = _slab(w + 1.6, w + 1.6, 1.6, 2.6, 2.15, -45)
    return a + b + c


def _magnet_hole(kind: str | bool) -> Part:
    """A magnet hole from z=0 up. 'press': 8 crush ribs grip a 6 x 2 magnet without glue."""
    if kind == "press":
        r_out, r_in, n = MAGNET_D / 2, MAGNET_RIB_D / 2, 8
        mid, amp = (r_out + r_in) / 2, (r_out - r_in) / 2
        pts = []
        for k in range(96):
            t = 2 * math.pi * k / 96
            r = mid + amp * math.cos(n * t)
            pts.append((r * math.cos(t), r * math.sin(t)))
        return Pos(0, 0, -0.01) * extrude(Polygon(*pts, align=None), MAGNET_DEPTH + 0.01,
                                          dir=(0, 0, 1))
    return Pos(0, 0, -0.01) * Cylinder(MAGNET_D / 2, MAGNET_DEPTH + 0.01, align=_BOTTOM)


def gridfinity_bin(x: int = 1, y: int = 1, units: int = 3, *, wall: float = 1.2,
                   floor: float | None = None, lip: bool = True,
                   magnets: bool | str = False, screws: bool = False,
                   dividers: int = 0, dividers_y: int = 0, label: bool | str = False,
                   scoop: bool | float = False, solid: bool = False) -> Part:
    """A Gridfinity bin `x` by `y` cells, `units` x 7 mm tall, plus the stacking lip.

    magnets: True / "glue" (plain 6.5 mm holes) or "press" (crush ribs, no glue needed)
    screws: M3 holes at the same spots (through the magnet holes if both)
    dividers / dividers_y: walls splitting the inside into equal compartments along X / Y
    label: a tab along the back wall for a 12 mm label: True or "full", "left", "right"
    scoop: a curved front so small parts slide out (True, or 0-1 for how big)
    floor: extra floor above the 7 mm base (default 0)
    solid: no inside cut, for your own pockets (cut down from the top at z = units * 7)
    """
    if x < 1 or y < 1 or units < 2:
        raise ValueError("bins are at least 1 x 1 cells and 2 units tall")
    if wall < profile().min_wall:
        raise ValueError(f"wall {wall} mm is thinner than {profile().min_wall} mm (two lines)")
    W, D = x * PITCH - 2 * GAP, y * PITCH - 2 * GAP
    H = units * UNIT_H
    part = None
    for cx, cy in _cells(x, y):
        f = Pos(cx, cy, 0) * _foot()
        part = f if part is None else part + f
    top = H + (LIP_H - LIP_TOP_FLAT if lip else 0)
    part += _slab(W, D, BIN_R, FOOT_H, top - FOOT_H)

    def inset(d: float, z0: float, h: float, taper: float = 0.0) -> Part:
        return _slab(W - 2 * d, D - 2 * d, max(BIN_R - d, 0.6), z0, h, taper)

    z_floor = BASE_H + (floor or 0.0)
    if lip:
        # the lip: what a bin stacked on top drops into (the foot profile, inverted)
        part -= inset(LIP_DEPTH, H - 0.01, 0.71, -45)
        part -= inset(LIP_DEPTH - 0.7, H + 0.7, 1.8)
        part -= inset(LIP_DEPTH - 0.7, H + 2.5, 1.91, -45)
    if not solid:
        # inside: straight walls, then 45 deg in to the lip's tip, 1.2 straight, the lip
        z_support = H - LIP_SUPPORT - (LIP_DEPTH - wall) if lip else H + 0.01
        if z_support <= z_floor + 1:
            raise ValueError(f"{units} units is too short for a {wall} mm wall under the lip")
        part -= inset(wall, z_floor, z_support - z_floor + 0.01)
        if lip:
            part -= inset(wall, z_support, LIP_DEPTH - wall, 45)
            part -= inset(LIP_DEPTH, H - LIP_SUPPORT - 0.01, LIP_SUPPORT + 0.02)
        iw, idp = W - 2 * wall, D - 2 * wall
        wall_top = z_support - 0.5
        for k in range(1, dividers + 1):
            xk = -iw / 2 + k * iw / (dividers + 1)
            part += Pos(xk, 0, z_floor - 0.01) * Box(1.2, idp + 0.02, wall_top - z_floor,
                                                    align=_BOTTOM)
        for k in range(1, dividers_y + 1):
            yk = -idp / 2 + k * idp / (dividers_y + 1)
            part += Pos(0, yk, z_floor - 0.01) * Box(iw + 0.02, 1.2, wall_top - z_floor,
                                                    align=_BOTTOM)
        if scoop:
            # a quarter-round ramp along the front wall: the surface faces up, no overhang
            k = 1.0 if scoop is True else float(scoop)
            r = max(3.0, min(k * (wall_top - z_floor) / 2, idp / 3))
            prof = Box(iw, r, r, align=(Align.CENTER, Align.MIN, Align.MIN))
            prof -= Pos(0, r, r) * Rot(0, 90, 0) * Cylinder(r, iw + 2)
            part += Pos(0, -idp / 2, z_floor - 0.01) * prof
        if label:
            # a shelf along the back wall, top flush under the lip support, underside 45 deg
            where = "full" if label is True else label
            tw = iw if where == "full" else min(PITCH - 2 * wall, iw)
            tx = {"full": 0.0, "left": -(iw - tw) / 2, "right": (iw - tw) / 2,
                  "center": 0.0}[where]
            depth = min(TAB_DEPTH, idp / 2)
            ztop = wall_top
            pts = [(0.01, 0), (-depth, 0), (-depth, -1.2), (0.01, -1.2 - depth - 0.01)]
            part += Pos(tx, idp / 2, ztop) * _yz(pts, tw)
    if magnets or screws:
        for cx, cy in _cells(x, y):
            for sx in (-1, 1):
                for sy in (-1, 1):
                    at = Pos(cx + sx * HOLE_OFFSET, cy + sy * HOLE_OFFSET, 0)
                    if magnets:
                        part -= at * _magnet_hole(magnets)
                    if screws:
                        part -= at * Pos(0, 0, -0.01) * Cylinder(SCREW_D / 2, SCREW_DEPTH,
                                                                 align=_BOTTOM)
    return part


def _yz(pts: list[tuple[float, float]], width: float) -> Part:
    """A (y, z) outline stretched `width` along X, centred."""
    from build123d import Plane

    face = Plane.YZ * Polygon(*pts, align=None)
    return Pos(-width / 2, 0, 0) * extrude(face, width, dir=(1, 0, 0))


# --- baseplates --------------------------------------------------------------------------

def _pocket(z0: float) -> Part:
    """One cell's pocket: 0.35 straight, then 45 deg 0.7, vertical 1.8, 45 deg 2.15 up to
    the full 42 mm opening (the ridge between cells comes to a point)."""
    w = PITCH - 2 * (0.7 + 2.15)                     # 36.3
    s = _slab(w, w, 1.15, z0 - 0.01, PLATE_H - PLATE_PROFILE_H + 0.01)
    a = _slab(w, w, 1.15, z0 + 0.35, 0.7, -45)
    b = _slab(w + 1.4, w + 1.4, 1.85, z0 + 1.05, 1.8)
    c = _slab(w + 1.4, w + 1.4, 1.85, z0 + 2.85, 2.15 + 0.01, -45)
    return s + a + b + c


def _plate(nx: int, ny: int, *, magnets: bool | str = False, screws: bool = False,
           thickness: float = 0.0, border: tuple[float, float, float, float] = (0, 0, 0, 0),
           radius: float = PLATE_R) -> Part:
    """nx x ny cells with a solid border (left, right, front, back) mm around the grid."""
    floor = max(thickness, PLATE_FLOOR if magnets else 0.0)
    l, r, f, b = border
    W, D = nx * PITCH + l + r, ny * PITCH + f + b
    ox, oy = (l - r) / 2, (f - b) / 2              # grid centre relative to plate centre
    plate = Pos(-ox, -oy, 0) * _slab(W, D, radius, 0, floor + PLATE_H)
    for cx, cy in _cells(nx, ny):
        at = Pos(cx, cy, 0)
        plate -= at * _pocket(floor)          # floor 0: the pocket opens out underneath
        if magnets or screws:
            for sx in (-1, 1):
                for sy in (-1, 1):
                    hp = Pos(cx + sx * HOLE_OFFSET, cy + sy * HOLE_OFFSET, floor)
                    if magnets:
                        plate -= hp * Rot(180, 0, 0) * _magnet_hole(magnets)
                    if screws:
                        plate -= Pos(cx + sx * HOLE_OFFSET, cy + sy * HOLE_OFFSET, -0.01) * \
                            Cylinder(SCREW_D / 2 + 0.2, floor + 0.02, align=_BOTTOM)
            if magnets and floor > 0:
                # skeleton: hollow the floor between the magnet pads to save plastic
                s = PITCH - 2 * (HOLE_OFFSET + MAGNET_D / 2 + 2.5)
                if s > 6:
                    plate -= at * _slab(s, s, 2, -0.01, floor + 0.02)
    return plate


def gridfinity_baseplate(x: int = 3, y: int = 3, *, magnets: bool | str = False,
                         screws: bool = False, thickness: float = 0.0) -> Part:
    """A Gridfinity baseplate, `x` by `y` cells.

    Plain: a 5 mm frame, open underneath (light and quick). magnets=True ("glue") or
    "press" adds a 3.4 mm floor with magnet holes under each bin corner; screws adds M3
    holes to fix it down. thickness adds a solid floor of that height."""
    if x < 1 or y < 1:
        raise ValueError("a baseplate is at least 1 x 1")
    return _plate(x, y, magnets=magnets, screws=screws, thickness=thickness)


@dataclass
class Drawer:
    """A baseplate layout for a drawer: pieces in place, ready for Scene(*d.bodies())."""
    pieces: list[Part]
    cells: tuple[int, int]
    border: tuple[float, float, float, float]
    size: tuple[float, float]
    notes: list[str] = field(default_factory=list)

    def bodies(self, name: str = "baseplate", color: str | None = "#3A3F47"):
        from ..api import Body

        if len(self.pieces) == 1:
            return [Body(self.pieces[0], name=name, color=color, group=name)]
        return [Body(p, name=f"{name} {i + 1}", color=color, group=f"{name} {i + 1}")
                for i, p in enumerate(self.pieces)]

    def summary(self) -> str:
        l, r, f, b = self.border
        return (f"{self.cells[0]} x {self.cells[1]} cells in a {self.size[0]:g} x "
                f"{self.size[1]:g} mm drawer, border {l:.1f}/{r:.1f} mm left/right, "
                f"{f:.1f}/{b:.1f} mm front/back, {len(self.pieces)} piece(s)")


def gridfinity_drawer(width: float, depth: float, *, clearance: float = 1.0,
                      align: str = "center", magnets: bool | str = False,
                      screws: bool = False, margin: float = 10.0) -> Drawer:
    """Baseplates that fill a drawer: as many whole cells as fit in `width` x `depth`
    (the drawer's inside, mm), and a solid border that takes up the rest so nothing
    slides. `clearance` is left all round so it drops in. `align`: "center", or
    "front-left" etc. to put the spare space on one side. Pieces are cut at cell
    boundaries so each fits the active printer (leaving `margin` mm)."""
    W, D = width - 2 * clearance, depth - 2 * clearance
    nx, ny = int(W // PITCH), int(D // PITCH)
    if nx < 1 or ny < 1:
        raise ValueError(f"a {width} x {depth} mm drawer is smaller than one 42 mm cell")
    sx, sy = W - nx * PITCH, D - ny * PITCH
    left = sx / 2 if "left" not in align and "right" not in align else (0 if "left" in align else sx)
    front = sy / 2 if "front" not in align and "back" not in align else (0 if "front" in align else sy)
    border = (left, sx - left, front, sy - front)

    bed = profile().printer.build_volume
    bx, by = bed[0] - margin, bed[1] - margin
    # split the cells into columns/rows of pieces that fit the bed, borders included
    cols = _chunks(nx, border[0], border[1], bx)
    rows = _chunks(ny, border[2], border[3], by)
    pieces, notes = [], []
    gx0 = -W / 2 + border[0]                      # grid's left edge in drawer coordinates
    gy0 = -D / 2 + border[2]
    for (ci0, ci1, bl, br) in cols:
        for (rj0, rj1, bf, bb) in rows:
            n_x, n_y = ci1 - ci0, rj1 - rj0
            # small corners: pieces meet square at the seams and fill the drawer's corners
            p = _plate(n_x, n_y, magnets=magnets, screws=screws, border=(bl, br, bf, bb),
                       radius=1.0)
            cx = gx0 + (ci0 + n_x / 2) * PITCH
            cy = gy0 + (rj0 + n_y / 2) * PITCH
            pieces.append(Pos(cx, cy, 0) * p)
    if len(pieces) > 1:
        notes.append("pieces butt together at cell lines; the drawer holds them in place")
    if min(border) < 0.5 and max(border) > 0:
        notes.append("a border under 0.5 mm is left out")
    return Drawer(pieces=pieces, cells=(nx, ny), border=border, size=(width, depth), notes=notes)


def _chunks(n: int, lo_border: float, hi_border: float, bed: float):
    """Split n cells into as few runs as fit the bed (borders on the first and last run),
    as even as possible so there's no thin leftover strip."""
    for m in range(1, n + 1):
        sizes = [n // m + (1 if k < n % m else 0) for k in range(m)]
        lengths = [c * PITCH + (lo_border if k == 0 else 0) + (hi_border if k == m - 1 else 0)
                   for k, c in enumerate(sizes)]
        if max(lengths) <= bed:
            break
    out, i = [], 0
    for k, c in enumerate(sizes):
        lb = lo_border if k == 0 else 0.0
        hb = hi_border if k == m - 1 else 0.0
        out.append((i, i + c, lb if lb >= 0.5 else 0.0, hb if hb >= 0.5 else 0.0))
        i += c
    return out


__all__ = [
    "BASE_H", "BIN_R", "Drawer", "GAP", "HOLE_OFFSET", "LIP_H", "PITCH", "PLATE_H", "UNIT_H",
    "gridfinity_baseplate", "gridfinity_bin", "gridfinity_drawer",
]
