"""Import existing models and remix them.

    part = remix("imports/bracket.step")     STEP: a real build123d solid; fillets,
                                             selectors, everything works
    m = remix("imports/benchy.stl")          STL / 3MF / OBJ: a mesh you can still cut,
                                             add to, move, scale and check
    m -= Pos(0, 0, 10) * hole(d=5, through=True)
    m += m.at("+Z") * text("HI", size=6)     place things on its bounding-box sides
    m = m.scaled(1.2).resized(z=30)
    return Scene(Body(m, name="remix"))

Mesh booleans run in Manifold (fast and robust). Put the mesh on the left of + / - / &
(`m + Box(...)`, not `Box(...) + m`). Relative paths are relative to the model file.
Downloaded models keep their license: credit the author when you share a remix.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh
from build123d import Location, Plane, Vector

MESH_TYPES = (".stl", ".3mf", ".obj", ".ply", ".off", ".glb", ".gltf")
STEP_TYPES = (".step", ".stp")


def _resolve(path: str | Path) -> Path:
    from ..backends.build123d_backend import model_dir

    p = Path(path).expanduser()
    if not p.is_absolute():
        p = model_dir() / p
    if not p.exists():
        raise FileNotFoundError(f"no file at {p}")
    return p


def _manifold(tm: trimesh.Trimesh):
    import manifold3d as m3

    mf = m3.Manifold(m3.Mesh(vert_properties=np.asarray(tm.vertices, np.float32),
                             tri_verts=np.asarray(tm.faces, np.uint32)))
    if mf.status() != m3.Error.NoError or mf.is_empty():
        raise ValueError(f"not a closed solid ({mf.status()})")
    return mf


def _to_trimesh(mf) -> trimesh.Trimesh:
    out = mf.to_mesh()
    return trimesh.Trimesh(np.asarray(out.vert_properties)[:, :3],
                           np.asarray(out.tri_verts), process=False)


class MeshPart:
    """A watertight triangle mesh with booleans, placement and checks support."""

    def __init__(self, mesh: trimesh.Trimesh, source: str = ""):
        self.mesh = mesh
        self.source = source
        try:
            self._mf = _manifold(mesh)
        except Exception:
            raise ValueError(
                f"{source or 'this mesh'} isn't a closed solid (it has holes or bad edges), "
                "so it can't be cut or combined. Repair it first (Bambu Studio / "
                "OrcaSlicer: right-click > Fix model), or use a STEP file.") from None

    # --- what it is -----------------------------------------------------------------------
    @property
    def min(self) -> Vector:
        return Vector(*self.mesh.bounds[0])

    @property
    def max(self) -> Vector:
        return Vector(*self.mesh.bounds[1])

    @property
    def size(self) -> Vector:
        return Vector(*self.mesh.extents)

    @property
    def center(self) -> Vector:
        return Vector(*((self.mesh.bounds[0] + self.mesh.bounds[1]) / 2))

    @property
    def volume(self) -> float:
        return float(self.mesh.volume)

    def __repr__(self) -> str:
        s = self.size
        return f"MeshPart({self.source!r}, {s.X:.1f} x {s.Y:.1f} x {s.Z:.1f} mm)"

    # --- booleans -------------------------------------------------------------------------
    def _other(self, other):
        if isinstance(other, MeshPart):
            return other._mf
        if hasattr(other, "wrapped"):  # a build123d shape: tessellate finely
            from ..api import Body
            from ..scene import print_mesh

            return _manifold(print_mesh(Body(other, name="tool"), "export"))
        raise TypeError(f"can't combine a mesh with {type(other).__name__}")

    def _new(self, mf) -> "MeshPart":
        out = MeshPart.__new__(MeshPart)
        out.mesh, out._mf, out.source = _to_trimesh(mf), mf, self.source
        if out.mesh.is_empty:
            raise ValueError("that operation left nothing of the mesh")
        return out

    def __add__(self, other):
        return self._new(self._mf + self._other(other))

    def __sub__(self, other):
        return self._new(self._mf - self._other(other))

    def __and__(self, other):
        return self._new(self._mf ^ self._other(other))

    # --- moving and sizing ---------------------------------------------------------------
    def moved(self, loc: Location) -> "MeshPart":
        """Lets Pos(...) * m, Rot(...) * m and on(face) * m work like for solids."""
        m = loc.wrapped.Transformation()
        mat = np.eye(4)
        for i in range(3):
            for j in range(4):
                mat[i, j] = m.Value(i + 1, j + 1)
        return self.transformed(mat)

    def transformed(self, matrix: np.ndarray) -> "MeshPart":
        tm = self.mesh.copy()
        tm.apply_transform(matrix)
        return MeshPart(tm, self.source)

    def scaled(self, k: float | tuple[float, float, float]) -> "MeshPart":
        """Scale about the centre: a number, or (x, y, z) factors."""
        k3 = np.array(k if isinstance(k, (tuple, list)) else (k, k, k), float)
        c = (self.mesh.bounds[0] + self.mesh.bounds[1]) / 2
        mat = np.eye(4)
        mat[:3, :3] = np.diag(k3)
        mat[:3, 3] = c - k3 * c
        return self.transformed(mat)

    def resized(self, x: float | None = None, y: float | None = None,
                z: float | None = None, *, keep_ratio: bool = True) -> "MeshPart":
        """Scale so one or more sides have these sizes (mm). With keep_ratio and one size
        given, the others follow proportionally."""
        cur = self.mesh.extents
        want = [x, y, z]
        given = [(i, w) for i, w in enumerate(want) if w is not None]
        if not given:
            return self
        if keep_ratio and len(given) == 1:
            i, w = given[0]
            return self.scaled(w / cur[i])
        return self.scaled(tuple((w / cur[i]) if w is not None else 1.0
                                 for i, w in enumerate(want)))

    def on_bed(self) -> "MeshPart":
        """Move so the lowest point sits on z = 0."""
        mat = np.eye(4)
        mat[2, 3] = -self.mesh.bounds[0][2]
        return self.transformed(mat)

    def at(self, side: str = "+Z", at: tuple[float, float] = (0.0, 0.0)) -> Location:
        """A location on a side of the bounding box, +Z pointing out (like on(face)).
        side: "+X" "-X" "+Y" "-Y" "+Z" "-Z". Good for flat-sided models."""
        from .place import _DIRS

        if side not in _DIRS:
            raise ValueError(f"side must be one of {list(_DIRS)}")
        n = np.array(_DIRS[side], float)
        lo, hi = self.mesh.bounds
        c = (lo + hi) / 2
        k = int(np.argmax(np.abs(n)))
        c[k] = hi[k] if n[k] > 0 else lo[k]
        up = Vector(0, 0, 1)
        nz = Vector(*n)
        x = Vector(1, 0, 0) if abs(nz.dot(up)) > 0.999 else up.cross(nz).normalized()
        y = nz.cross(x)
        origin = Vector(*c) + x * at[0] + y * at[1]
        return Location(Plane(origin=origin, x_dir=x, z_dir=nz))

    def cut_below(self, z: float) -> "MeshPart":
        """Keep only what's above height z (e.g. remove a base), resting on z."""
        import manifold3d as m3

        return self._new(self._mf.trim_by_plane((0.0, 0.0, 1.0), float(z)))

    def cut_above(self, z: float) -> "MeshPart":
        """Keep only what's below height z."""
        return self._new(self._mf.trim_by_plane((0.0, 0.0, -1.0), -float(z)))


