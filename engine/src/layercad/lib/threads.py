"""Threads that actually print, built on bd_warehouse's ISO threads.

    bolt = threaded_rod("M8", length=20)                 # external thread, z = 0..20
    nut = Box(14, 14, 8, align=...); nut = tap(nut, on(top(nut)), "M8", depth=8)
    jar = threaded_rod(d=60, pitch=4, length=10)         # big custom threads print best

Both sides get half of the active profile's "sliding" clearance, so a printed bolt
threads into a printed nut. Threads finer than ~0.7 mm pitch don't print well on a
0.4 mm nozzle; for small screws into plastic use insert_hole() or hole(fit="tap").
"""

from __future__ import annotations

from build123d import Align, Cylinder, Location, Part, Pos
from bd_warehouse.thread import IsoThread

from ..profiles import profile

# ISO 261 coarse pitches.
ISO_COARSE = {
    "M3": (3, 0.5), "M4": (4, 0.7), "M5": (5, 0.8), "M6": (6, 1.0), "M8": (8, 1.25),
    "M10": (10, 1.5), "M12": (12, 1.75), "M14": (14, 2.0), "M16": (16, 2.0),
    "M20": (20, 2.5), "M24": (24, 3.0), "M30": (30, 3.5), "M36": (36, 4.0),
}
_BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)


def _size(size: str | None, d: float | None, pitch: float | None) -> tuple[float, float]:
    if size is not None:
        if size not in ISO_COARSE:
            raise ValueError(f"unknown thread '{size}'; choose one of {list(ISO_COARSE)} "
                             "or give d= and pitch=")
        sd, sp = ISO_COARSE[size]
        return sd, pitch or sp
    if d is None or pitch is None:
        raise ValueError("give size='M8', or both d= and pitch=")
    return d, pitch


def _comp() -> float:
    return round(profile().fit("sliding") / 2, 3)


def _warn_fine(pitch: float) -> None:
    if pitch < 0.7 * profile().nozzle / 0.4:
        import warnings

        warnings.warn(f"{pitch} mm pitch is finer than a {profile().nozzle} mm nozzle prints "
                      "cleanly; consider a heat-set insert or a bigger thread", stacklevel=3)


def threaded_rod(size: str | None = None, length: float = 10, *, d: float | None = None,
                 pitch: float | None = None, chamfer: bool = True) -> Part:
    """An externally threaded rod standing on z=0, `length` tall, axis on Z."""
    dia, p = _size(size, d, pitch)
    _warn_fine(p)
    th = IsoThread(major_diameter=dia, pitch=p, length=length, external=True,
                   end_finishes=("chamfer" if chamfer else "square", "chamfer" if chamfer else "square"),
                   manufacturing_compensation=_comp())
    core = Cylinder(th.root_radius, length, align=_BOTTOM)
    return core + th


def tap(part: Part, at: Location, size: str | None = None, depth: float = 10, *,
        d: float | None = None, pitch: float | None = None) -> Part:
    """Cut an internal thread into `part` at `at` (e.g. on(top(part))), going `depth` down
    into the part. Returns the new part."""
    dia, p = _size(size, d, pitch)
    _warn_fine(p)
    th = IsoThread(major_diameter=dia, pitch=p, length=depth, external=False,
                   end_finishes=("fade", "fade"), manufacturing_compensation=_comp())
    # The bore runs a hair past both ends, so a tap as deep as the part goes cleanly
    # through instead of leaving a paper-thin skin.
    bore = Cylinder(th.root_radius, depth + 0.04, align=_BOTTOM)
    down = Pos(0, 0, -depth)  # the tool points into the face, like hole()
    out = part - at * down * Pos(0, 0, -0.02) * bore
    return out + at * down * th


__all__ = ["ISO_COARSE", "threaded_rod", "tap"]
