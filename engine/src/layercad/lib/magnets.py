"""Magnets and other inserts, including ones sealed inside the print.

    part -= on(bottom(part)) * magnet_pocket("6x3")                 open pocket, press fit
    part -= on(bottom(part)) * magnet_pocket("6x3", fit="glue")     looser, for glue
    part -= Pos(x, y, 2) * magnet_pocket("6x3", captive=True)       sealed inside the part

A *captive* pocket is a sealed cavity. LayerCAD recognises it by its exact size (so it
isn't flagged as a modelling mistake), tells you at which height to drop the magnet in,
and writes a pause at that layer into the 3MF so the printer stops for you.
Captive pockets must open upward as printed (their axis along the print's Z).
"""

from __future__ import annotations

import math

from build123d import Align, Cylinder, Part, Pos, RegularPolygon, extrude

from ..profiles import Profile, profile

# Common neodymium disc magnets: "diameter x thickness" in mm.
MAGNETS = {f"{d}x{h}": (float(d), float(h)) for d, h in [
    (3, 2), (4, 2), (5, 2), (5, 3), (6, 2), (6, 3), (8, 2), (8, 3), (10, 2), (10, 3),
    (10, 5), (12, 3), (12, 5), (15, 3), (20, 3), (20, 5)]}
_EPS = 0.01


def _magnet(size: str) -> tuple[float, float]:
    if size not in MAGNETS:
        raise ValueError(f"unknown magnet '{size}'; common sizes: {list(MAGNETS)}")
    return MAGNETS[size]


def _captive_dims(d: float, h: float, prof: Profile) -> tuple[float, float]:
    """Pocket diameter and height for a sealed insert: snug sideways, a little headroom,
    height rounded up to whole layers so the pause lands exactly on top of the pocket."""
    dia = d + 2 * prof.fit("snug")
    lh = prof.layer_height
    height = math.ceil((h + 0.2) / lh - 1e-9) * lh
    return dia, round(height, 4)


def magnet_pocket(size: str = "6x3", *, fit: str = "press", captive: bool = False,
                  extra_depth: float = 0.0) -> Part:
    """A round pocket for a disc magnet ("6x3" = 6 mm across, 3 mm thick).

    Open pocket (default): a cut tool with its top at z=0 going down into the part
    (use with on(face)); fit="press" holds it by friction, fit="glue" leaves room for glue.
    captive=True: a closed cylinder standing on z=0 to place *inside* the part with Pos();
    the print pauses when the pocket is complete so you can drop the magnet in.
    """
    d, h = _magnet(size)
    prof = profile()
    if captive:
        dia, height = _captive_dims(d, h, prof)
        return Cylinder(dia / 2, height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    gap = {"press": prof.fit("press"), "glue": prof.fit("loose")}.get(fit)
    if gap is None:
        raise ValueError("fit must be 'press' or 'glue'")
    dia = d + 2 * gap + prof.material.hole_shrink_mm
    depth = h + 0.1 + extra_depth
    return Pos(0, 0, _EPS) * Cylinder(dia / 2, depth + _EPS,
                                      align=(Align.CENTER, Align.CENTER, Align.MAX))


def captive_nut(screw: str = "M3") -> Part:
    """A sealed hex pocket for a nut, standing on z=0 (place inside the part with Pos()).
    Like captive magnets, the print pauses so you can drop the nut in."""
    from .holes import _screw

    s = _screw(screw)
    prof = profile()
    af = s["nut_af"] + 2 * prof.fit("snug")
    lh = prof.layer_height
    height = math.ceil((s["nut_h"] + 0.2) / lh - 1e-9) * lh
    return extrude(RegularPolygon(af / 2 / math.cos(math.pi / 6), 6), height, dir=(0, 0, 1))


def captive_specs(prof: Profile) -> list[tuple[str, float, float, float]]:
    """(label, size_x, size_y, height) of every captive pocket we know, for recognising
    them in a printed part. Sizes are XY extents (sorted) as the pocket appears."""
    out = []
    for name, (d, h) in MAGNETS.items():
        dia, height = _captive_dims(d, h, prof)
        out.append((f"magnet {name}", dia, dia, height))
    from .holes import SCREWS

    lh = prof.layer_height
    for screw, s in SCREWS.items():
        af = s["nut_af"] + 2 * prof.fit("snug")
        corners = af / math.cos(math.pi / 6)
        height = math.ceil((s["nut_h"] + 0.2) / lh - 1e-9) * lh
        out.append((f"{screw} nut", af, corners, height))
    return out


def match_captive(extents, prof: Profile, tol: float = 0.06) -> str | None:
    """Name of the insert whose sealed pocket has these extents (x, y, z), or None."""
    xy = sorted(extents[:2])
    z = extents[2]
    for label, a, b, h in captive_specs(prof):
        lo, hi = sorted((a, b))
        # hex pockets read anywhere between across-flats and across-corners in XY
        if abs(z - h) <= tol and lo - tol <= xy[0] <= hi + tol and lo - tol <= xy[1] <= hi + tol:
            return label
    return None


__all__ = ["MAGNETS", "magnet_pocket", "captive_nut"]
