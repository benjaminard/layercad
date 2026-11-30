"""Threads that actually print, built on bd_warehouse's ISO threads.

    bolt = threaded_rod("M8", length=20)                 # external thread, z = 0..20
    nut = Box(14, 14, 8, align=...); nut = tap(nut, on(top(nut)), "M8", depth=8)
    jar = threaded_rod(d=60, pitch=4, length=10)         # big custom threads print best

Both sides get half of the active profile's "sliding" clearance, so a printed bolt
threads into a printed nut.

Stacked parts whose outsides must line up when screwed tight (twisted columns, faceted
extensions) use a phase-matched pair at the same joint height z:

    lower = column + thread_stud(45, d=16, pitch=3, length=10)        # stud up from z=45
    upper = thread_socket(segment, 45, d=16, pitch=3, depth=11)      # socket up from z=45

Modelled where they sit screwed home, the two threads mesh exactly, so the facets meet
at the angle you drew them. Threads finer than ~0.7 mm pitch don't print well on a
0.4 mm nozzle; for small screws into plastic use insert_hole() or hole(fit="tap").
"""

from __future__ import annotations

from build123d import Align, Cone, Cylinder, Location, Part, Pos, Rot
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


# An external and an internal IsoThread of the same size built at the same z don't mesh:
# the internal one's helix is half a turn out. Turned 180 deg about the axis they mesh with
# the gap even on both flanks (measured clear for about +-14 deg at 0.1 mm per side).
_MESH_TURN = 180.0
_TAN30 = 0.57735


def _joint_clearance(clearance: float | None) -> float:
    """Gap per side for a stacking joint: a bit over half the sliding fit (0.125 mm in
    PLA); IsoThread's compensation moves each flank's crest, so this is the real gap."""
    if clearance is None:
        return round(profile().fit("sliding") / 2 * 1.25, 3)
    if clearance < 0:
        raise ValueError(f"clearance={clearance} is negative; give a gap per side in mm")
    return clearance


def thread_stud(z: float, size: str | None = None, length: float = 10, *,
                d: float | None = None, pitch: float | None = None,
                clearance: float | None = None) -> Part:
    """An externally threaded stud standing up from the joint plane z (axis on Z),
    phase-matched with thread_socket() at the same z: add it to the lower part.

        base = column + thread_stud(45, d=16, pitch=3, length=10)
    """
    dia, p = _size(size, d, pitch)
    _warn_fine(p)
    if length <= 0:
        raise ValueError(f"length={length}: give the stud's length in mm (> 0)")
    th = IsoThread(major_diameter=dia, pitch=p, length=length, external=True,
                   end_finishes=("chamfer", "chamfer"),
                   manufacturing_compensation=_joint_clearance(clearance))
    return Pos(0, 0, z) * (Cylinder(th.root_radius, length, align=_BOTTOM) + th)


def thread_socket(part: Part, z: float, size: str | None = None, depth: float = 11, *,
                  d: float | None = None, pitch: float | None = None,
                  clearance: float | None = None, seat: float = 0.8) -> Part:
    """Cut a threaded socket into the bottom of `part`, from the joint plane z up `depth`
    mm, that takes thread_stud(z, ...) of the same size. Returns the new part.

        upper = thread_socket(segment, 45, d=16, pitch=3, depth=11)

    Make depth about 1 mm more than the stud so the joint closes on its shoulder. The
    thread is turned to mesh with the stud and raised by `seat` (fraction, 0..1) of its
    axial play, so it bears on the stud when tightened against the shoulder: the parts
    then line up at the angle they're modelled at. seat=0 centres it (unloaded joints).
    The top is a 45 degree cone (no bridge) and the mouth has a lead-in chamfer."""
    dia, p = _size(size, d, pitch)
    _warn_fine(p)
    if depth <= 0:
        raise ValueError(f"depth={depth}: give the socket's depth in mm (> 0)")
    if not 0 <= seat <= 1:
        raise ValueError(f"seat={seat}: give a fraction of the axial play from 0 to 1")
    c = _joint_clearance(clearance)
    th = IsoThread(major_diameter=dia, pitch=p, length=depth, external=False,
                   end_finishes=("fade", "fade"), manufacturing_compensation=c)
    rr = th.root_radius
    lift = round(seat * 2 * c * _TAN30, 4)
    bore = Pos(0, 0, z - 0.02) * Cylinder(rr, depth + 0.04, align=_BOTTOM)
    roof = Pos(0, 0, z + depth) * Cone(rr, 0.01, rr, align=_BOTTOM)
    mouth = Pos(0, 0, z - 0.01) * Cone(rr + 0.8, rr, 0.8, align=_BOTTOM)
    # The chamfer is cut after the teeth go in, so it trims the first tooth instead of
    # leaving a sliver of it floating.
    return part - bore - roof + Pos(0, 0, z + lift) * Rot(0, 0, _MESH_TURN) * th - mouth


__all__ = ["ISO_COARSE", "threaded_rod", "tap", "thread_stud", "thread_socket"]
