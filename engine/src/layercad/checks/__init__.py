"""Print checks. Each check reads the active profile and returns structured Findings
that the viewer highlights and the AI reads.

A finding names the body, the B-rep faces involved (so the viewer can paint them and the
AI can select them), the measured value, the limit it broke, and what to do about it.

Bodies in the same group print as one object, so they support each other: an inlay
resting in a pocket is not an overhang, and only the object as a whole needs bed contact.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

import manifold3d as m3
import numpy as np
import trimesh

from ..api import Body, Scene
from ..profiles import Profile
from ..scene import print_mesh_with_ids

SEVERITIES = ("error", "warning", "info")  # won't print / may print badly / worth knowing


@dataclass
class Finding:
    check: str
    severity: str
    body: str
    message: str
    value: float | None = None
    limit: float | None = None
    faces: list[int] = field(default_factory=list)
    hint: str | None = None
    area: float | None = None  # mm^2 involved (overhangs: the area that needs support)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Report:
    findings: list[Finding]
    profile: dict[str, Any]

    @property
    def supports(self) -> dict[str, Any]:
        """Does this print need supports, and how much?"""
        need = [f for f in self.findings
                if f.check in ("overhang", "island") and f.severity in ("warning", "error")]
        area = round(sum(f.area or 0.0 for f in need), 1)
        return {"needed": bool(need), "area_mm2": area,
                "faces": sorted({x for f in need for x in f.faces}),
                "bodies": sorted({f.body for f in need})}

    @property
    def verdict(self) -> str:
        sev = {f.severity for f in self.findings}
        return "errors" if "error" in sev else "warnings" if "warning" in sev else "ok"

    def to_dict(self) -> dict[str, Any]:
        return {"verdict": self.verdict, "profile": self.profile,
                "supports": self.supports,
                "findings": [f.to_dict() for f in self.findings]}

    def summary(self) -> str:
        sup = self.supports
        support_line = ("Supports: not needed." if not sup["needed"] else
                        f"Supports: NEEDED under {sup['area_mm2']:.0f} mm^2 "
                        f"({len(sup['faces'])} faces). make_support_free can usually fix this.")
        if not self.findings:
            return "Print checks: ok, nothing found.\n" + support_line
        lines = [f"Print checks: {self.verdict}", support_line]
        for f in self.findings:
            faces = f" faces {f.faces}" if f.faces else ""
            lines.append(f"- [{f.severity}] {f.body}{faces}: {f.message}"
                         + (f" -> {f.hint}" if f.hint else ""))
        return "\n".join(lines)


@dataclass
class Ctx:
    body: Body
    mesh: trimesh.Trimesh
    face_ids: np.ndarray
    profile: Profile
    bed_z: float
    neighbours: trimesh.Trimesh | None  # other printed bodies in the same object


CHECKS: dict[str, Callable[[Ctx], list[Finding]]] = {}


def check(name: str):
    def deco(fn):
        CHECKS[name] = fn
        return fn
    return deco


def _faces(ctx: Ctx, tri_mask: np.ndarray) -> list[int]:
    if not ctx.body.is_brep:  # a mesh has no B-rep faces to point at
        return []
    return sorted({int(i) for i in ctx.face_ids[tri_mask]})


def _manifold(tm: trimesh.Trimesh) -> m3.Manifold:
    """Manifold of a mesh; raises if the mesh isn't a valid closed solid (Manifold reports
    that through status(), not an exception)."""
    mf = m3.Manifold(m3.Mesh(vert_properties=np.asarray(tm.vertices, np.float32),
                             tri_verts=np.asarray(tm.faces, np.uint32)))
    if mf.status() != m3.Error.NoError:
        raise ValueError(f"not a valid solid: {mf.status()}")
    return mf


@check("watertight")
def _watertight(ctx: Ctx) -> list[Finding]:
    tm = ctx.mesh
    ok = tm.is_watertight and tm.is_winding_consistent
    if ok:
        try:
            _manifold(tm)
        except Exception:
            ok = False
    where = ""
    if ok and ctx.body.is_brep:
        # The preview mesh can be fine while the finer export mesh has a hole (seen where a
        # ramp met a 1 mm notch): check what the slicer will actually get.
        from ..scene import print_mesh

        try:
            ex = print_mesh(ctx.body, "export")
            ok = ex.is_watertight and ex.is_winding_consistent
            if ok:
                _manifold(ex)
        except Exception:
            ok = False
        where = " at export resolution"
    if ok:
        return []
    return [Finding("watertight", "error", ctx.body.name,
                    f"the mesh has holes or bad edges{where}, so slicers may fail or guess",
                    hint="usually where two features meet in a thin edge or a 0-1 mm step: "
                         "overlap them a little or line them up exactly")]


@check("counterbore")
def _counterbores(ctx: Ctx) -> list[Finding]:
    """A socket-head counterbore that goes all the way through: nothing left for the
    screw's head to sit on (the plate was thinner than the head)."""
    if not ctx.body.is_brep:
        return []
    from ..evalgeom import holes
    from ..lib.holes import SCREWS

    shrink = ctx.profile.material.hole_shrink_mm
    found = holes(ctx.body.shape)
    out = []
    for name, sc in SCREWS.items():
        cb = sc["head_d"] + shrink + 0.4                    # what hole(head="socket") cuts
        shank = [sc[k] + shrink for k in ("clearance", "close", "tap")]
        for h in found:
            if abs(h.d - cb) > 0.05:
                continue
            under = [o for o in found if o is not h and min(abs(o.d - x) for x in shank) < 0.1
                     and abs(float(np.dot(o.axis, h.axis))) > 0.999
                     and np.linalg.norm(np.cross(o.origin - h.origin, h.axis)) < 0.3]
            if not under:
                out.append(Finding(
                    "counterbore", "warning", ctx.body.name,
                    f"the {name} counterbore ({h.d:.2f} mm) goes all the way through: the "
                    "screw head has nothing to sit on",
                    value=round(h.d, 2),
                    hint=f"make it at least {sc['head_h'] + 0.2 + 2:.1f} mm thick there "
                         f"({sc['head_h'] + 0.2:.1f} mm head + 2 mm under it), or use "
                         "head='countersunk' or no head"))
    return out


