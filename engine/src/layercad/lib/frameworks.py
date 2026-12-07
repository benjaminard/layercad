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

# Gridfinity lives in gridfinity.py (spec-exact bins, baseplates, drawer layouts); these
# names stay for models written against the first version.
from .gridfinity import (PITCH as GF_PITCH, UNIT_H as GF_UNIT_H, gridfinity_baseplate,
                         gridfinity_bin, gridfinity_drawer)

_BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)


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
           "GF_UNIT_H", "SKADIS_BOARD", "SKADIS_PITCH", "SKADIS_ROW", "SKADIS_SLOT"]
