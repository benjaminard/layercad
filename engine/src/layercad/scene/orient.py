"""Print orientation: how each object lies on the bed.

Models are designed in whatever orientation is natural; `print_orientation = (x, y, z)` in
a model file (or `Body(..., orientation=...)`) rotates objects for printing, as
build123d's Rot(x, y, z) about each object's centre, then sets them on the bed.
Checks, export, rendering and the viewer use the *printed* scene; selectors and face
indices are the same in both, because rotating doesn't change topology.
"""

from __future__ import annotations

import numpy as np
import trimesh
from build123d import Pos, Rot
from scipy.spatial.transform import Rotation

from ..api import Body, Scene

IDENTITY = (0.0, 0.0, 0.0)


def matrix(rot: tuple[float, float, float]) -> np.ndarray:
    """3x3 matrix of build123d's Rot(x, y, z) (intrinsic XYZ Euler angles, degrees)."""
    return Rotation.from_euler("XYZ", rot, degrees=True).as_matrix()


_SIMPLE = [(0, 0, 0), (180, 0, 0), (90, 0, 0), (-90, 0, 0), (0, 90, 0), (0, -90, 0)]


def euler_for_up(up: np.ndarray) -> tuple[float, float, float]:
    """Rot(x, y, z) angles that turn the model direction `up` to +Z (the print's up).
    Prefers single-axis turns like (90, 0, 0) so the code stays readable."""
    up = np.asarray(up, float)
    up = up / np.linalg.norm(up)
    for cand in _SIMPLE:
        if np.dot(matrix(cand) @ up, (0, 0, 1)) > 0.9999:
            return tuple(float(c) for c in cand)
    rot, _ = Rotation.align_vectors([[0, 0, 1]], [up])
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        angles = rot.as_euler("XYZ", degrees=True)
    return tuple(float(round(a, 1)) + 0.0 for a in angles)  # +0.0 avoids -0.0


def group_orientations(scene: Scene) -> dict[str, tuple[float, float, float]]:
    out: dict[str, tuple[float, float, float]] = {}
    for b in scene.bodies:
        o = b.orientation or scene.print_orientation or IDENTITY
        g = b.object_name
        if g in out and b.orientation is not None and out[g] != o:
            raise ValueError(f"bodies in group '{g}' have different orientations; a printed "
                             "object can only lie one way")
        if g not in out or b.orientation is not None:
            out[g] = o
    return out


def as_printed(scene: Scene) -> Scene:
    """The scene as it will be printed: each object rotated and set on the bed (z = 0),
    keeping its XY centre."""
    orients = group_orientations(scene)
    if all(o == IDENTITY for o in orients.values()):
        scene.load_printed = _loads(scene, orients)
        return scene
    groups: dict[str, list[Body]] = {}
    for b in scene.bodies:
        groups.setdefault(b.object_name, []).append(b)
    new_bodies: dict[str, Body] = {}
    for g, bodies in groups.items():
        rot = orients[g]
        lo, hi = _bounds(bodies)
        c = (lo + hi) / 2
        rotated = [_transform(b, rot, c) for b in bodies]
        zmin = min(_bounds([r])[0][2] for r in rotated)
        for b, r in zip(bodies, rotated):
            new_bodies[b.name] = _shift(r, (0, 0, -zmin))
    out = Scene(*[new_bodies[b.name] for b in scene.bodies],
                print_settings=scene.print_settings,
                one_color_per_plate=getattr(scene, "one_color_per_plate", False))
    out.load_printed = _loads(scene, orients)
    return out


def _loads(scene: Scene, orients) -> dict[str, np.ndarray]:
    """The model's load direction as printed, per object (empty if no load given)."""
    ps = scene.print_settings
    if ps is None or getattr(ps, "load", None) is None:
        return {}
    v = np.array(ps.load, float)
    return {g: matrix(rot) @ v for g, rot in orients.items()}


def _bounds(bodies: list[Body]) -> tuple[np.ndarray, np.ndarray]:
    los, his = [], []
    for b in bodies:
        if b.is_brep:
            bb = b.shape.bounding_box()
            los.append([bb.min.X, bb.min.Y, bb.min.Z])
            his.append([bb.max.X, bb.max.Y, bb.max.Z])
        else:
            los.append(b.shape.bounds[0])
            his.append(b.shape.bounds[1])
    return np.min(los, axis=0), np.max(his, axis=0)


def _copy(b: Body, shape) -> Body:
    return Body(shape, name=b.name, color=b.color, filament=b.filament, role=b.role,
                group=b.group)


def _transform(b: Body, rot, centre) -> Body:
    cx, cy, cz = (float(v) for v in centre)
    if b.is_brep:
        shape = Pos(cx, cy, cz) * (Rot(*rot) * (Pos(-cx, -cy, -cz) * b.shape))
        return _copy(b, shape)
    m = np.eye(4)
    m[:3, :3] = matrix(rot)
    tm: trimesh.Trimesh = b.shape.copy()
    tm.apply_translation([-cx, -cy, -cz])
    tm.apply_transform(m)
    tm.apply_translation([cx, cy, cz])
    return _copy(b, tm)


def _shift(b: Body, d) -> Body:
    if b.is_brep:
        return _copy(b, Pos(*d) * b.shape)
    tm = b.shape.copy()
    tm.apply_translation(d)
    return _copy(b, tm)