@check("island")
def _islands(ctx: Ctx) -> list[Finding]:
    """Places where a layer starts with nothing under it: the lowest point of a region
    that isn't on the bed (a tab hanging under a lip, a ball's underside). The overhang
    check measures how far a surface reaches out; this catches what starts in mid-air.
    Found on the garage ramp, whose hook tab Bambu Studio called a "floating region"."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    tm = ctx.mesh
    v, e = tm.vertices, tm.edges_unique
    if len(v) == 0:
        return []
    z = v[:, 2]
    flat = np.abs(z[e[:, 0]] - z[e[:, 1]]) < 1e-3
    g = coo_matrix((np.ones(int(flat.sum())), (e[flat, 0], e[flat, 1])), shape=(len(v), len(v)))
    n, lab = connected_components(g, directed=False)
    # a level patch with any lower neighbour continues downward: not where a layer starts
    ne = e[~flat]
    higher = np.where(z[ne[:, 0]] > z[ne[:, 1]], ne[:, 0], ne[:, 1])
    has_lower = np.zeros(n, bool)
    has_lower[lab[higher]] = True
    down = tm.face_normals[:, 2] < -0.3          # the patch must face down (not a hole floor)
    faces_down = np.zeros(n, bool)
    faces_down[lab[tm.faces[down].ravel()]] = True
    comp_z = np.zeros(n)
    comp_z[lab] = z
    cand = np.flatnonzero(~has_lower & faces_down & (comp_z > ctx.bed_z + 0.05))
    out = []
    for c in cand:
        idx = np.flatnonzero(lab == c)
        p = v[idx].mean(0)
        touching = np.isin(tm.faces, idx).any(1) & down
        centers = tm.triangles_center[touching]
        if len(centers) and _supported_by_neighbours(ctx, centers).mean() > 0.5:
            continue  # another body of the same object is right under it (an inlay)
        area = float(tm.area_faces[touching].sum())
        pts = tm.vertices[tm.faces[touching].ravel()] if touching.any() else v[idx]
        span = np.ptp(pts[:, :2], axis=0) if len(pts) else np.zeros(2)
        # narrower than one line: the slicer drops it anyway (a sliver, not a real island)
        sev = "info" if span.min() < ctx.profile.line_width else "warning"
        out.append(Finding(
            "island", sev, ctx.body.name,
            f"a region starts in mid-air at {p[2] - ctx.bed_z:.1f} mm above the bed "
            f"(x {p[0]:.0f}, y {p[1]:.0f}): nothing is printed under it yet",
            value=round(float(p[2] - ctx.bed_z), 2), area=max(area, 10.0),
            faces=_faces(ctx, touching),
            hint="lay the part another way (Make support-free finds one), extend it down "
                 "to something below, or turn supports on for it"))
    if ctx.profile.support_free:
        for f in out:
            if f.severity == "warning":
                f.severity = "error"
    return out


@check("cavity")
def _cavity(ctx: Ctx) -> list[Finding]:
    """A sealed hollow inside a solid. Almost always a mistake: a cut that went the
    wrong way, or a tool that didn't reach the surface."""
    from ..lib.magnets import match_captive

    out = []
    for comp in ctx.mesh.split(only_watertight=False):
        if comp.is_watertight and comp.volume < -1e-6:
            insert = match_captive(comp.extents, ctx.profile)
            if insert:
                top = float(comp.bounds[1][2]) - ctx.bed_z
                pause = _pause_height(top, ctx.profile)
                out.append(Finding(
                    "captive_insert", "info", ctx.body.name,
                    f"sealed pocket for a {insert}: the print pauses at {pause:.2f} mm so "
                    "you can drop it in (pause written into the 3MF)",
                    value=round(pause, 3),
                    hint="press it fully down before resuming; the next layers seal it in"))
                continue
            c = comp.centroid
            out.append(Finding(
                "cavity", "warning", ctx.body.name,
                f"sealed internal cavity of {-comp.volume:.1f} mm^3 around "
                f"({c[0]:.1f}, {c[1]:.1f}, {c[2]:.1f})",
                value=float(-comp.volume),
                hint="a cut didn't reach the surface. Check the cut tool's position and "
                     "direction; a polygon listed clockwise extrudes downward "
                     "(use extrude(..., dir=(0, 0, 1)))"))
    return out


def _pause_height(cavity_top: float, prof) -> float:
    """The layer at which to pause: before printing the first layer that covers the
    pocket. Slicers attach a pause to a layer's top height and run it before that layer."""
    lh = prof.layer_height
    n = math.floor(cavity_top / lh + 1e-6)  # layers fully below the ceiling
    return round((n + 1) * lh, 4)


@check("build_volume")
def _build_volume(ctx: Ctx) -> list[Finding]:
    size = ctx.mesh.extents
    vol = np.array(ctx.profile.printer.build_volume, dtype=float)
    fits_xy = all(a <= b for a, b in zip(sorted(size[:2]), sorted(vol[:2])))
    if fits_xy and size[2] <= vol[2]:
        return []
    return [Finding(
        "build_volume", "error", ctx.body.name,
        f"{size[0]:.0f} x {size[1]:.0f} x {size[2]:.0f} mm doesn't fit the "
        f"{ctx.profile.printer.name} ({vol[0]:.0f} x {vol[1]:.0f} x {vol[2]:.0f} mm)",
        value=float(max(size)), limit=float(max(vol)),
        hint="scale it down, reorient it, or split it into pieces")]


