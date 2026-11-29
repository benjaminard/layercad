"""Custom pieces for popular open storage systems.

Gridfinity (open source, by Zack Freedman): 42 mm grid, 7 mm height units.
    gridfinity_bin(2, 1, 6)                     a 2x1 bin, 6 units (42 mm) tall
    gridfinity_bin(1, 1, 3, magnets=True, dividers=2)
    gridfinity_baseplate(4, 3)                  a 4x3 baseplate
    bin = gridfinity_bin(2, 2, 6, solid=True)   then cut your own pockets into it

IKEA SKADIS pegboard: 5 x 15 mm slots, 20 mm apart, rows 20 mm apart and staggered.
    skadis_mount(width=40, height=60)           a back plate with hooks for the board;
                                                build your accessory on its +Y face

Dimensions follow the published specs (see docs/frameworks.md). Print a test piece before
a big batch; printers differ.
"""

from __future__ import annotations

from build123d import (Align, Box, Part, Plane, Polygon, Pos, RectangleRounded, chamfer,
                       extrude)

from ..profiles import profile

GF_PITCH = 42.0
GF_UNIT_H = 7.0
GF_CLEAR = 0.25          # each side; a 1x1 bin is 41.5 mm across
GF_BASE_H = 4.75         # 0.8 at 45 deg + 1.8 vertical + 2.15 at 45 deg
GF_RADIUS = 3.75         # outer corner radius of bins (4 on the plate)
GF_LIP_H = 4.4           # stacking lip: 0.7 at 45 deg + 1.8 vertical + 1.9 at 45 deg
GF_MAGNET = (6.5, 2.4)   # hole for 6x2 magnets
GF_MAGNET_OFFSET = 13.0  # from the cell centre, in X and Y

_BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)


def _rr(w: float, h: float, r: float):
    return RectangleRounded(w, h, max(min(r, w / 2 - 0.01, h / 2 - 0.01), 0.05))


def _base_cell() -> Part:
    """One cell's foot: the 45 / vertical / 45 profile that drops into a baseplate."""
    w_top = GF_PITCH - 2 * GF_CLEAR            # 41.5
    w_bottom = w_top - 2 * (0.8 + 2.15)        # 35.6
    a = extrude(_rr(w_bottom, w_bottom, 0.8), 0.8, taper=-45, dir=(0, 0, 1))
    w_mid = w_bottom + 1.6
    b = Pos(0, 0, 0.8) * extrude(_rr(w_mid, w_mid, 1.6), 1.8, dir=(0, 0, 1))
    c = Pos(0, 0, 2.6) * extrude(_rr(w_mid, w_mid, 1.6), 2.15, taper=-45, dir=(0, 0, 1))
    return a + b + c


def gridfinity_bin(x: int = 1, y: int = 1, units: int = 3, *, wall: float = 1.2,
                   floor: float = 1.0, lip: bool = True, magnets: bool = False,
                   dividers: int = 0, solid: bool = False) -> Part:
    """A Gridfinity bin `x` by `y` cells, `units` x 7 mm tall (plus the stacking lip).

    magnets=True adds 6.5 x 2.4 mm pockets under each cell for 6x2 magnets.
    dividers splits the inside into equal compartments along X.
    solid=True leaves it unhollowed so you can cut custom pockets for tools.
    """
    if x < 1 or y < 1 or units < 2:
        raise ValueError("bins are at least 1 x 1 cells and 2 units tall")
    if wall < profile().min_wall:
        raise ValueError(f"wall {wall} mm is thinner than {profile().min_wall} mm (two lines)")
    W, D = x * GF_PITCH - 2 * GF_CLEAR, y * GF_PITCH - 2 * GF_CLEAR
    H = units * GF_UNIT_H
    feet = None
    for i in range(x):
        for j in range(y):
            cell = Pos((i - (x - 1) / 2) * GF_PITCH, (j - (y - 1) / 2) * GF_PITCH, 0) * _base_cell()
            feet = cell if feet is None else feet + cell
    body = Pos(0, 0, GF_BASE_H) * extrude(_rr(W, D, GF_RADIUS), H - GF_BASE_H, dir=(0, 0, 1))
    part = feet + body
    if lip:
        part += Pos(0, 0, H) * extrude(_rr(W, D, GF_RADIUS), GF_LIP_H, dir=(0, 0, 1))
    if not solid:
        # Inside: straight walls, then a 45 deg shelf up to the lip's narrowest opening so
        # nothing overhangs (the lip still prints without supports).
        iw, idd = W - 2 * wall, D - 2 * wall
        narrow = 2 * (0.7 + 1.9)                           # lip opening = W - 5.2 (and D)
        shelf = max((narrow - 2 * wall) / 2, 0.0) if lip else 0.0
        z0 = GF_BASE_H + floor
        top = H - shelf if lip else H + 0.01
        part -= Pos(0, 0, z0) * extrude(_rr(iw, idd, max(GF_RADIUS - wall, 0.5)), top - z0,
                                        dir=(0, 0, 1))
        if lip and shelf > 0:
            part -= Pos(0, 0, top) * extrude(_rr(iw, idd, max(GF_RADIUS - wall, 0.5)),
                                             shelf + 0.01, taper=45, dir=(0, 0, 1))
        for k in range(1, dividers + 1):
            xk = -W / 2 + wall + k * (W - 2 * wall) / (dividers + 1)
            part += Pos(xk, 0, z0 - 0.01) * Box(wall, idd + 0.02, top - z0 - 2,
                                                align=_BOTTOM)
    if lip:
        # The lip receives the foot of a bin stacked on top: the base profile, inverted.
        w0, d0 = W - 5.2, D - 5.2
        low = Pos(0, 0, H - 0.01) * extrude(_rr(w0, d0, 0.6), 0.71, taper=-45, dir=(0, 0, 1))
        mid = Pos(0, 0, H + 0.7) * extrude(_rr(w0 + 1.4, d0 + 1.4, 1.3), 1.8, dir=(0, 0, 1))
        topc = Pos(0, 0, H + 2.5) * extrude(_rr(w0 + 1.4, d0 + 1.4, 1.3), 1.91, taper=-45,
                                            dir=(0, 0, 1))
        part -= low + mid + topc
    if magnets:
        from build123d import Cylinder

        for i in range(x):
            for j in range(y):
                cx, cy = (i - (x - 1) / 2) * GF_PITCH, (j - (y - 1) / 2) * GF_PITCH
                for sx in (-1, 1):
                    for sy in (-1, 1):
                        part -= Pos(cx + sx * GF_MAGNET_OFFSET, cy + sy * GF_MAGNET_OFFSET, -0.01) * \
                            Cylinder(GF_MAGNET[0] / 2, GF_MAGNET[1] + 0.01, align=_BOTTOM)
    return part


