"""Moving mechanisms that print in one go and are easy to get wrong by hand.

Roll-up door (a tambour, like a roll-top desk): slats on a thin flexible strip whose
edges ride in grooves. The grooves go up, curve back with a gentle radius and run
along under the ceiling, so pulling the handle up rolls the door away.

    door = rollup_door(width=58, length=43)            # print it flat, strip on the bed
    walls -= rollup_track(door_y=8.5, floor_z=2, bend_z=42, run_end_y=96, inner_half=25)

The door's edges stick 1.4 mm into each groove (`inner_half` is half the inside width
between the walls; the door is inner_half*2 + 2.8 wide). rollup_door warns when the
strip would bend more than the material survives repeatedly (`max_flex_strain` in the
material profile): thinner web, wider gaps or a bigger radius fix it.

Learned on the Hot Wheels garage (2026-11-29): a 0.5 mm strip, 3 mm slat pitch and a
20 mm bend keep PLA at ~2% strain; the door plane needs ~4.5 mm behind the wall for the
handle; feed the door in from an open-topped run (the next piece closes it).
"""

from __future__ import annotations

import warnings

from build123d import Align, Box, Circle, Part, Plane, Pos, Rectangle, extrude

from ..profiles import profile

GROOVE_W = 2.4      # groove width for a door about 1.3 mm thick
GROOVE_D = 1.8      # groove depth into each wall
EDGE_IN = 1.4       # how far the door's edges reach into each groove
_BOTTOM = (Align.CENTER, Align.MIN, Align.MIN)


def rollup_strain(web: float, pitch: float, slat_len: float, radius: float) -> float:
    """Bending strain of the strip where it hinges between slats around `radius`."""
    gap = max(pitch - slat_len, 1e-6)
    return web * pitch / (2 * radius * gap)


def rollup_door(width: float, length: float, *, web: float = 0.5, slat: float = 0.8,
                slat_len: float = 1.2, pitch: float = 3.0, handle: bool = True,
                radius: float = 20.0) -> Part:
    """A roll-up door built flat: the strip on z=0, slats on top running across X, the
    handle at the y=0 end (the bottom edge when installed, slats facing out)."""
    strain = rollup_strain(web, pitch, slat_len, radius)
    mat = profile().material
    if strain > mat.max_flex_strain:
        warnings.warn(
            f"the door strip bends {strain * 100:.1f}% around a {radius:g} mm track; "
            f"{mat.name} survives about {mat.max_flex_strain * 100:.1f}% repeatedly. Use a "
            "thinner web, a bigger radius, wider gaps between slats, or a tougher material",
            stacklevel=2)
    door = Box(width, length, web, align=_BOTTOM)
    k = 0
    while k * pitch + slat_len <= length - 1:
        door += Pos(0, k * pitch, web) * Box(width, slat_len, slat, align=_BOTTOM)
        k += 1
    if handle:
        door += Pos(0, 0, web) * Box(14, slat_len + 1.8, 3.0, align=_BOTTOM)
    return door


def rollup_track(door_y: float, floor_z: float, bend_z: float, run_end_y: float,
                 inner_half: float, *, radius: float = 20.0, open_top: float | None = None,
                 groove_w: float = GROOVE_W, groove_d: float = GROOVE_D) -> Part:
    """The groove pair to cut from the side walls (at x = +-inner_half). Vertical at
    y=door_y from floor_z to bend_z, a quarter circle back (toward +Y), then level at
    bend_z + radius until run_end_y. With open_top, the level run is open upward to
    that height: a ledge to lay the door on, closed by whatever sits on top."""
    g = groove_w / 2
    top = bend_z + radius
    vertical = Plane.YZ * Pos(door_y, (floor_z + bend_z) / 2) * Rectangle(groove_w, bend_z - floor_z + 0.02)
    ring = Plane.YZ * Pos(door_y + radius, bend_z) * (Circle(radius + g) - Circle(radius - g))
    quarter = Plane.YZ * Pos(door_y + radius / 2 - 1, bend_z + radius / 2 + 1) * Rectangle(radius + 2, radius + 2)
    run_len = run_end_y - (door_y + radius)
    hi = open_top + 1 if open_top is not None else top + g
    run = Plane.YZ * Pos(door_y + radius + run_len / 2, (top - g + hi) / 2) * Rectangle(run_len, hi - (top - g))
    x = inner_half + groove_d
    return Pos(-x, 0, 0) * extrude(vertical + (ring & quarter) + run, 2 * x, dir=(1, 0, 0))


def rollup_width(inner_half: float) -> float:
    """Door width that fits a track cut with rollup_track(inner_half=...)."""
    return 2 * (inner_half + EDGE_IN)


__all__ = ["rollup_door", "rollup_strain", "rollup_track", "rollup_width"]