def _supported_by_neighbours(ctx: Ctx, centers: np.ndarray) -> np.ndarray:
    """True where another body of the same object sits directly underneath."""
    if ctx.neighbours is None or len(centers) == 0:
        return np.zeros(len(centers), bool)
    down = np.tile([0.0, 0.0, -1.0], (len(centers), 1))
    locs, idx, _ = ctx.neighbours.ray.intersects_location(centers + [0, 0, 0.02], down,
                                                          multiple_hits=False)
    ok = np.zeros(len(centers), bool)
    if len(idx):
        dist = centers[idx, 2] - locs[:, 2]
        ok[idx[dist < 0.15]] = True
    return ok


@check("overhang")
def _overhang(ctx: Ctx) -> list[Finding]:
    tm, prof = ctx.mesh, ctx.profile
    n = tm.face_normals
    tri_z = tm.triangles[:, :, 2]
    on_bed = np.all(np.abs(tri_z - ctx.bed_z) < 0.05, axis=1)
    # Overhang angle from vertical: 0 = vertical wall, 90 = flat ceiling.
    ang = np.degrees(np.arcsin(np.clip(-n[:, 2], -1, 1)))
    bad = (ang > prof.material.max_overhang_deg + 0.5) & ~on_bed
    if bad.any():
        idx = np.where(bad)[0]
        bad[idx[_supported_by_neighbours(ctx, tm.triangles_center[idx])]] = False
    if not bad.any():
        return []
    out = []
    areas = tm.area_faces
    for fid in _faces(ctx, bad):
        sel = bad & (ctx.face_ids == fid)
        area = float(areas[sel].sum())
        if area < 0.5:
            continue
        if area < 3.0:  # a sliver (e.g. where tapered corners meet): the slicer bridges it
            out.append(Finding("overhang", "info", ctx.body.name,
                               f"tiny {area:.1f} mm^2 overhang; prints fine",
                               value=float(ang[sel].max()), faces=[fid]))
            continue
        worst = float(ang[sel].max())
        if float(ang[sel].min()) > 89:  # a truly flat ceiling (not just the flat strip
            # at the top of a tessellated cylinder): a bridge only if held at both ends
            span, axis = _short_span(tm, sel, with_axis=True)
            bridged, longest = _bridged(tm, sel, prof.material.max_bridge_mm, span)
            if bridged:
                out.append(Finding(
                    "overhang", "info", ctx.body.name,
                    f"flat ceiling bridged (longest bridge {longest:.1f} mm)",
                    value=longest, limit=prof.material.max_bridge_mm, faces=[fid]))
                continue
            reach = _reach(tm, sel)  # how far it sticks out unsupported
        else:
            reach = _reach(tm, sel)
        if reach <= 3:
            out.append(Finding(
                "overhang", "info", ctx.body.name,
                f"small overhang ({worst:.0f} deg, reaching {reach:.1f} mm) usually prints "
                "without support", value=worst, limit=prof.material.max_overhang_deg,
                faces=[fid],
                hint="a 45 deg chamfer instead of a fillet on bottom edges avoids it; "
                     "for horizontal holes use a teardrop"))
        else:
            strict = prof.support_free
            out.append(Finding(
                "overhang", "error" if strict else "warning", ctx.body.name,
                f"{area:.0f} mm^2 overhangs up to {worst:.0f} deg (limit "
                f"{prof.material.max_overhang_deg:.0f} deg), reaching {reach:.1f} mm; "
                "needs support" + (" (support-free mode is on)" if strict else ""),
                value=worst, limit=prof.material.max_overhang_deg, faces=[fid], area=area,
                hint="make_support_free reorients the part and adds teardrops / 45 deg "
                     "gussets; or enable supports in the slicer"))
    return out


