"""Geometry questions the eval scorer asks: does this object fit in there, are the screw
holes the right distance apart, does it lean at the angle that was asked for?

They work on any model, whoever wrote it: nothing depends on names, positions or which way
up the part was modelled.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations

import numpy as np


@dataclass
class Hole:
    d: float
    origin: np.ndarray   # a point on the axis
    axis: np.ndarray     # unit direction
    sweep: float = 360.0                      # how much of the circle is there (degrees)
    span: tuple[float, float] = (0.0, 0.0)    # its ends, measured along axis from origin

    def distance(self, other: "Hole") -> float | None:
        """Between two parallel holes' axes; None if they aren't parallel."""
        if abs(float(np.dot(self.axis, other.axis))) < 0.999:
            return None
        v = other.origin - self.origin
        return float(np.linalg.norm(v - self.axis * np.dot(v, self.axis)))


def _inside(p, ring) -> bool:
    """Point in polygon (even-odd ray cast)."""
    x, y = ring[:, 0], ring[:, 1]
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    cross = (y > p[1]) != (y2 > p[1])
    with np.errstate(divide="ignore", invalid="ignore"):
        xs = x + (p[1] - y) * (x2 - x) / (y2 - y)
    return bool(np.count_nonzero(cross & (p[0] < xs)) % 2)


def mesh_holes(mesh) -> list[Hole]:
    """Round holes in a triangle mesh (imported STLs, remixes), along X, Y or Z: slices
    across each axis, closed round gaps in the slices. One per hole and diameter."""
    out: list[Hole] = []
    lo, hi = mesh.bounds
    for k in range(3):
        n = np.zeros(3)
        n[k] = 1.0
        for f in np.linspace(0.08, 0.92, 9):
            at = lo + (hi - lo) * f
            sec = mesh.section(plane_origin=at, plane_normal=n)
            if sec is None:
                continue
            try:
                flat, to_3d = sec.to_2D(normal=n)
            except Exception:
                continue
            loops = [np.asarray(l)[:, :2] for l in flat.discrete if len(l) >= 8]
            for i, ring in enumerate(loops):
                x, y = ring[:, 0], ring[:, 1]
                area = abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2
                per = float(np.linalg.norm(np.diff(ring, axis=0), axis=1).sum())
                if per == 0 or 4 * np.pi * area / per ** 2 < 0.95:
                    continue                           # not round
                c2 = ring.mean(axis=0)
                inside = sum(_inside(c2, o) for j, o in enumerate(loops) if j != i)
                if inside % 2 == 0:
                    continue                           # an outline, not a hole in material
                d = 2 * float(np.sqrt(area / np.pi))
                o = (to_3d @ np.array([c2[0], c2[1], 0.0, 1.0]))[:3]
                twin = next((h for h in out if abs(h.d - d) < 0.15 and abs(h.axis[k]) > 0.999
                             and np.linalg.norm((h.origin - o) - n * np.dot(h.origin - o, n)) < 0.5),
                            None)
                if twin is None:
                    out.append(Hole(d, o, n.copy()))
    return out


def holes(shape) -> list[Hole]:
    """Round holes (concave cylindrical faces), one per hole and diameter. Slot ends and
    rounded inside corners (half a circle or less) aren't holes; teardrops and D holes are."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    from .support.fixes import _is_hole

    out: list[Hole] = []
    for f in shape.faces():
        if f.geom_type.name != "CYLINDER":
            continue
        try:
            if not _is_hole(f):
                continue
        except Exception:
            continue
        surf = BRepAdaptor_Surface(f.wrapped)
        cyl = surf.Cylinder()
        p, a = cyl.Axis().Location(), cyl.Axis().Direction()
        h = Hole(2 * cyl.Radius(), np.array([p.X(), p.Y(), p.Z()]),
                 np.array([a.X(), a.Y(), a.Z()]),
                 float(np.degrees(surf.LastUParameter() - surf.FirstUParameter())),
                 (surf.FirstVParameter(), surf.LastVParameter()))
        # a hole split into several faces (e.g. two half-cylinders) counts once
        twin = next((o for o in out if abs(o.d - h.d) < 0.02
                     and abs(float(np.dot(o.axis, h.axis))) > 0.999
                     and np.linalg.norm(o.origin - h.origin) < 0.5), None)
        if twin:
            twin.sweep += h.sweep
        else:
            out.append(h)
    return [h for h in out if h.sweep > 185]


def spacings(hs: list[Hole]) -> list[float]:
    """Every distance between two parallel holes."""
    ds = [a.distance(b) for i, a in enumerate(hs) for b in hs[i + 1:]]
    return sorted(d for d in ds if d is not None and d > 0.05)


def face_angles(shape, area_min: float) -> list[float]:
    """Angles (0-90 deg) between every pair of flat faces of at least `area_min` mm^2."""
    ns = [np.array([*f.normal_at(f.center())]) for f in shape.faces()
          if f.geom_type.name == "PLANE" and f.area >= area_min]
    return sorted({round(float(np.degrees(np.arccos(min(1.0, abs(np.dot(a, b)))))), 1)
                   for i, a in enumerate(ns) for b in ns[i + 1:]})


