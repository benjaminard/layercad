"""Find the way to lay an object on the bed that needs the least support.

Only the *up* direction matters for supports, so we score candidate up-vectors:
the six axis directions, "this big flat face down" for the largest flat areas of the
object's convex hull, and an even spread of other directions. A fast vectorised score
ranks them; the best few are then re-checked with the real print checks (which know
about bridges and neighbouring bodies) and the winner is returned as Rot(x, y, z) angles.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import trimesh

from ..api import Body, Scene
from ..profiles import Profile
from ..scene import print_mesh
from ..scene.orient import euler_for_up, matrix


@dataclass
class Candidate:
    up: np.ndarray
    support_area: float  # fast estimate
    bed_area: float
    height: float
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    checked_area: float | None = None  # from the real print checks

    @property
    def score(self) -> float:
        return _score(self.support_area, self.bed_area, self.height)


def _score(support: float, bed: float, height: float) -> float:
    unstable = 400.0 if bed < 15.0 else 0.0  # nothing to stick to
    return support + unstable - 0.02 * min(bed, 400.0) + 0.05 * height


def _directions(mesh: trimesh.Trimesh, n_spread: int = 96) -> list[np.ndarray]:
    dirs = [np.array(v, float) for v in
            ((0, 0, 1), (0, 0, -1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0))]
    # "Put this flat face on the bed": up = -normal of the hull's largest flat regions.
    hull = mesh.convex_hull
    normals = np.round(hull.face_normals, 3)
    keys, inv = np.unique(normals, axis=0, return_inverse=True)
    areas = np.bincount(inv.ravel(), weights=hull.area_faces)
    for k in np.argsort(areas)[::-1][:24]:
        n = keys[k] / np.linalg.norm(keys[k])
        dirs.append(-n)
    # An even spread over the sphere (Fibonacci), for shapes with no big flat faces.
    golden = math.pi * (3 - math.sqrt(5))
    for i in range(n_spread):
        z = 1 - 2 * (i + 0.5) / n_spread
        r = math.sqrt(1 - z * z)
        dirs.append(np.array([r * math.cos(golden * i), r * math.sin(golden * i), z]))
    out: list[np.ndarray] = []
    for d in dirs:
        if not any(np.dot(d, o) > 0.9995 for o in out):
            out.append(d)
    return out


def estimate(mesh: trimesh.Trimesh, up: np.ndarray, max_overhang_deg: float) -> Candidate:
    n = mesh.face_normals @ up
    heights = mesh.vertices @ up
    h0 = heights.min()
    tri_h = heights[mesh.faces]
    on_bed = (tri_h.max(axis=1) - h0 < 0.05) & (n < -0.999)
    limit = -math.sin(math.radians(max_overhang_deg + 0.5))
    over = (n < limit) & ~on_bed
    flat = over & (n < -0.995)  # ceilings: often bridges, count a quarter
    area = mesh.area_faces
    support = float(area[over & ~flat].sum() + 0.25 * area[flat].sum())
    return Candidate(up=up, support_area=support, bed_area=float(area[on_bed].sum()),
                     height=float(heights.max() - h0))


def _object_mesh(bodies: list[Body]) -> trimesh.Trimesh:
    """Outer surface of an object (union of its printed bodies), so faces between a base
    and its inlay don't count as overhangs."""
    import manifold3d as m3

    meshes = [print_mesh(b, "preview") for b in bodies if b.role == "part"]
    try:
        acc = None
        for tm in meshes:
            mf = m3.Manifold(m3.Mesh(vert_properties=np.asarray(tm.vertices, np.float32),
                                     tri_verts=np.asarray(tm.faces, np.uint32)))
            acc = mf if acc is None else acc + mf
        out = acc.to_mesh()
        return trimesh.Trimesh(np.asarray(out.vert_properties)[:, :3],
                               np.asarray(out.tri_verts), process=False)
    except Exception:
        return trimesh.util.concatenate(meshes)