def _reach(tm: trimesh.Trimesh, sel: np.ndarray) -> float:
    """How far an overhanging region sticks out: its projected area over half its
    outline length (a strip's width; half the side of a square ceiling)."""
    a_xy = float((tm.area_faces[sel] * np.abs(tm.face_normals[sel][:, 2])).sum())
    e = np.sort(tm.faces[sel][:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
    uniq, counts = np.unique(e, axis=0, return_counts=True)
    boundary = uniq[counts == 1]
    length = float(np.linalg.norm(tm.vertices[boundary[:, 0]] - tm.vertices[boundary[:, 1]],
                                  axis=1).sum())
    return 2 * a_xy / length if length > 0 else 0.0


def _short_span(tm: trimesh.Trimesh, sel: np.ndarray, with_axis: bool = False):
    """Smallest width of the selected triangles' XY footprint (and that direction)."""
    pts = tm.triangles[sel].reshape(-1, 3)[:, :2]
    if len(pts) < 3:
        return (0.0, np.array([1.0, 0.0])) if with_axis else 0.0
    pts = pts - pts.mean(0)
    best, axis = math.inf, np.array([1.0, 0.0])
    for a in np.radians(np.arange(0, 180, 5)):
        d = np.array([math.cos(a), math.sin(a)])
        w = float(np.ptp(pts @ d))
        if w < best:
            best, axis = w, d
    return (best, axis) if with_axis else best


def _held_boundary(tm: trimesh.Trimesh, sel: np.ndarray) -> np.ndarray:
    """Points (every ~1 mm) along the edges of a flat ceiling that have material just
    past and below them, i.e. where a bridge can be anchored."""
    faces = tm.faces[sel]
    e = np.sort(faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
    owner = np.repeat(np.arange(len(faces)), 3)
    uniq, idx, counts = np.unique(e, axis=0, return_index=True, return_counts=True)
    boundary, owners = uniq[counts == 1], owner[idx[counts == 1]]
    if len(boundary) == 0:
        return np.zeros((0, 3))
    a, b = tm.vertices[boundary[:, 0]], tm.vertices[boundary[:, 1]]
    mid = (a + b) / 2
    centroid = tm.vertices[faces[owners]].mean(axis=1)
    edge_dir = (b - a)[:, :2]
    out = np.stack([edge_dir[:, 1], -edge_dir[:, 0]], 1)
    out /= np.linalg.norm(out, axis=1, keepdims=True) + 1e-12
    flip = ((mid[:, :2] - centroid[:, :2]) * out).sum(1) < 0
    out[flip] *= -1
    # Just past the edge and a little below: catches walls going straight down and walls
    # that slope away at 45 deg (like Gridfinity feet), but not air.
    probes = mid.copy()
    probes[:, :2] += out * 0.2
    probes[:, 2] -= 0.1
    held = tm.contains(probes)
    pts = []
    for p0, p1 in zip(a[held], b[held]):
        n = max(int(np.linalg.norm(p1 - p0) / 1.0), 1)
        pts.append(p0 + (p1 - p0) * (np.arange(n + 1)[:, None] / n))
    return np.concatenate(pts) if pts else np.zeros((0, 3))


def _bridged(tm: trimesh.Trimesh, sel: np.ndarray, max_bridge: float,
             fallback_span: float) -> tuple[bool, float]:
    """Does every part of this flat ceiling have support on opposite sides within a
    bridgeable distance? Returns (bridged, longest bridge needed in mm)."""
    from scipy.spatial import cKDTree

    held = _held_boundary(tm, sel)
    if len(held) < 2:
        return False, fallback_span
    sub = trimesh.Trimesh(tm.vertices, tm.faces[sel], process=False)
    n = int(min(400, max(50, sub.area / 4)))
    samples, _ = trimesh.sample.sample_surface_even(sub, n, seed=0) if sub.area > 0 else (
        np.zeros((0, 3)), None)
    if len(samples) == 0:
        return False, fallback_span
    tree = cKDTree(held[:, :2])
    ok, worst = 0, 0.0
    k = min(80, len(held))
    for p in samples[:, :2]:
        d, idx = tree.query(p, k=k, distance_upper_bound=max_bridge)
        idx = idx[np.isfinite(d)]
        if len(idx) < 2:
            worst = max(worst, max_bridge * 2)
            continue
        q = held[idx, :2]
        # A bridge needs a straight line between two anchor points that passes under p.
        a, b = q[:, None, :], q[None, :, :]
        ab = b - a
        t = np.clip(((p - a) * ab).sum(-1) / ((ab * ab).sum(-1) + 1e-9), 0, 1)
        dist = np.linalg.norm(a + ab * t[..., None] - p, axis=-1)
        length = np.linalg.norm(ab, axis=-1)
        good = (dist <= 0.75) & (length <= max_bridge) & (length > 0.2)
        if good.any():
            ok += 1
            worst = max(worst, float(length[good].min()))
        else:
            worst = max(worst, max_bridge * 2)
    return ok >= 0.97 * len(samples), round(float(worst), 1)


RELIEF_HEIGHT = 2.0     # thin walls no taller than this are decoration, not structure


@check("wall_thickness")
def _wall_thickness(ctx: Ctx) -> list[Finding]:
    """Cast a ray inward from each surface point; the distance to the far side is the
    local thickness. Thin *vertical* walls are limited by the nozzle (perimeters); thin
    *horizontal* layers by the layer height."""
    tm, prof = ctx.mesh, ctx.profile
    if len(tm.faces) == 0:
        return []
    idx = np.arange(len(tm.faces))
    if len(idx) > 20000:
        p = tm.area_faces / tm.area_faces.sum()
        idx = np.random.default_rng(0).choice(idx, 20000, replace=False, p=p)
    origins = tm.triangles_center[idx]
    dirs = -tm.face_normals[idx]
    locs, ray_i, tri_i = tm.ray.intersects_location(origins + dirs * 1e-3, dirs,
                                                    multiple_hits=False)
    thick = np.full(len(idx), np.inf)
    # Only count a hit on a roughly parallel opposite wall. Near sharp crests (thread tips,
    # letter corners) a ray exits through the neighbouring flank after a tiny distance,
    # which is a wedge, not a thin wall.
    opposite = (tm.face_normals[idx[ray_i]] * tm.face_normals[tri_i]).sum(1) < -0.85
    thick[ray_i[opposite]] = np.linalg.norm(locs[opposite] - origins[ray_i[opposite]], axis=1)
    vertical_ray = np.abs(dirs[:, 2]) > 0.7  # measuring a horizontal layer's thickness

    lh = prof.layer_height
    out = []
    for horiz in (False, True):
        sel = vertical_ray if horiz else ~vertical_ray
        if horiz:
            classes = ((lh, "error", "thinner than one layer, so it won't print",
                        f"make it at least {lh:.2f} mm (one layer)"),
                       (2 * lh, "info", "only one layer thick, so it will be fragile",
                        f"{2 * lh:.2f} mm or more gives at least two layers"))
        else:
            classes = ((prof.min_feature, "error", "too thin to print at all",
                        f"make it at least {prof.min_feature:.2f} mm (one line width)"),
                       (prof.min_wall, "warning",
                        "thinner than two perimeters, so it will be weak",
                        f"make walls at least {prof.min_wall:.2f} mm for a "
                        f"{prof.nozzle} mm nozzle"))
        for limit, sev, what, hint in classes:
            thin = sel & (thick < limit - 1e-3)
            if not thin.any():
                continue
            mask = np.zeros(len(tm.faces), bool)
            mask[idx[thin]] = True
            if tm.area_faces[mask].sum() < 1.0:  # slivers right at edges
                continue
            kind = "layers" if horiz else "walls"
            frac = float(tm.area_faces[mask].sum() / tm.area)
            zs = tm.vertices[tm.faces[mask]][:, :, 2]
            if (not horiz and sev == "warning"
                    and float(zs.max() - zs.min()) <= RELIEF_HEIGHT):
                # Low relief (raised lettering, icons on a plate): narrow strokes print as
                # single lines and look fine; "weak" doesn't matter for decoration.
                out.append(Finding(
                    "wall_thickness", "info", ctx.body.name,
                    f"raised details down to {float(thick[thin].min()):.2f} mm are thinner "
                    "than two perimeters: they print as single lines, fine for lettering and "
                    "decoration but not for strength",
                    value=float(thick[thin].min()), limit=limit, faces=_faces(ctx, mask),
                    hint=hint))
                break
            if frac < 0.03:  # small details (thread run-outs, fine lettering): the
                # slicer just drops them, the part still prints
                sev = {"error": "warning", "warning": "info"}.get(sev, sev)
                if frac < 0.003:  # a sliver (a thread run-out edge): just a note
                    sev = "info"
                kind = "small details"
                what = "too fine to print; the slicer will drop or simplify them"
            out.append(Finding(
                "wall_thickness", sev, ctx.body.name,
                f"{kind} down to {float(thick[thin].min()):.2f} mm are {what}",
                value=float(thick[thin].min()), limit=limit, faces=_faces(ctx, mask),
                hint=hint))
            break
    return out


@check("fused_gaps")
def _fused_gaps(ctx: Ctx) -> list[Finding]:
    """Print-in-place parts (several solids in one body) must keep a printable gap, or
    they fuse into one lump."""
    if not ctx.body.is_brep:
        return []
    solids = ctx.body.shape.solids()
    if len(solids) < 2 or len(solids) > 40:
        return []
    if ctx.neighbours is not None:
        # Letters inlaid in, or standing on, another body are held by it, however close
        # they are to each other.
        solids = [s for s in solids if not _set_in(s, ctx.neighbours)]
        if len(solids) < 2:
            return []
    want = ctx.profile.fit("print_in_place")
    ms = _solid_manifolds(solids)
    worst = _least_gap([(a, b) for i, a in enumerate(ms) for b in ms[i + 1:]], want)
    if worst < 0.05:
        # Almost touching: nearly always meant to be one piece (a knob placed 0.01 mm off
        # a wall on the garage). It prints as a loose or half-stuck bit.
        return [Finding("fused_gaps", "error", ctx.body.name,
                        f"a separate piece floats {worst:.2f} mm from the rest of the part, so "
                        "it will print loose or half-stuck",
                        value=worst, limit=0.15,
                        hint="if it should be attached, overlap it into the part (0.5 mm is "
                             f"plenty); if it should move, leave a {want:.2f} mm gap")]
    return _gap_finding(ctx.body.name, "moving parts are", worst, want)


def _gap_finding(body: str, what: str, gap: float, want: float) -> list[Finding]:
    fuse = 0.15  # below this, extrusion squish bridges the gap
    if gap < fuse:
        return [Finding("fused_gaps", "error", body,
                        f"{what} only {gap:.2f} mm apart and will fuse together",
                        value=gap, limit=fuse,
                        hint=f"use a gap of at least {want:.2f} mm (fit('print_in_place'))")]
    if gap < want * 0.8:
        return [Finding("fused_gaps", "warning", body,
                        f"{what} {gap:.2f} mm apart; they may stick",
                        value=gap, limit=want,
                        hint=f"{want:.2f} mm (fit('print_in_place')) frees reliably on this "
                             "printer and material")]
    return []


def _solid_manifolds(solids) -> list[m3.Manifold]:
    """Fine meshes: gaps of 0.1 mm must be measured, not guessed."""
    from build123d import Part

    out = []
    for s in solids:
        try:
            out.append(_manifold(print_mesh_with_ids(Body(Part(s.wrapped)), "export")[0]))
        except ValueError:
            continue
    return out


def _least_gap(pairs, want: float) -> float:
    """The smallest gap in any pair, or `want` if they're all at least that far apart."""
    worst = want
    for a, b in pairs:
        ba, bb = np.array(a.bounding_box()), np.array(b.bounding_box())
        if (ba[:3] - bb[3:] > worst).any() or (bb[:3] - ba[3:] > worst).any():
            continue
        worst = min(worst, float(a.min_gap(b, worst)))
    return round(worst, 3)


def _gaps_between_bodies(scene: Scene, groups: dict[str, list[Body]], prof: Profile) -> list[Finding]:
    """The same for bodies of one object (a gear set in three colours). Bodies that touch are
    meant to be joined; ones that nearly touch are either moving parts or a mistake."""
    want = prof.fit("print_in_place")
    out = []
    for bodies in groups.values():
        breps = [b for b in bodies if b.is_brep]
        if not 2 <= len(breps) <= 12:
            continue
        boxes = []
        for b in breps:
            bb = b.shape.bounding_box()
            boxes.append((np.array([*bb.min]), np.array([*bb.max])))
        cache: dict[int, list[m3.Manifold]] = {}
        for i in range(len(breps)):
            for j in range(i + 1, len(breps)):
                if (boxes[i][0] - boxes[j][1] > want).any() or (boxes[j][0] - boxes[i][1] > want).any():
                    continue
                for k in (i, j):
                    if k not in cache:
                        sol = breps[k].shape.solids()
                        cache[k] = _solid_manifolds(sol) if len(sol) <= 40 else []
                gaps = [_least_gap([(a, b)], want) for a in cache[i] for b in cache[j]]
                # touching anywhere = joined there (an inlay, a label on a plate)
                if not gaps or min(gaps) < 0.02:
                    continue
                out += _gap_finding(breps[i].name, f"it and '{breps[j].name}' are", min(gaps), want)
    return out


def _set_in(solid, neighbours: trimesh.Trimesh) -> bool:
    """Is this solid held by another body: an inlay (most of its corners meet the
    surrounding body exactly) or raised work standing on it (its whole underside lies on
    the other body's surface, like letters on a medallion of another colour)?"""
    from scipy.spatial import cKDTree

    pts = np.array([[v.X, v.Y, v.Z] for v in solid.vertices()])
    if not len(pts):
        return False
    d, _ = cKDTree(neighbours.vertices).query(pts)
    if float((d < 0.02).mean()) >= 0.5:
        return True
    # A big flat face has few mesh vertices, so test the surface, not its corners.
    _, dist, _ = neighbours.nearest.on_surface(pts)
    return float((dist < 0.02).mean()) >= 0.25


PILLAR_W = 8.0          # wider than this and it's a block, not a pillar


@check("pillar")
def _pillars(ctx: Ctx) -> list[Finding]:
    """Thin freestanding columns. Each layer pushes on them, so past about ten times their
    width they wobble, print rough, and get knocked over by the nozzle. Found layer by layer:
    a small patch that sits on a small patch, up and up, joined to nothing."""
    lo, hi = ctx.mesh.bounds
    height = float(hi[2] - lo[2])
    if height < 15:
        return []
    try:
        mf = _manifold(ctx.mesh)
    except Exception:
        return []
    dz = max(1.0, height / 120)
    open_: list[dict] = []
    done: list[dict] = []
    for k in range(int(height / dz)):
        z = float(lo[2]) + (k + 0.5) * dz
        small = []
        for c in mf.slice(z).decompose():
            x0, y0, x1, y1 = c.bounds()
            if max(x1 - x0, y1 - y0) <= PILLAR_W:
                # how wide it is at its narrowest, whichever way it points (a thin tube's
                # wall doesn't count as narrow: it braces itself)
                pts = np.concatenate([np.asarray(p) for p in c.hull().to_polygons()])
                a = np.radians(np.arange(0, 180, 15))
                w = float(np.ptp(pts @ np.stack([np.cos(a), np.sin(a)]), axis=0).min())
                small.append(((x0 + x1) / 2, (y0 + y1) / 2, w))
        still = []
        for x, y, w in small:
            under = next((p for p in open_ if math.hypot(p["x"] - x, p["y"] - y) <
                          max(0.5 * w, 1.2 * dz)), None)
            if under:
                open_.remove(under)
                still.append({**under, "x": x, "y": y, "w": min(under["w"], w), "z1": z})
            else:
                still.append({"x": x, "y": y, "w": w, "z0": z, "z1": z})
        done += open_
        open_ = still
    done += open_
    bad = [(p, p["z1"] - p["z0"] + dz) for p in done]
    bad = sorted(((p, h) for p, h in bad if p["w"] > ctx.profile.min_feature and h > 10 * p["w"]),
                 key=lambda t: -t[1] / t[0]["w"])
    if not bad:
        return []
    p, h = bad[0]
    many = f" ({len(bad)} like it)" if len(bad) > 1 else ""
    return [Finding(
        "pillar", "warning" if h > 15 * p["w"] else "info", ctx.body.name,
        f"a thin pillar {p['w']:.1f} mm wide stands {h:.0f} mm tall on its own at x {p['x']:.0f}, "
        f"y {p['y']:.0f}{many}: it wobbles as it prints and can be knocked over",
        value=round(h / p["w"], 1), limit=10.0,
        hint=f"make it {h / 10:.0f} mm or wider, widen its foot, tie it to something with a rib, "
             "or print it lying down as a separate piece")]


def _trapped_supports(body: Body, tm: trimesh.Trimesh, ids: np.ndarray,
                      needing: list[Finding]) -> list[Finding]:
    """Supports that could never be taken out: the overhang they'd hold up looks into a space
    with no straight way out."""
    faces = {i for f in needing for i in f.faces}
    sel = np.isin(ids, list(faces)) & (tm.face_normals[:, 2] < -0.5)
    if not sel.any():
        return []
    idx = np.flatnonzero(sel)
    total = float(tm.area_faces[idx].sum())
    # evenly spread points under the overhang, the same ones every time
    rng = np.random.default_rng(1)
    tri = rng.choice(idx, size=40, p=tm.area_faces[idx] / total)
    u = rng.random((40, 2))
    u = np.where(u.sum(1, keepdims=True) > 1, 1 - u, u)
    t = tm.triangles[tri]
    pts = t[:, 0] + u[:, :1] * (t[:, 1] - t[:, 0]) + u[:, 1:] * (t[:, 2] - t[:, 0])
    pts = pts + tm.face_normals[tri] * 1.0
    # level, slightly down, steeply down, straight down (the part is off the bed by then)
    az = np.radians(np.arange(0, 360, 15))
    dirs = np.array([(math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), -math.sin(e))
                     for a in az for e in np.radians((2, 20, 50))] + [(0.0, 0.0, -1.0)])
    o, d = np.repeat(pts, len(dirs), 0), np.tile(dirs, (len(pts), 1))
    blocked = tm.ray.intersects_any(o, d).reshape(len(pts), len(dirs)).all(axis=1)
    area = float(blocked.mean()) * total
    if area < 10 or area < 0.3 * total:
        return []
    return [Finding("trapped_support", "warning", body.name,
                    f"supports under {area:.0f} mm^2 would be sealed in: there's no straight way "
                    "to reach in and pull them out", value=round(area, 1), faces=sorted(faces),
                    hint="slope the ceiling at 45 degrees so it needs none, open a side, or split "
                         "the part there (split_part) and join the pieces")]


def _bed_contact(name: str, tm: trimesh.Trimesh, bed_z: float) -> list[Finding]:
    n = tm.face_normals
    tri_z = tm.triangles[:, :, 2]
    flat = (n[:, 2] < -0.999) & np.all(np.abs(tri_z - bed_z) < 0.05, axis=1)
    contact = float(tm.area_faces[flat].sum())
    footprint = float(np.prod(tm.extents[:2]))
    height = float(tm.extents[2])
    if contact < 1.0:
        return [Finding("bed_contact", "warning", name,
                        "nothing flat touches the bed, so the first layer has nothing to "
                        "stick to", value=contact,
                        hint="add a flat base or rotate so a flat face is down")]
    # Standing on a few small spots: each one has to hold on by itself
    if height > 15:
        try:
            spots = [c.area() for c in _manifold(tm).slice(bed_z + 0.1).decompose()]
        except Exception:
            spots = []
        tiny = [a for a in spots if a < 12]
        if len(spots) > 1 and len(tiny) > len(spots) / 2:
            return [Finding("bed_contact", "info", name,
                            f"it starts on {len(spots)} separate spots, the smallest only "
                            f"{min(tiny):.0f} mm^2; small spots come loose",
                            value=round(min(tiny), 1), limit=12.0,
                            hint="LayerCAD adds a 5 mm brim to the 3MF (set PrintSettings(brim=0) "
                                 "to turn it off); wider feet or another side down is better")]
    # Tall relative to what holds it down (a narrow tower, or a wide part on a small foot)
    if height > 4 * math.sqrt(contact) or (height > 3 * math.sqrt(contact)
                                           and contact < 0.15 * footprint):
        return [Finding("bed_contact", "info", name,
                        f"tall part on a small base ({contact:.0f} mm^2); it may tip or let go",
                        value=contact, hint="LayerCAD adds a 5 mm brim to the 3MF (set "
                        "PrintSettings(brim=0) to turn it off), or widen the base")]
    return []


def _overlaps(scene: Scene, meshes: dict[str, trimesh.Trimesh]) -> list[Finding]:
    out = []
    mf = {}
    for b in scene.bodies:
        if b.role != "part":
            continue
        try:
            mf[b.name] = _manifold(meshes[b.name])
        except Exception:
            continue
    names = list(mf)
    obj = {b.name: b.object_name for b in scene.bodies}
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            if obj[names[i]] != obj[names[j]]:  # separate objects get their own plate spots
                continue
            v = (mf[names[i]] ^ mf[names[j]]).volume()
            if v > 0.01:
                out.append(Finding(
                    "overlap", "warning", names[i],
                    f"overlaps '{names[j]}' by {v:.1f} mm^3; the slicer prints the shared "
                    "volume in only one colour", value=v,
                    hint="subtract one body from the other so they meet exactly"))
    return out


def assembly_collisions(scene: Scene) -> list[Finding]:
    """Separate pieces (different objects) that overlap where the model puts them, i.e.
    parts that collide when assembled. Run on the scene as designed, not as printed.
    (Found by hand on the two-story garage: the ramp pressed into window frames.)"""
    from ..scene import print_mesh

    groups: dict[str, list] = {}
    for b in scene.bodies:
        if b.role == "part":
            groups.setdefault(b.object_name, []).append(b)
    if len(groups) < 2:
        return []
    mf, box = {}, {}
    for g, bodies in groups.items():
        try:
            meshes = [print_mesh(b, "preview") for b in bodies]
            mf[g] = _manifold(trimesh.util.concatenate(meshes))
            box[g] = (np.min([m.bounds[0] for m in meshes], 0), np.max([m.bounds[1] for m in meshes], 0))
        except Exception:
            continue
    out = []
    names = list(mf)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            if (box[a][1] <= box[b][0]).any() or (box[b][1] <= box[a][0]).any():
                continue
            v = (mf[a] ^ mf[b]).volume()
            if v > 0.5:
                out.append(Finding(
                    "assembly", "warning", a,
                    f"collides with '{b}' where the model puts them ({v:.1f} mm^3 overlap): "
                    "they won't fit together", value=v,
                    hint="move or trim one piece; for a laid-out design this means two "
                         "pieces sit on top of each other"))
    return out


def _turn(origin, direction, deg: float) -> list[list[float]]:
    """3x4 matrix: rotate `deg` (right-hand rule) about the axis through origin along direction."""
    k = np.asarray(direction, float)
    a = math.radians(deg)
    kx = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    r = np.eye(3) + math.sin(a) * kx + (1 - math.cos(a)) * kx @ kx
    o = np.asarray(origin, float)
    return np.hstack([r, (o - r @ o)[:, None]]).tolist()


def swing_collisions(scene: Scene, tol: float = 0.01) -> list[Finding]:
    """Hinged bodies (Body(swing=Swing(...))) that run into another body as they open.
    Each one is turned through its range every `step` degrees in the assembled scene and
    intersected with every other part where it stands. (Found by hand on the garage: the
    upper back doors hit the ramp's side rails between 10 and 70 degrees.)"""
    from ..scene import print_mesh

    movers = [b for b in scene.bodies if b.role == "part" and b.swing is not None]
    if not movers:
        return []
    mf, box = {}, {}
    for b in scene.bodies:
        if b.role != "part":
            continue
        try:
            mf[b.name] = _manifold(print_mesh(b, "preview"))
            bb = mf[b.name].bounding_box()
            box[b.name] = (np.array(bb[:3]), np.array(bb[3:]))
        except Exception:
            continue
    out = []
    for body in movers:
        if body.name not in mf:
            continue
        sw = body.swing
        rest: dict[str, float] = {}   # overlap where modelled belongs to overlap/assembly
        hits: dict[str, list[tuple[float, float]]] = {}
        for a in sw.angles():
            moved = mf[body.name].transform(_turn(sw.origin, sw.direction, a))
            bb = moved.bounding_box()
            lo, hi = np.array(bb[:3]), np.array(bb[3:])
            for other, m in mf.items():
                if other == body.name:
                    continue
                olo, ohi = box[other]
                if (hi <= olo).any() or (ohi <= lo).any():
                    continue
                if other not in rest:
                    rest[other] = (mf[body.name] ^ m).volume()
                v = (moved ^ m).volume() - rest[other]
                if v > tol:
                    hits.setdefault(other, []).append((a, v))
        if not hits:
            continue
        bad = sorted({a for hs in hits.values() for a, _ in hs})
        tried = sw.angles()
        up = [a for a in tried if a > 0]
        down = [a for a in tried if a < 0][::-1]
        free_hi = next((up[i - 1] if i else 0.0 for i, a in enumerate(up) if a in bad),
                       sw.range[1])
        free_lo = next((down[i - 1] if i else 0.0 for i, a in enumerate(down) if a in bad),
                       sw.range[0])
        for other, hs in hits.items():
            angs = [a for a, _ in hs]
            worst_a, worst_v = max(hs, key=lambda h: h[1])
            span = (f"at {angs[0]:g} deg" if len(angs) == 1 else
                    f"between {min(angs):g} and {max(angs):g} deg")
            free = (f"it can only swing {free_lo:g} to {free_hi:g} deg of its "
                    f"{sw.range[0]:g} to {sw.range[1]:g} deg range")
            limit = f", or limit its range to ({free_lo:g}, {free_hi:g})"
            if free_lo == free_hi == 0:
                free = f"it can barely move (blocked within {sw.step:g} deg)"
                limit = ""
            out.append(Finding(
                "swing", "warning", body.name,
                f"hits '{other}' as it swings, {span} (worst {worst_v:.1f} mm^3 at "
                f"{worst_a:g} deg); {free}",
                value=round(worst_a, 1), limit=round(free_hi if worst_a > 0 else free_lo, 1),
                hint=f"trim '{other}' where '{body.name}' passes, or move/raise the part (or "
                     f"its hinge) so it clears{limit}"))
    return out


def run_checks(scene: Scene, profile: Profile, only: list[str] | None = None) -> Report:
    findings: list[Finding] = []
    meshes: dict[str, trimesh.Trimesh] = {}
    ids: dict[str, np.ndarray] = {}
    for body in scene.bodies:
        meshes[body.name], ids[body.name] = print_mesh_with_ids(body, "preview")

    groups: dict[str, list[Body]] = {}
    for body in scene.bodies:
        if body.role == "part":
            groups.setdefault(body.object_name, []).append(body)

    for gname, bodies in groups.items():
        group_mesh = trimesh.util.concatenate([meshes[b.name] for b in bodies])
        bed_z = float(group_mesh.bounds[0][2])
        for body in bodies:
            others = [meshes[b.name] for b in bodies if b is not body]
            ctx = Ctx(body=body, mesh=meshes[body.name], face_ids=ids[body.name],
                      profile=profile, bed_z=bed_z,
                      neighbours=trimesh.util.concatenate(others) if others else None)
            for name, fn in CHECKS.items():
                if not only or name in only:
                    findings.extend(fn(ctx))
        if not only or "bed_contact" in only:
            label = bodies[0].name if len(bodies) == 1 else gname
            findings.extend(_bed_contact(label, group_mesh, bed_z))
    if not only or "fused_gaps" in only:
        findings.extend(_gaps_between_bodies(scene, groups, profile))
    if not only or "trapped_support" in only:
        for body in scene.bodies:
            needing = [f for f in findings if f.check == "overhang" and f.body == body.name
                       and f.severity != "info"]
            if needing and body.is_brep:
                findings.extend(_trapped_supports(body, meshes[body.name], ids[body.name], needing))
    if not only or "overlap" in only:
        findings.extend(_overlaps(scene, meshes))
    if not only or "layer_strength" in only:
        for g, v in getattr(scene, "load_printed", {}).items():
            if g in groups and abs(float(v[2])) > 0.7:
                findings.append(Finding(
                    "layer_strength", "warning", groups[g][0].name,
                    "the main load pulls the layers apart (printed parts are several times "
                    "weaker across their layers than along them)",
                    value=round(abs(float(v[2])), 2),
                    hint="lay it so the load runs along the layers: make_support_free "
                         "takes the load into account, or set print_orientation"))
    findings = _merge_inserts(_merge_small_overhangs(findings))
    order = {s: i for i, s in enumerate(SEVERITIES)}
    findings.sort(key=lambda f: order[f.severity])
    return Report(findings=findings, profile=profile.describe())


def _merge_inserts(findings: list[Finding]) -> list[Finding]:
    """'2 x magnet 8x2' instead of one line per pocket."""
    keep, groups = [], {}
    for f in findings:
        if f.check == "captive_insert":
            groups.setdefault((f.body, f.message), []).append(f)
        else:
            keep.append(f)
    for (body, msg), fs in groups.items():
        f = fs[0]
        if len(fs) > 1:
            f = Finding(f.check, f.severity, body,
                        msg.replace("sealed pocket for a", f"{len(fs)} sealed pockets, each for a"),
                        value=f.value, hint=f.hint)
        keep.append(f)
    return keep


def _merge_small_overhangs(findings: list[Finding]) -> list[Finding]:
    """One line per body for harmless overhangs, so real problems stand out."""
    keep, small = [], {}
    for f in findings:
        if f.check == "overhang" and f.severity == "info":
            small.setdefault(f.body, []).append(f)
        else:
            keep.append(f)
    for body, fs in small.items():
        if len(fs) == 1:
            keep.append(fs[0])
            continue
        faces = sorted({x for f in fs for x in f.faces})
        keep.append(Finding("overhang", "info", body,
                            f"{len(fs)} small overhangs and short bridges; these usually print "
                            "without support", faces=faces,
                            hint="hover to see them; chamfers and teardrops remove them"))
    return keep


ALL_CHECKS = [*CHECKS, "bed_contact", "overlap", "assembly", "swing"]

__all__ = ["ALL_CHECKS", "CHECKS", "Finding", "Report", "assembly_collisions", "run_checks",
           "swing_collisions"]
