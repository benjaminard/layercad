"""Import existing models and remix them.

    part = remix("imports/bracket.step")     STEP: a real build123d solid; fillets,
                                             selectors, everything works
    m = remix("imports/benchy.stl")          STL / 3MF / OBJ: a mesh you can still cut,
                                             add to, move, scale and check
    m -= Pos(0, 0, 10) * hole(d=5, through=True)
    m += m.at("+Z") * text("HI", size=6)     place things on its bounding-box sides
    m = m.scaled(1.2).resized(z=30)
    return Scene(Body(m, name="remix"))

    parts = remix_parts("imports/stand.3mf")   multi-part files: {"Part 1": mesh, ...}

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

    def loosen_thread(self, origin, direction, *, length: float, d: float,
                      external: bool, by: float | None = None) -> "MeshPart":
        """Give an imported thread more clearance without redrawing it.

        Moves the thread's surface radially by `by` mm (default: half the profile's
        "sliding" fit, the same each side gets in threaded_rod/tap): an external thread
        (bolt, post) gets thinner, an internal one (nut, threaded hole) gets wider. Pitch,
        phase and profile stay the author's, so the parts still line up the same way.

        origin: a point on the thread's axis where the thread starts; direction: the axis,
        pointing along the thread; length: how far it runs; d: its major diameter (approx.).
        Only surface within d/2 + 0.25 mm of the axis is moved; do both mating parts.
        """
        from ..profiles import fit

        by = round(fit("sliding") / 2, 3) if by is None else float(by)
        if by <= 0:
            raise ValueError("by must be a positive clearance in mm")
        o = np.asarray(origin, float)
        a = np.asarray(direction, float)
        a = a / np.linalg.norm(a)
        v = np.asarray(self.mesh.vertices, float)
        rel = v - o
        t = rel @ a
        radial = rel - np.outer(t, a)
        r = np.linalg.norm(radial, axis=1)
        r_max = d / 2 + 0.25
        span = (t >= -1e-4) & (t <= length + 1e-4)
        unit = np.divide(radial, r[:, None], out=np.zeros_like(radial), where=r[:, None] > 1e-9)
        # only surface facing the mating part (out of a bolt, into a hole) moves: at thread
        # run-outs the other part can sit on the far side, and moving that would collide
        facing = np.einsum("ij,ij->i", np.asarray(self.mesh.vertex_normals), unit)
        facing = facing if external else -facing
        sel = span & (r <= r_max) & (facing > 0)
        if not sel.any():
            raise ValueError(f"no surface within {r_max:.2f} mm of that axis over its "
                             f"{length} mm; check origin, direction and d")
        if not external:  # moving outward must not pass the wall around the thread
            near = span & (r > r_max) & (r <= r_max + by + 0.05)
            if near.any():
                raise ValueError(
                    f"other surface sits {r_max:.2f}-{r_max + by + 0.05:.2f} mm from the "
                    "axis, so widening the hole would cut into it; check d or use a smaller by")
        # full shift from r = d/4 outwards, fading to 0 on the axis (no folded triangles)
        w = np.clip(r / (d / 4), 0.0, 1.0)
        step = (-by if external else by) * w
        v2 = v.copy()
        v2[sel] += unit[sel] * step[sel, None]
        return MeshPart(trimesh.Trimesh(v2, np.asarray(self.mesh.faces), process=False),
                        self.source)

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
    if part is not None or ext == ".3mf":
        parts = remix_parts(p)
        if part is not None:
            if part not in parts:
                raise KeyError(f"no part '{part}' in {p.name}; parts: {list(parts)}")
            return parts[part]
        if len(parts) == 1:
            return next(iter(parts.values()))
        return MeshPart(_clean(trimesh.util.concatenate([m.mesh for m in parts.values()])),
                        p.name)
    loaded = trimesh.load(str(p), force=None)
    if isinstance(loaded, trimesh.Scene):
        tm = trimesh.util.concatenate(loaded.dump(concatenate=False))
    else:
        tm = loaded
    return MeshPart(_clean(tm), p.name)


def _clean(tm: trimesh.Trimesh) -> trimesh.Trimesh:
    tm.merge_vertices()
    tm.update_faces(tm.nondegenerate_faces())
    tm.remove_unreferenced_vertices()
    trimesh.repair.fix_normals(tm)
    if not tm.is_watertight:
        trimesh.repair.fill_holes(tm)
    return tm


def _bambu_meta(p: Path) -> tuple[dict[str, str], dict[str, str]]:
    """From a Bambu Studio / OrcaSlicer 3MF: object/part id -> name, and part id ->
    subtype (normal_part, modifier_part, negative_part, support_blocker, ...)."""
    import zipfile
    from xml.etree import ElementTree

    try:
        with zipfile.ZipFile(p) as z:
            root = ElementTree.fromstring(z.read("Metadata/model_settings.config"))
    except (KeyError, OSError, zipfile.BadZipFile, ElementTree.ParseError):
        return {}, {}
    names, subtypes = {}, {}
    for el in root.iter():
        if el.tag in ("object", "part") and el.get("id"):
            name = next((m.get("value") for m in el.findall("metadata")
                         if m.get("key") == "name"), None)
            if name:
                names.setdefault(el.get("id"), name)
            if el.tag == "part" and el.get("subtype"):
                subtypes[el.get("id")] = el.get("subtype")
    return names, subtypes


def _read_3mf(p: Path) -> list[tuple[str, trimesh.Trimesh]]:
    """Each build item of a 3MF as (name, mesh in place). Uses lib3mf, which follows
    components into sub-files the way slicers write them; slicer-only volumes
    (modifiers, negative parts, support blockers) are left out."""
    import lib3mf

    model = lib3mf.get_wrapper().CreateModel()
    reader = model.QueryReader("3mf")
    reader.SetStrictModeActive(False)
    reader.ReadFromFile(str(p))
    names, subtypes = _bambu_meta(p)

    def mat(t) -> np.ndarray:  # 3MF row-vector 4x3 -> column-vector 4x4
        m = np.eye(4)
        for i in range(4):
            for j in range(3):
                m[j, i] = t.Fields[i][j]
        return m

    def collect(res, transform: np.ndarray, acc: list) -> None:
        rid = res.GetResourceID()
        if res.IsMeshObject():
            mo = model.GetMeshObjectByID(rid)
            verts = np.array([v.Coordinates[:] for v in mo.GetVertices()], float)
            tris = np.array([t.Indices[:] for t in mo.GetTriangleIndices()], np.int64)
            if len(tris):
                tm = trimesh.Trimesh(verts, tris, process=False)
                tm.apply_transform(transform)
                acc.append(tm)
        elif res.IsComponentsObject():
            co = model.GetComponentsObjectByID(rid)
            for i in range(co.GetComponentCount()):
                c = co.GetComponent(i)
                sub = c.GetObjectResource()
                if subtypes.get(str(sub.GetModelResourceID()), "normal_part") != "normal_part":
                    continue
                tc = mat(c.GetTransform()) if c.HasTransform() else np.eye(4)
                collect(sub, transform @ tc, acc)

    out = []
    items = model.GetBuildItems()
    while items.MoveNext():
        item = items.GetCurrent()
        res = item.GetObjectResource()
        t = mat(item.GetObjectTransform()) if item.HasObjectTransform() else np.eye(4)
        acc: list = []
        collect(res, t, acc)
        if acc:
            name = (names.get(str(res.GetModelResourceID())) or res.GetName()
                    or f"part {len(out) + 1}")
            out.append((name, trimesh.util.concatenate(acc)))
    return out


def remix_parts(path: str | Path) -> dict[str, MeshPart]:
    """Every part of a multi-part file (3MF/GLB/OBJ) as its own mesh, keyed by the name the
    slicer or author gave it, in place. A single-part file gives one entry."""
    p = _resolve(path)
    if p.suffix.lower() == ".3mf":
        pieces = _read_3mf(p)
    else:
        loaded = trimesh.load(str(p), force=None)
        if not isinstance(loaded, trimesh.Scene):
            return {p.stem: MeshPart(_clean(loaded), p.name)}
        pieces = []
        for node in loaded.graph.nodes_geometry:
            transform, gname = loaded.graph[node]
            tm = loaded.geometry[gname].copy()
            tm.apply_transform(transform)
            pieces.append((str(node), tm))
    out: dict[str, MeshPart] = {}
    for name, tm in pieces:
        key, n = name, 2
        while key in out:
            key, n = f"{name} {n}", n + 1
        out[key] = MeshPart(_clean(tm), f"{p.name}: {key}")
    if not out:
        raise ValueError(f"{p.name} has no printable parts")
    return out


__all__ = ["MeshPart", "remix", "remix_parts"]