@dataclass
class OrientResult:
    group: str
    rotation: tuple[float, float, float]
    before_area: float  # mm^2 needing support as currently oriented (real checks)
    after_area: float
    tried: int
    before_cost: float = 0.0  # support area + penalty for loading layers apart
    after_cost: float = 0.0

    @property
    def improved(self) -> bool:
        return self.after_cost < self.before_cost - 0.5

    @property
    def for_strength(self) -> bool:
        return self.improved and self.after_area >= self.before_area - 0.5

    def describe(self) -> str:
        if self.for_strength:
            return (f"'{self.group}': rotate {self.rotation} so the load runs along the "
                    "layers (much stronger); supports unchanged.")
        if not self.improved:
            return (f"'{self.group}': current orientation is already best "
                    f"({self.before_area:.0f} mm^2 needs support).")
        return (f"'{self.group}': rotate {self.rotation} -> support needed drops from "
                f"{self.before_area:.0f} to {self.after_area:.0f} mm^2.")


def best_orientation(scene: Scene, profile: Profile, group: str,
                     current: tuple[float, float, float], verify: int = 4) -> OrientResult:
    """Search orientations for one object (group). `current` is its present rotation."""
    from ..checks import run_checks
    from ..scene.orient import as_printed

    bodies = [b for b in scene.bodies if b.object_name == group]
    mesh = _object_mesh(bodies)  # in model coordinates
    cands = [estimate(mesh, d, profile.material.max_overhang_deg) for d in _directions(mesh)]
    cur_up = matrix(current).T @ np.array([0, 0, 1.0])  # model direction that is up now
    cands.sort(key=lambda c: (c.score, not _axis_aligned(c.up)))
    stable = [c for c in cands if c.bed_area >= max(25.0, 0.04 * mesh.area / 6)]
    picks = stable[:verify]
    if not any(np.dot(c.up, cur_up) > 0.9995 for c in picks):
        picks.append(estimate(mesh, cur_up, profile.material.max_overhang_deg))

    load = getattr(scene.print_settings, "load", None) if scene.print_settings else None

    def strength_penalty(up_model: np.ndarray) -> float:
        """Extra 'support area' charged for printing with the load across the layers."""
        if load is None:
            return 0.0
        c = abs(float(np.dot(np.array(load), up_model)))
        return 500.0 * max(0.0, c - 0.3)

    def real_area(rot: tuple[float, float, float]) -> float:
        trial = _with_orientation(scene, group, rot)
        sup = run_checks(as_printed(trial), profile, only=["overhang", "island"]).supports
        return sup["area_mm2"] if group in _groups_of(trial, sup["bodies"]) else 0.0

    before = real_area(current)
    cur_pen = strength_penalty(cur_up)
    best_rot, best_area, best_score = current, before, _score(before + cur_pen, 1e9, 0)
    best_cost = before + cur_pen
    # Must sit stably: a real flat area on the bed, not balanced on an edge or corner.
    min_bed = max(25.0, 0.04 * mesh.area / 6)
    for c in picks:
        if c.bed_area < min_bed:
            continue
        rot = euler_for_up(c.up)
        area = real_area(rot)
        cost = area + strength_penalty(c.up)
        s = _score(cost, c.bed_area, c.height)
        if cost < best_cost - 0.5 or (abs(cost - best_cost) <= 0.5 and s < best_score - 1.0):
            best_rot, best_area, best_score, best_cost = rot, area, s, cost
    return OrientResult(group=group, rotation=best_rot, before_area=before,
                        after_area=best_area, tried=len(cands), before_cost=before + cur_pen,
                        after_cost=best_cost)


def _axis_aligned(v: np.ndarray) -> bool:
    return bool(np.max(np.abs(v)) > 0.9995)


def _groups_of(scene: Scene, body_names: list[str]) -> set[str]:
    return {b.object_name for b in scene.bodies if b.name in body_names}


def _with_orientation(scene: Scene, group: str, rot) -> Scene:
    """A copy of the scene with one object's orientation set."""
    from ..scene.orient import group_orientations

    orients = group_orientations(scene)
    bodies = []
    for b in scene.bodies:
        o = rot if b.object_name == group else orients[b.object_name]
        bodies.append(Body(b.shape, name=b.name, color=b.color, filament=b.filament,
                           role=b.role, group=b.group, orientation=o, swing=b.swing))
    return Scene(*bodies)