def remix(path: str | Path, *, part: str | None = None):
    """Load a STEP (editable solid) or STL/3MF/OBJ (mesh) file to build on.
    For 3MF files with several objects, `part=` picks one by name (default: all)."""
    p = _resolve(path)
    ext = p.suffix.lower()
    if ext in STEP_TYPES:
        from build123d import Part, import_step

        comp = import_step(str(p))
        solids = comp.solids()
        if not solids:
            raise ValueError(f"{p.name} has no solids")
        out = solids[0]
        for s in solids[1:]:
            out = out + s
        return out if isinstance(out, Part) else Part(out.wrapped)
    if ext not in MESH_TYPES:
        raise ValueError(f"can't import {ext} files; use {STEP_TYPES + MESH_TYPES}")
    loaded = trimesh.load(str(p), force=None)
    if isinstance(loaded, trimesh.Scene):
        geoms = loaded.geometry
        if part is not None:
            if part not in geoms:
                raise KeyError(f"no part '{part}' in {p.name}; parts: {list(geoms)}")
            meshes = [loaded.dump(concatenate=False)[list(geoms).index(part)]]
        else:
            meshes = loaded.dump(concatenate=False)
        tm = trimesh.util.concatenate(meshes)
    else:
        tm = loaded
    tm.merge_vertices()
    tm.update_faces(tm.nondegenerate_faces())
    tm.remove_unreferenced_vertices()
    trimesh.repair.fix_normals(tm)
    if not tm.is_watertight:
        trimesh.repair.fill_holes(tm)
    return MeshPart(tm, p.name)


__all__ = ["MeshPart", "remix"]