def gridfinity_baseplate(x: int = 3, y: int = 3, *, thickness: float = 0.0) -> Part:
    """A plain Gridfinity baseplate, `x` by `y` cells (4.65 mm profile, optional solid
    `thickness` underneath)."""
    if x < 1 or y < 1:
        raise ValueError("a baseplate is at least 1 x 1")
    W, D = x * GF_PITCH, y * GF_PITCH
    h = 4.65
    plate = Pos(0, 0, -thickness) * extrude(_rr(W, D, 4.0), h + thickness, dir=(0, 0, 1))
    for i in range(x):
        for j in range(y):
            c = Pos((i - (x - 1) / 2) * GF_PITCH, (j - (y - 1) / 2) * GF_PITCH, 0)
            # pocket: 45 deg 0.7, vertical 1.8, 45 deg 2.15, opening 42 mm at the top
            w_top = GF_PITCH
            w1 = w_top - 2 * 2.15
            w0 = w1 - 2 * 0.7
            top = Pos(0, 0, 2.5) * extrude(_rr(w1, w1, 4.0 - 2.15), 2.15 + 0.01, taper=-45,
                                           dir=(0, 0, 1))
            mid = Pos(0, 0, 0.7) * extrude(_rr(w1, w1, 1.85), 1.8, dir=(0, 0, 1))
            low = Pos(0, 0, -0.01) * extrude(_rr(w0, w0, 1.15), 0.71, taper=-45, dir=(0, 0, 1))
            plate -= c * (top + mid + low)
    return plate


# --- IKEA SKADIS --------------------------------------------------------------------------

SKADIS_SLOT = (5.0, 15.0)   # width, height of a slot
SKADIS_PITCH = 20.0         # between slots in a row; rows are 20 mm apart, staggered by 20
SKADIS_ROW = 20.0
SKADIS_BOARD = 5.0          # board thickness


def skadis_mount(width: float = 40, height: float = 40, thickness: float = 4) -> Part:
    """A back plate for SKADIS with hooks that go through the board's slots.

    The plate lies in the XZ plane (its back at y=0, front face at y=+thickness) and the
    hooks stick out behind it (-Y). Build your accessory on face(mount, "+Y", "largest").
    Hooks sit 40 mm apart horizontally on one row (every other slot), so a 40 mm wide
    plate gets two. Print it on its back (print_orientation = (-90, 0, 0)).
    """
    if width < 20 or height < 25:
        raise ValueError("a SKADIS mount needs at least 20 x 25 mm")
    gap = profile().fit("sliding")
    plate = Box(width, thickness, height, align=(Align.CENTER, Align.MIN, Align.MIN))
    tab_w = SKADIS_SLOT[0] - 2 * gap - 0.2
    n = max(1, int((width - 10) // (2 * SKADIS_PITCH)) + 1)
    xs = [(k - (n - 1) / 2) * 2 * SKADIS_PITCH for k in range(n)]
    # hook profile in the YZ plane: through the board, then down behind it
    t = SKADIS_BOARD + 2 * gap
    tab_h = SKADIS_SLOT[1] - 2 * gap - 2.0
    prof = Polygon((0, 0), (0, tab_h), (-t, tab_h), (-t - 3, tab_h - 2),
                   (-t - 3, tab_h - 10), (-t, tab_h - 10), (-t, 0), align=None)
    hook = extrude(Plane.YZ * prof, tab_w / 2, both=True)
    z0 = height - tab_h - 4
    for xk in xs:
        plate += Pos(xk, 0, z0) * hook
    return plate


__all__ = ["gridfinity_bin", "gridfinity_baseplate", "skadis_mount", "GF_PITCH",
           "GF_UNIT_H", "SKADIS_PITCH", "SKADIS_ROW", "SKADIS_SLOT"]
