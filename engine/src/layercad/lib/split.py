"""Split parts that are too big for the printer, with pins that line the pieces up.

    s = split_to_fit(part)                      # cuts chosen for the active printer
    s = split(part, "X", at=[0])                # or say where: planes across X at x=0
    return Scene(*s.bodies("bracket", color="#2C6FD3"))

Vertical cuts (across X or Y) get sliding dovetails: one piece grows flared tongues, the
other gets matching slots ("snug" fit). They run straight up as printed, so nothing
overhangs; slide the pieces together from the top and they lock sideways and line up by
themselves (glue is optional). Cuts across Z, and faces too narrow for a dovetail, get
matching blind holes and separate round pins (printed lying down, so they're strong).
joint="pins" | "dovetail" | "none" chooses. Pieces keep their positions, so the app shows the part
assembled with the cuts visible; the 3MF export lays them out on the plate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from build123d import (Align, Axis, Cylinder, GeomType, Keep, Part, Plane, Pos, Rot, Vector,
                       split as _bsplit)

from ..profiles import profile

_AXES = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}


@dataclass
class Split:
    pieces: list[Part]
    pins: list[Part] = field(default_factory=list)
    cuts: list[tuple[str, float]] = field(default_factory=list)

    def bodies(self, name: str = "part", color: str | None = None, filament: int = 1):
        """Bodies for a Scene: each piece its own object (group), pins as one more."""
        from ..api import Body

        out = [Body(p, name=f"{name}_{i + 1}", color=color, filament=filament,
                    group=f"{name}_{i + 1}") for i, p in enumerate(self.pieces)]
        if self.pins:
            pins = self.pins[0]
            for p in self.pins[1:]:
                pins = pins + p
            out.append(Body(pins, name=f"{name}_pins", color=color, filament=filament,
                            group=f"{name}_pins"))
        return out


def _cut_face(piece: Part, axis: str, at: float):
    """The face of a piece lying on the cut plane."""
    k = "XYZ".index(axis)
    for f in piece.faces():
        if f.geom_type == GeomType.PLANE:
            n = Plane(f).z_dir
            c = f.center()
            if abs(abs((n.X, n.Y, n.Z)[k]) - 1) < 1e-6 and abs((c.X, c.Y, c.Z)[k] - at) < 1e-4:
                return f
    return None


def _pin_spots(face, d: float, margin: float, max_pins: int) -> list[Vector]:
    """Points on a cut face, well inside its outline, spread far apart."""
    bb = face.bounding_box()
    step = max(d, min(bb.size.X if bb.size.X > 1e-6 else bb.size.Z,
                      bb.size.Y if bb.size.Y > 1e-6 else bb.size.Z) / 8)
    lo, hi = bb.min, bb.max
    grid = []
    rng = [np.arange(lo.X, hi.X + 1e-9, step) if hi.X - lo.X > 1e-6 else np.array([lo.X]),
           np.arange(lo.Y, hi.Y + 1e-9, step) if hi.Y - lo.Y > 1e-6 else np.array([lo.Y]),
           np.arange(lo.Z, hi.Z + 1e-9, step) if hi.Z - lo.Z > 1e-6 else np.array([lo.Z])]
    need = d / 2 + margin
    for x in rng[0]:
        for y in rng[1]:
            for z in rng[2]:
                p = Vector(x, y, z)
                if face.distance_to(p) > 1e-4:  # outside the face (in a hole or beyond)
                    continue
                if min(e.distance_to(p) for e in face.edges()) < need:
                    continue
                grid.append(p)
    if not grid:
        return []
    # farthest-point sampling: first the point farthest from the centre, then spread out
    pts = np.array([[p.X, p.Y, p.Z] for p in grid])
    c = pts.mean(0)
    chosen = [int(np.argmax(np.linalg.norm(pts - c, axis=1)))]
    while len(chosen) < max_pins:
        dist = np.min(np.linalg.norm(pts[:, None] - pts[chosen][None], axis=2), axis=1)
        nxt = int(np.argmax(dist))
        if dist[nxt] < 3 * d:
            break
        chosen.append(nxt)
    return [Vector(*pts[i]) for i in chosen]


def _dovetails(below: Part, above: Part, axis: str, c: float, face, gap: float,
               zr: tuple[float, float]) -> tuple[Part, Part, int]:
    """Sliding dovetails across a vertical cut: `above` grows flared tongues that reach
    into `below`, which gets matching slots `gap` wider all round. Tongues run straight
    up (the print direction), so neither side overhangs; they slide together from the
    top and can't pull apart sideways. Tongues are carved from `below`'s own material,
    so they never stick out past the part. Returns (below, above, how many)."""
    from build123d import Polygon, extrude

    bb = face.bounding_box()
    lo, hi = (bb.min.Y, bb.max.Y) if axis == "X" else (bb.min.X, bb.max.X)
    width = hi - lo
    count = max(1, int(width // 45))
    neck = max(6.0, min(16.0, width / count * 0.3))
    wide, depth = neck * 1.45, neck * 0.9
    z0, z1 = zr[0] - 1, zr[1] + 1
    made = 0
    for i in range(count):
        v = lo + width * (i + 0.5) / count
        if v - wide / 2 - 2 < lo or v + wide / 2 + 2 > hi:
            continue

        def prism(extra: float) -> Part:
            # in (u, v): u = distance past the cut into `below` (negative), v across the face
            uv = [(extra, -neck / 2 - extra), (extra, neck / 2 + extra),
                  (-depth - extra, wide / 2 + extra), (-depth - extra, -wide / 2 - extra)]
            pts = [(c + u, v + w) if axis == "X" else (v + w, c + u) for u, w in uv]
            return Pos(0, 0, z0) * extrude(Polygon(*pts, align=None), z1 - z0, dir=(0, 0, 1))

        tongue = prism(0.0) & below
        if not tongue.solids():
            continue
        below = below - (prism(gap) & below)
        above = above + tongue
        made += 1
    return below, above, made


def split(part: Part, axis: str = "X", at: list[float] | float = 0.0, *, pins: int = 2,
          pin_d: float | None = None, pin_depth: float = 6.0, joint: str = "auto") -> Split:
    """Cut `part` with planes across `axis` ("X", "Y" or "Z") at the given positions.

    joint: "auto" (dovetails across X or Y cuts, pins across Z), "dovetail", "pins" or
    "none". Dovetails slide together from the top and lock sideways, with nothing extra
    to print; pins are separate pegs to glue in."""
    if axis not in _AXES:
        raise ValueError('axis must be "X", "Y" or "Z"')
    cuts = sorted([at] if isinstance(at, (int, float)) else at)
    prof = profile()
    gap = prof.fit("snug")
    n = Vector(*_AXES[axis])
    pieces: list[Part] = []
    rest = part
    pin_parts: list[Part] = []
    for c in cuts:
        plane = Plane(origin=n * c, z_dir=n)
        below = _bsplit(rest, bisect_by=plane, keep=Keep.BOTTOM)
        above = _bsplit(rest, bisect_by=plane, keep=Keep.TOP)
        if not below.solids() or not above.solids():
            raise ValueError(f"a cut at {axis}={c} doesn't go through the part")
        use = joint
        if joint == "auto":
            use = "dovetail" if axis in ("X", "Y") else "pins"
        if pins == 0 and joint == "auto":
            use = "none"
        if use == "dovetail":
            if axis == "Z":
                raise ValueError("dovetails need a vertical cut (across X or Y); across Z "
                                 'use joint="pins"')
            face = _cut_face(below, axis, c)
            made = 0
            if face is not None:
                bb = part.bounding_box()
                below, above, made = _dovetails(below, above, axis, c, face, gap,
                                                (bb.min.Z, bb.max.Z))
            if made == 0:
                use = "pins"      # the face is too narrow for a dovetail: pins instead
        if use == "pins" and pins:
            face = _cut_face(below, axis, c)
            if face is not None:
                bb = face.bounding_box()
                span = sorted(s for s in (bb.size.X, bb.size.Y, bb.size.Z) if s > 1e-6)
                d = pin_d or max(3.0, min(8.0, span[0] * 0.25))
                margin = max(prof.min_wall * 1.5, 1.5)
                for p in _pin_spots(face, d + 2 * gap, margin, pins):
                    hole = Cylinder(d / 2 + gap, 2 * pin_depth + 1.0)
                    tool = Pos(p) * (_align_to(n) * hole)
                    below = below - tool
                    above = above - tool
                    pin_parts.append(_pin(d, 2 * pin_depth - 0.6))
        pieces.append(below)
        rest = above
    pieces.append(rest)
    laid = []
    for i, pin in enumerate(pin_parts):  # lay pins out in a row beside the part
        bb = part.bounding_box()
        laid.append(Pos(bb.min.X + i * (pin.bounding_box().size.X + 4), bb.min.Y - 12, 0) * pin)
    return Split(pieces=pieces, pins=laid, cuts=[(axis, c) for c in cuts])


def _align_to(n: Vector):
    """Rotation taking +Z to direction n (a principal axis)."""
    if abs(n.Z) > 0.5:
        return Rot(0, 0, 0)
    if abs(n.X) > 0.5:
        return Rot(0, 90, 0)
    return Rot(90, 0, 0)


def _pin(d: float, length: float) -> Part:
    """A round pin printed lying down (strong), with a flat so it doesn't roll and
    chamfered ends that find the holes."""
    from build123d import Box, chamfer

    pin = Cylinder(d / 2, length, align=(Align.CENTER, Align.CENTER, Align.MIN))
    pin = chamfer(pin.edges().filter_by(GeomType.CIRCLE), min(0.5, d * 0.1))
    pin = Rot(0, 90, 0) * pin
    flat = d * 0.1
    pin -= Pos(0, 0, -d / 2 + flat / 2) * Box(length * 3, d * 2, flat, align=(
        Align.CENTER, Align.CENTER, Align.CENTER))
    bb = pin.bounding_box()
    return Pos(-bb.min.X, 0, -bb.min.Z) * pin


def split_to_fit(part: Part, *, margin: float = 10.0, pins: int = 2,
                 axis: str | None = None, joint: str = "auto") -> Split:
    """Cut `part` into as few pieces as fit the active printer's bed and height
    (leaving `margin` mm), along the axis that needs the fewest cuts."""
    vol = np.array(profile().printer.build_volume, float) - margin
    bb = part.bounding_box()
    size = np.array([bb.size.X, bb.size.Y, bb.size.Z])
    mins = np.array([bb.min.X, bb.min.Y, bb.min.Z])
    if (size <= vol).all():
        return Split(pieces=[part])
    candidates = [axis] if axis else ["X", "Y", "Z"]
    best = None
    for ax in candidates:
        k = "XYZ".index(ax)
        others = [i for i in range(3) if i != k]
        if (size[others] > vol[others]).any() and ax == candidates[-1] and best is None \
                and len(candidates) == 1:
            raise ValueError(f"cutting across {ax} alone can't make it fit; try split_to_fit "
                             "without axis=, or cut it yourself with split()")
        if (size[others] > vol[others]).any():
            continue
        # a dovetail's tongue reaches up to ~15 mm past the cut into the next piece
        reach = 16.0 if ax in ("X", "Y") and joint in ("auto", "dovetail") and pins else 0.0
        n = math.ceil(size[k] / (vol[k] - reach))
        if best is None or n < best[1]:
            best = (ax, n)
    if best is None:
        if axis or size[2] > vol[2]:
            raise ValueError("too big to fit by cutting along one axis; cut it in two steps "
                             "with split()")
        return _split_twice(part, size, mins, vol, margin, pins, joint)
    ax, n = best
    k = "XYZ".index(ax)
    at = [mins[k] + size[k] * i / n for i in range(1, n)]
    return split(part, ax, at, pins=pins, joint=joint)


def _split_twice(part: Part, size, mins, vol, margin: float, pins: int,
                 joint: str) -> Split:
    """Too long AND too wide (a big round tray, a sign): cut across one axis, then cut every
    piece across the other. Starts with whichever order gives fewer pieces."""
    reach = 16.0 if joint in ("auto", "dovetail") and pins else 0.0
    n = [math.ceil(size[k] / (vol[k] - reach)) for k in (0, 1)]
    first = "X" if n[0] <= n[1] else "Y"
    k = "XYZ".index(first)
    at = [mins[k] + size[k] * i / n[k] for i in range(1, n[k])]
    one = split(part, first, at, pins=pins, joint=joint)
    pieces, loose = [], list(one.pins)
    cuts = list(one.cuts)
    for p in one.pieces:
        two = split_to_fit(p, margin=margin, pins=pins, axis="Y" if first == "X" else "X",
                           joint=joint)
        pieces += two.pieces
        loose += two.pins
        cuts += [c for c in two.cuts if c not in cuts]
    laid, bb = [], part.bounding_box()   # all the pins in one row beside the part
    x = bb.min.X
    for pin in loose:
        pb = pin.bounding_box()
        laid.append(Pos(x - pb.min.X, bb.min.Y - 12 - pb.min.Y, -pb.min.Z) * pin)
        x += pb.size.X + 4
    return Split(pieces=pieces, pins=laid, cuts=cuts)


__all__ = ["Split", "split", "split_to_fit"]
