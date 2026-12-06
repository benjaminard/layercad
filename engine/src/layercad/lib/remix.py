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

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh
from build123d import Align, Cylinder, Location, Plane, Vector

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


def _rot_z_to(a) -> Location:
    """A rotation taking +Z to direction a."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    if abs(a[2]) > 0.9999:
        return Location((0, 0, 0), (1, 0, 0), 0 if a[2] > 0 else 180)
    axis = np.cross((0, 0, 1.0), a)
    return Location((0, 0, 0), tuple(axis / np.linalg.norm(axis)),
                    float(np.degrees(np.arccos(a[2]))))


def _place(shape, origin, rot):
    return Location(tuple(float(v) for v in origin)) * rot * shape


@dataclass
class ThreadInfo:
    """A thread found on a mesh (MeshPart.find_thread). Lengths in mm."""
    origin: tuple[float, float, float]     # on the axis, where the thread starts
    direction: tuple[float, float, float]  # the axis, pointing along the thread
    length: float
    major_d: float                         # outer diameter (crests of a bolt / roots of a nut)
    minor_d: float
    pitch: float
    external: bool                         # a bolt/neck (True) or a nut/threaded hole (False)
    right_handed: bool = True

    def __str__(self) -> str:
        kind = "external (bolt/neck)" if self.external else "internal (nut/hole)"
        o = ", ".join(f"{v:.2f}" for v in self.origin)
        return (f"{kind} thread: {self.major_d:.2f} mm outer, {self.minor_d:.2f} mm inner, "
                f"pitch {self.pitch:.2f} mm{'' if self.right_handed else ' (left-handed)'}, "
                f"{self.length:.2f} mm long from ({o}) along {self.direction}")


def as_mesh(shape) -> "MeshPart":
    """A build123d shape as a MeshPart, so it can go on the left of - / + / & with meshes:
    lid = as_mesh(cap) - jar.thread_cutter()."""
    from ..api import Body
    from ..scene import print_mesh

    return MeshPart(print_mesh(Body(shape, name="shape"), "export"), "shape")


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
        # a - (a + b) or cuts along a mesh's own surface leave paper-thin slivers that print
        # as islands in mid-air: drop separate bits with next to no volume
        bits = mf.decompose()
        if len(bits) > 1:
            keep = [b for b in bits if b.volume() > 0.05]
            if keep and len(keep) < len(bits):
                import manifold3d as m3

                mf = m3.Manifold.compose(keep)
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
                # the thread's real outer diameter: the furthest surface that faces the axis
                # in a band just past r_max (where the groove bottoms out)
                band = span & (facing > 0) & (r <= r_max + 2.0)
                hint = (f"; the thread reaches {r[band].max():.2f} mm from the axis here, so "
                        f"try d={2 * r[band].max() + 0.1:.1f}") if band.any() else ""
                raise ValueError(
                    f"other surface sits {r_max:.2f}-{r_max + by + 0.05:.2f} mm from the "
                    "axis, so widening the hole would cut into it; check d or use a smaller "
                    f"by{hint}. Start origin/length inside the thread, clear of the part's "
                    "end faces")
        # full shift from r = d/4 outwards, fading to 0 on the axis (no folded triangles)
        w = np.clip(r / (d / 4), 0.0, 1.0)
        step = (-by if external else by) * w
        v2 = v.copy()
        v2[sel] += unit[sel] * step[sel, None]
        return MeshPart(trimesh.Trimesh(v2, np.asarray(self.mesh.faces), process=False),
                        self.source)

    def find_thread(self, direction=(0.0, 0.0, 1.0), center=None) -> ThreadInfo:
        """Measure a thread on this mesh: where it runs, its diameters, pitch and hand.

        direction: the thread's axis (default Z); center: a point on the axis (default the
        middle of the bounding box). Finds the longest threaded stretch, outside (a bolt or
        jar neck) or inside (a nut or threaded hole). print(m.find_thread()) to read it."""
        a = np.asarray(direction, float)
        a /= np.linalg.norm(a)
        c = np.asarray(center if center is not None else
                       (self.mesh.bounds[0] + self.mesh.bounds[1]) / 2, float)
        e1 = np.cross(a, (1.0, 0, 0) if abs(a[0]) < 0.9 else (0, 1.0, 0))
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(a, e1)
        t = (np.asarray(self.mesh.vertices) - c) @ a
        t0, t1 = float(t.min()), float(t.max())
        by_t: dict[float, list] = {}         # per slice: loops round the axis
        for tt in np.arange(t0 + 0.05, t1 - 0.05, 0.1):
            sec = self.mesh.section(plane_origin=c + a * tt, plane_normal=a)
            if sec is None:
                continue
            for loop in sec.discrete:
                q = np.asarray(loop) - c
                x, y = q @ e1, q @ e2
                r = np.hypot(x, y)
                ang = np.arctan2(y, x)
                if np.ptp(np.unwrap(ang)) < 1.9 * np.pi:
                    continue                  # doesn't go round the axis
                # the thread's phase here: the first harmonic of r(angle), weighted by the
                # length of each piece of the loop (robust to uneven tessellation)
                seg = np.linalg.norm(np.diff(q, axis=0, append=q[:1]), axis=1)
                phase = float(np.angle(np.sum(seg * (r - r.mean()) * np.exp(1j * ang))))
                by_t.setdefault(round(float(tt), 3), []).append(
                    (float(tt), r.min(), r.max(), phase, r.mean()))
        # the outermost loop carries an external thread, the innermost an internal one
        best = None
        for kind in (True, False):
            pick = [(max if kind else min)(v, key=lambda w: w[4]) for _, v in sorted(by_t.items())]
            run, runs = [], []
            for row in pick:
                if row[2] - row[1] > 0.2:      # not round: threaded here
                    run.append(row)
                elif run:
                    runs.append(run)
                    run = []
            if run:
                runs.append(run)
            for run in runs:
                if len(run) >= 10 and (best is None or len(run) > len(best[1])):
                    best = (kind, run)
        if best is None:
            raise ValueError("no thread found along that axis; give direction= (and center=) "
                             "for a thread that isn't along Z through the middle")
        kind, run = best
        ts = np.array([r[0] for r in run])
        phase = np.unwrap(np.array([r[3] for r in run]))
        mid = slice(len(run) // 6, len(run) - len(run) // 6)   # leave out chamfered ends
        slope = np.polyfit(ts[mid], phase[mid], 1)[0]   # radians per mm along the axis
        pitch = abs(2 * np.pi / slope) if abs(slope) > 1e-6 else 0.0
        o = c + a * ts[0]
        return ThreadInfo(origin=tuple(round(float(v), 3) for v in o),
                          direction=tuple(round(float(v), 4) for v in a),
                          length=round(float(ts[-1] - ts[0]) + 0.1, 2),
                          major_d=round(2 * max(r[2] for r in run), 2),
                          minor_d=round(2 * min(r[1] for r in run), 2),
                          pitch=round(float(pitch), 2), external=kind,
                          right_handed=bool(slope > 0))

    def thread_cutter(self, thread: ThreadInfo | None = None, *, fit: str = "sliding",
                      extend: float = 1.0) -> "MeshPart":
        """The shape that cuts the mating thread: a copy of this mesh's thread, grown by the
        fit's clearance, filled in to the axis and `extend` mm longer at each end. Pitch,
        profile and phase are the original's, so the new part screws on.

            t = jar.find_thread()                   # the jar's neck
            z0 = t.origin[2] + 0.4                  # clear of the jar's shoulder
            cap = Pos(0, 0, z0) * Cylinder(t.major_d / 2 + 2.4, t.length + 1 + 2.4,
                                           align=(Align.CENTER, Align.CENTER, Align.MIN))
            lid = as_mesh(cap) - jar.thread_cutter(t)    # screws onto the jar
            Body(lid, name="lid", group="lid", orientation=(180, 0, 0))   # print upside down

        The cutter reaches `extend` mm past the thread's ends, so leave that much room above
        it in a cap (the + 1 above) before the top wall.

        For an internal thread (a nut) it gives the bolt that fits it (shrunk by the fit)."""
        from ..profiles import fit as _fit

        t = thread or self.find_thread()
        by = _fit(fit)
        o, a = np.asarray(t.origin, float), np.asarray(t.direction, float)
        rot = _rot_z_to(a)
        span = t.length + 2 * extend               # copy past both ends: run-outs, the rim
        start = o - a * extend
        if t.external:
            band = Cylinder(t.major_d / 2 + 1.0, span, align=(Align.CENTER, Align.CENTER,
                                                               Align.MIN))
            copy = self & _place(band, start, rot)
            grown = copy._shift_radial(start, a, span, t.major_d, +by, outward_facing=True)
            core = Cylinder(t.minor_d / 2 - 0.2, span, align=(Align.CENTER, Align.CENTER, Align.MIN))
            return grown + _place(core, start, rot)
        # the space inside the nut is the bolt (only along the thread: past its ends there's
        # no nut to shape it)
        band = Cylinder(t.major_d / 2 + 0.5, t.length, align=(Align.CENTER, Align.CENTER,
                                                               Align.MIN))
        hole = as_mesh(_place(band, o, rot)) - self
        return hole._shift_radial(o, a, t.length, t.major_d, -by, outward_facing=True)

    def _shift_radial(self, o, a, length, d, by, *, outward_facing: bool) -> "MeshPart":
        v = np.asarray(self.mesh.vertices, float)
        rel = v - o
        tt = rel @ a
        radial = rel - np.outer(tt, a)
        r = np.linalg.norm(radial, axis=1)
        unit = np.divide(radial, r[:, None], out=np.zeros_like(radial), where=r[:, None] > 1e-9)
        facing = np.einsum("ij,ij->i", np.asarray(self.mesh.vertex_normals), unit)
        sel = (r <= d / 2 + 0.5) & ((facing > 0) if outward_facing else (facing < 0))
        w = np.clip(r / (d / 4), 0.0, 1.0)
        v2 = v.copy()
        v2[sel] += unit[sel] * (by * w[sel])[:, None]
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


__all__ = ["MeshPart", "ThreadInfo", "as_mesh", "remix", "remix_parts"]