def solid_grid(meshes, pitch: float) -> np.ndarray:
    """True where there's material, sampled every `pitch` mm over the bounding box.

    Exact at the sample points: each mesh triangle toggles the column of samples above it.
    """
    lo = np.min([m.bounds[0] for m in meshes], axis=0)
    hi = np.max([m.bounds[1] for m in meshes], axis=0)
    n = np.maximum(1, np.floor((hi - lo) / pitch).astype(int))
    # centre the samples; the odd offsets keep them off mesh edges and vertices
    start = lo + ((hi - lo) - (n - 1) * pitch) / 2 + np.array([1.37e-4, 2.71e-4, 0.0])
    solid = np.zeros(n, bool)
    for m in meshes:
        flips = np.zeros((n[0], n[1], n[2] + 1), np.int32)
        for a, b, c in m.triangles:
            det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if abs(det) < 1e-12:
                continue
            t = np.stack([a, b, c])
            i0, j0 = np.maximum(0, np.ceil((t.min(0) - start)[:2] / pitch)).astype(int)
            i1, j1 = np.minimum(n[:2] - 1, np.floor((t.max(0) - start)[:2] / pitch)).astype(int)
            if i1 < i0 or j1 < j0:
                continue
            x = start[0] + np.arange(i0, i1 + 1)[:, None] * pitch
            y = start[1] + np.arange(j0, j1 + 1)[None, :] * pitch
            u = ((x - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (y - a[1])) / det
            v = ((b[0] - a[0]) * (y - a[1]) - (x - a[0]) * (b[1] - a[1])) / det
            ii, jj = np.nonzero((u >= 0) & (v >= 0) & (u + v <= 1))
            if not len(ii):
                continue
            z = a[2] + u[ii, jj] * (b[2] - a[2]) + v[ii, jj] * (c[2] - a[2])
            k = np.clip(np.ceil((z - start[2]) / pitch), 0, n[2]).astype(int)
            np.add.at(flips, (ii + i0, jj + j0, k), 1)
        solid |= (np.cumsum(flips, axis=2)[:, :, :-1] % 2).astype(bool)
    return solid


def _window(a: np.ndarray, size: tuple[int, ...]) -> np.ndarray:
    """Sum of `a` over every box of `size` samples (by its lowest corner)."""
    s = a.astype(np.int64)
    for ax, w in enumerate(size):
        s = np.cumsum(s, axis=ax)
        s = np.concatenate([np.zeros_like(np.take(s, [0], ax)), s], axis=ax)
        s = np.take(s, range(w, s.shape[ax]), ax) - np.take(s, range(s.shape[ax] - w), ax)
    return s


def best_hold(meshes, size, *, round_: bool = False) -> int:
    """How well an object of `size` sits inside: the number of sides (0-6) that have
    material beyond them, at its best position and orientation along the axes. -1 if it
    doesn't fit anywhere inside the bounding box.

    size = [x, y, z] for a block; [d, length] with round_=True for a round object.
    An open-topped box holds its contents on 5 sides, a slot open at one end on 4 or 5.
    """
    extent = np.max([m.bounds[1] for m in meshes], axis=0) - \
        np.min([m.bounds[0] for m in meshes], axis=0)
    # A pocket can measure up to one sample (round: 1.5) smaller than the object and pass.
    pitch = float(np.clip(min(size) / (40 if round_ else 12), 0.25, 0.5 if round_ else 1.0))
    pitch = max(pitch, float(np.prod(extent) / 3e7) ** (1 / 3))     # at most ~30M samples
    solid = solid_grid(meshes, pitch)
    dims = [(size[0], size[0], size[1])] if round_ else [tuple(size)]
    best = -1
    for want in sorted({p for d in dims for p in permutations(d)}):
        # floor: a pocket of exactly this size always contains this many samples
        w = tuple(max(1, int(x / pitch + 1e-6)) for x in want)
        if any(a > b for a, b in zip(w, solid.shape)):
            continue
        if round_:
            ax = next(i for i in range(3) if want[i] == size[1] and
                      want[(i + 1) % 3] == want[(i + 2) % 3] == size[0])
            hit = _round_hits(solid, ax, w, size[0] / 2 / pitch)
        else:
            ax, hit = -1, _window(solid, w)
        round_ax = ax
        free = hit == 0
        if not free.any():
            continue
        sides = np.zeros(free.shape, int)
        for ax in range(3):
            cross = tuple(1 if i == ax else w[i] for i in range(3))
            layers = _disc(solid, ax, w, size[0] / 2 / pitch) if ax == round_ax \
                else _window(solid, cross)
            count = np.cumsum(layers, axis=ax)
            m = free.shape[ax]
            zero = np.zeros_like(np.take(count, [0], ax))
            below = np.concatenate([zero, count], axis=ax)
            total = np.take(count, [-1], ax)
            sides += (np.take(below, range(m), ax) > 0).astype(int)
            sides += (total - np.take(below, range(w[ax], w[ax] + m), ax) > 0).astype(int)
        best = max(best, int(sides[free].max()))
    return best


def _round_hits(solid: np.ndarray, ax: int, w: tuple[int, ...], r: float) -> np.ndarray:
    """Solid samples' columns hit by a cylinder along `ax`, by its lowest corner."""
    return _disc(_window(solid, tuple(w[ax] if k == ax else 1 for k in range(3))) > 0, ax, w, r)


def _disc(a: np.ndarray, ax: int, w: tuple[int, ...], r: float) -> np.ndarray:
    """Sum of `a` over a disc across `ax`, layer by layer."""
    from scipy.signal import fftconvolve

    n = w[(ax + 1) % 3]
    c = (n - 1) / 2     # the samples can sit up to 0.71 off the pocket's axis
    i, j = np.mgrid[:n, :n]
    kernel = np.expand_dims(((i - c) ** 2 + (j - c) ** 2 <= (r - 0.75) ** 2).astype(float), ax)
    axes = tuple(k for k in range(3) if k != ax)
    return np.rint(fftconvolve(a.astype(float), kernel, mode="valid", axes=axes)).astype(int)
