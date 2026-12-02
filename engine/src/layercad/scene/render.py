"""Headless software renderer: PNG views of a scene so an AI can *see* what it built.

No GPU or window needed. Faces are shaded in each body's colour, B-rep edges are
drawn in dark lines, and an optional overlay paints faces flagged by print checks.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..api import Scene
from .tessellate import DisplayMesh, display_mesh, print_mesh

# name -> (direction the camera looks FROM, up vector)
VIEWS = {
    "iso": ((1.0, -1.0, 0.8), (0, 0, 1)),
    "front": ((0.0, -1.0, 0.0), (0, 0, 1)),
    "right": ((1.0, 0.0, 0.0), (0, 0, 1)),
    "top": ((0.0, 0.0, 1.0), (0, 1, 0)),
    "back": ((0.0, 1.0, 0.0), (0, 0, 1)),
    "left": ((-1.0, 0.0, 0.0), (0, 0, 1)),
    "bottom": ((0.0, 0.0, -1.0), (0, -1, 0)),
    "iso_back": ((-1.0, 1.0, 0.8), (0, 0, 1)),
}

# "section:x" cuts the model open across X through its middle ("section:x=12.5" elsewhere) and
# looks at the cut: axis -> (camera direction, up, which side of the plane is kept)
SECTIONS = {
    "x": ((1.0, 0.0, 0.0), (0, 0, 1), -1.0),
    "y": ((0.0, -1.0, 0.0), (0, 0, 1), 1.0),
    "z": ((0.0, 0.0, 1.0), (0, 1, 0), -1.0),
}
CUT = 0xFFFFFFFF      # the face id of a cut surface

BG = (245, 246, 248)
EDGE = (30, 32, 38)


def _hex(c: str) -> np.ndarray:
    return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)


def _camera(view_dir, up):
    f = -np.asarray(view_dir, dtype=np.float64)
    f /= np.linalg.norm(f)
    r = np.cross(f, up)
    if np.linalg.norm(r) < 1e-6:
        r = np.cross(f, (0, 1, 0))
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return np.stack([r, u, -f])  # rows: screen x, screen y, depth (towards viewer)


def parse_section(view: str) -> tuple[str, float | None] | None:
    """"section:x=12.5" -> ("x", 12.5); None if `view` isn't a section."""
    if not view.startswith("section"):
        return None
    axis, _, pos = view.partition(":")[2].lower().partition("=")
    try:
        if axis not in SECTIONS:
            raise ValueError
        return axis, float(pos) if pos else None
    except ValueError:
        raise ValueError(f"bad section '{view}'; write section:x, section:y or section:z, "
                         'optionally with a position in mm: "section:x=12.5"') from None


def _cut_mesh(body, mesh: DisplayMesh, shift, axis: str, pos: float) -> DisplayMesh | None:
    """The body with everything in front of the cut removed, the cut surface filled in."""
    from ..checks import _manifold

    i = "xyz".index(axis)
    keep = SECTIONS[axis][2]
    n = np.zeros(3)
    n[i] = keep
    tm = print_mesh(body, "preview").copy()
    tm.apply_translation(shift)
    try:
        half = _manifold(tm).trim_by_plane(n.tolist(), keep * pos).to_mesh()
    except ValueError:            # not a valid solid: show it uncut rather than not at all
        return mesh
    v, f = np.asarray(half.vert_properties)[:, :3], np.asarray(half.tri_verts).astype(np.uint32)
    if not len(f):
        return None
    cap = (np.abs(v[f][:, :, i] - pos) < 1e-3).all(axis=1)
    ids = np.where(cap, CUT, 0).astype(np.uint32)
    # outline: the edges a cut triangle shares with one that isn't cut
    e = np.sort(np.concatenate([f[cap][:, [0, 1]], f[cap][:, [1, 2]], f[cap][:, [2, 0]]]), axis=1)
    uniq, count = np.unique(e, axis=0, return_counts=True) if len(e) else (e, np.zeros(0))
    edges = [v[[a, b]] for a, b in uniq[count == 1]]
    for poly in mesh.edges:
        inside = keep * (poly[:, i] - pos) >= -1e-4
        edges += [poly[k:k + 2] for k in range(len(poly) - 1) if inside[k] and inside[k + 1]]
    return DisplayMesh(v.astype(np.float32), f, ids, edges)


def render_view(scene: Scene, view: str = "iso", size: int = 480,
                highlight: dict[str, set[int]] | None = None,
                meshes: dict | None = None, shifts: dict | None = None,
                dims: bool = True, tints: dict | None = None) -> Image.Image:
    """Render one view. `highlight` maps body name -> face indices to paint orange; `shifts`
    says how far `meshes` were moved from where the scene has them. Flat-on views get their
    overall sizes and hole diameters drawn in (`dims`). `tints` gives a body's triangles
    their own colours (body name -> (triangles, 3) array)."""
    section = parse_section(view)
    if section is None and view not in VIEWS:
        raise ValueError(f"unknown view '{view}'; choose from {list(VIEWS)}, or a cut: "
                         "section:x, section:y=10, section:z")
    R = _camera(*(SECTIONS[section[0]][:2] if section else VIEWS[view]))
    meshes = meshes or {b.name: display_mesh(b) for b in scene.bodies}
    shifts = shifts or {}
    bodies = [b for b in scene.bodies]
    title = view
    if section:
        axis, pos = section
        i = "xyz".index(axis)
        pts = np.concatenate([m.positions for m in meshes.values()])
        lo_, hi_ = float(pts[:, i].min()), float(pts[:, i].max())
        if pos is None:
            pos = (lo_ + hi_) / 2 + 1e-3        # a hair off centre: never along a seam
        if not lo_ < pos < hi_:
            raise ValueError(f"{view}: the model only reaches from {axis}={lo_:.1f} to {hi_:.1f}")
        cut = {b.name: _cut_mesh(b, meshes[b.name], shifts.get(b.name, np.zeros(3)), axis, pos)
               for b in bodies}
        bodies = [b for b in bodies if cut[b.name] is not None]
        meshes = {b.name: cut[b.name] for b in bodies}
        highlight = None                        # face ids don't survive the cut
        title = f"section {axis}={pos:.1f}"
    all_pts = np.concatenate([m.positions for m in meshes.values()])
    lo, hi = all_pts.min(0), all_pts.max(0)
    center = (lo + hi) / 2
    proj_all = (all_pts - center) @ R.T
    extent = max(np.abs(proj_all[:, :2]).max(), 1e-3)
    scale = size * 0.42 / extent

    zbuf = np.full((size, size), -np.inf, dtype=np.float32)
    img = np.empty((size, size, 3), dtype=np.float32)
    img[:] = BG
    light = np.array([0.35, 0.45, 0.82])
    light /= np.linalg.norm(light)

    def to_screen(p):
        q = (p - center) @ R.T
        return np.stack([size / 2 + q[:, 0] * scale, size / 2 - q[:, 1] * scale, q[:, 2]], 1)

    for body in bodies:
        m = meshes[body.name]
        base = _hex(body.color)
        hl = (highlight or {}).get(body.name, set())
        sp = to_screen(m.positions.astype(np.float64))
        tri = m.indices.astype(np.int64)
        world = m.positions[tri].astype(np.float64)
        n = np.cross(world[:, 1] - world[:, 0], world[:, 2] - world[:, 0])
        nl = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.where(nl == 0, 1, nl)
        nv = n @ R.T  # normals in view space
        shade = 0.35 + 0.65 * np.clip(np.abs(nv @ light), 0, 1)
        for t in range(len(tri)):
            a, b, c = sp[tri[t]]
            xmin = max(int(np.floor(min(a[0], b[0], c[0]))), 0)
            xmax = min(int(np.ceil(max(a[0], b[0], c[0]))), size - 1)
            ymin = max(int(np.floor(min(a[1], b[1], c[1]))), 0)
            ymax = min(int(np.ceil(max(a[1], b[1], c[1]))), size - 1)
            if xmin > xmax or ymin > ymax:
                continue
            den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(den) < 1e-12:
                continue
            xs, ys = np.meshgrid(np.arange(xmin, xmax + 1) + 0.5, np.arange(ymin, ymax + 1) + 0.5)
            w0 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / den
            w1 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / den
            w2 = 1 - w0 - w1
            inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not inside.any():
                continue
            z = w0 * a[2] + w1 * b[2] + w2 * c[2]
            sub = zbuf[ymin:ymax + 1, xmin:xmax + 1]
            win = inside & (z > sub)
            if not win.any():
                continue
            sub[win] = z[win]
            col = np.array([240, 140, 30], np.float32) if int(m.face_ids[t]) in hl else base
            if tints and body.name in tints:
                col = tints[body.name][t]
            if section and m.face_ids[t] == CUT:      # hatched, like a drawing
                stripe = ((xs + ys) % 9 < 1.6)[win]
                img[ymin:ymax + 1, xmin:xmax + 1][win] = np.where(
                    stripe[:, None], EDGE, 0.55 * base + 0.45 * 255)
                continue
            img[ymin:ymax + 1, xmin:xmax + 1][win] = col * shade[t]

        # Edges, depth-tested with a small bias so they sit on top of their faces.
        bias = 0.004 * extent * scale / scale
        for poly in m.edges:
            ps = to_screen(poly.astype(np.float64))
            for i in range(len(ps) - 1):
                p0, p1 = ps[i], ps[i + 1]
                steps = int(max(abs(p1[0] - p0[0]), abs(p1[1] - p0[1]), 1)) * 2
                tt = np.linspace(0, 1, steps + 1)
                pts = p0[None] + (p1 - p0)[None] * tt[:, None]
                xi, yi = pts[:, 0].astype(int), pts[:, 1].astype(int)
                ok = (xi >= 0) & (xi < size) & (yi >= 0) & (yi < size)
                xi, yi, zz = xi[ok], yi[ok], pts[ok, 2]
                vis = zz >= zbuf[yi, xi] - bias * 4
                img[yi[vis], xi[vis]] = EDGE

    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(out)
    d.text((8, 6), title, fill=(90, 90, 100), font=ImageFont.load_default())
    if dims and not view.startswith("iso"):
        _dimensions(d, to_screen(all_pts.astype(np.float64)), R, scale, size)
        if not section:
            _hole_labels(d, bodies, shifts, R, to_screen, zbuf)
    return out


INK = (20, 70, 160)


def _dimensions(d: ImageDraw.ImageDraw, scr: np.ndarray, R, scale: float, size: int) -> None:
    """Overall width and height, as on a drawing."""
    font = ImageFont.load_default()
    x0, x1 = float(scr[:, 0].min()), float(scr[:, 0].max())
    y0, y1 = float(scr[:, 1].min()), float(scr[:, 1].max())
    yb, xr = min(y1 + 12, size - 16), min(x1 + 10, size - 12)
    for a, b in (((x0, yb), (x1, yb)), ((xr, y0), (xr, y1))):
        d.line([a, b], fill=INK)
    for x in (x0, x1):
        d.line([(x, yb - 4), (x, yb + 4)], fill=INK)
    for y in (y0, y1):
        d.line([(xr - 4, y), (xr + 4, y)], fill=INK)
    d.text(((x0 + x1) / 2, yb + 2), f"{(x1 - x0) / scale:.1f}", fill=INK, font=font, anchor="ma")
    at, label = (min(xr, size - 18), (y0 + y1) / 2), f"{(y1 - y0) / scale:.1f}"
    d.rectangle(d.textbbox(at, label, font=font, anchor="mm"), fill=BG)
    d.text(at, label, fill=INK, font=font, anchor="mm")


def _hole_labels(d: ImageDraw.ImageDraw, bodies, shifts, R, to_screen, zbuf) -> None:
    """Diameters of the round holes seen end-on: one label per size ("4x d4.5")."""
    from ..evalgeom import holes

    groups: dict[float, list[np.ndarray]] = {}
    for b in bodies:
        if not b.is_brep or len(b.shape.faces()) > 400:
            continue
        for h in holes(b.shape):
            if abs(float(h.axis @ R[2])) < 0.999:
                continue
            ends = to_screen(np.array([h.origin + h.axis * v + shifts.get(b.name, 0)
                                       for v in h.span]))
            p = ends[ends[:, 2].argmax()]               # the end nearer the camera
            x, y = int(p[0]), int(p[1])
            if 0 <= x < len(zbuf) and 0 <= y < len(zbuf) and zbuf[y, x] <= p[2] + 0.1:
                groups.setdefault(round(h.d, 1), []).append(p)      # nothing in front of it
    font = ImageFont.load_default()
    used: list[float] = []
    for dia, at in sorted(groups.items())[:8]:
        spots = {(round(p[0]), round(p[1])) for p in at}
        x, y = max(spots, key=lambda p: (p[0], -p[1]))
        ty = y - 12
        while any(abs(ty - u) < 11 for u in used):      # labels never sit on each other
            ty -= 11
        used.append(ty)
        text = (f"{len(spots)}x " if len(spots) > 1 else "") + f"d{dia:g}"
        d.line([(x, y), (x + 10, ty + 5)], fill=INK)
        box = d.textbbox((x + 12, ty), text, font=font)
        d.rectangle(box, fill=BG)
        d.text((x + 12, ty), text, fill=INK, font=font)


def moved_meshes(scene: Scene, shifts: dict[str, np.ndarray] | None) -> dict[str, DisplayMesh]:
    """Every body's display mesh, moved by its shift."""
    meshes = {b.name: display_mesh(b) for b in scene.bodies}
    for name, by in (shifts or {}).items():
        m = meshes[name]
        m.positions = m.positions + np.asarray(by, np.float32)
        m.edges = [e + np.asarray(by, np.float32) for e in m.edges]
    return meshes


def render_sheet(scene: Scene, views=("iso", "front", "right", "top"), size: int = 420,
                 highlight: dict[str, set[int]] | None = None,
                 shifts: dict[str, np.ndarray] | None = None) -> bytes:
    """A 2x2 (or 1xN) contact sheet of views as PNG bytes, with overall dimensions. `shifts`
    moves bodies first (mm), e.g. to their places on the plate."""
    meshes = moved_meshes(scene, shifts)
    imgs = [render_view(scene, v, size, highlight, meshes, shifts) for v in views]
    cols = 2 if len(imgs) == 4 else len(imgs)
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * size, rows * size + 24), BG)
    for i, im in enumerate(imgs):
        sheet.paste(im, ((i % cols) * size, (i // cols) * size))
    pts = np.concatenate([m.positions for m in meshes.values()])
    dims = pts.max(0) - pts.min(0)
    d = ImageDraw.Draw(sheet)
    d.text((8, rows * size + 6),
           f"overall {dims[0]:.1f} x {dims[1]:.1f} x {dims[2]:.1f} mm (X x Y x Z)",
           fill=(60, 60, 70), font=ImageFont.load_default())
    buf = io.BytesIO()
    sheet.save(buf, "PNG", optimize=True)
    return buf.getvalue()


HEAT = np.array([(70, 110, 190), (90, 180, 170), (235, 205, 80), (235, 130, 40), (200, 30, 30)],
                np.float32)


def heat_sheet(scene: Scene, name: str, centres: np.ndarray, used: np.ndarray,
               views=("iso", "iso_back"), size: int = 480) -> bytes:
    """Pictures of one body coloured by how much of its strength each place uses: blue is
    idle, red is where it would break first (colours are relative to the worst spot)."""
    from scipy.spatial import cKDTree

    body = scene.body(name)
    m = display_mesh(body)
    # small triangles, so the colours follow the stress and not the tessellation
    import trimesh

    v, f, index = trimesh.remesh.subdivide_to_size(
        m.positions, m.indices.astype(np.int64),
        max_edge=float(np.ptp(m.positions, axis=0).max()) / 45, return_index=True)
    fine = DisplayMesh(np.asarray(v, np.float32), np.asarray(f, np.uint32), m.face_ids[index],
                       m.edges)
    _, near = cKDTree(centres).query(v[f].mean(1), k=4)
    rel = np.clip(used[near].mean(1) / max(float(used.max()), 1e-9), 0, 1) * (len(HEAT) - 1)
    i = np.minimum(rel.astype(int), len(HEAT) - 2)
    col = HEAT[i] + (HEAT[i + 1] - HEAT[i]) * (rel - i)[:, None]
    one = Scene(body)
    imgs = [render_view(one, v_, size, None, {name: fine}, dims=False, tints={name: col})
            for v_ in views]
    sheet = Image.new("RGB", (size * len(imgs), size + 28), BG)
    for k, im in enumerate(imgs):
        sheet.paste(im, (k * size, 0))
    d = ImageDraw.Draw(sheet)
    for x in range(200):
        r = x / 199 * (len(HEAT) - 1)
        j = min(int(r), len(HEAT) - 2)
        d.line([(60 + x, size + 8), (60 + x, size + 20)],
               fill=tuple(int(c) for c in HEAT[j] + (HEAT[j + 1] - HEAT[j]) * (r - j)))
    font = ImageFont.load_default()
    d.text((8, size + 8), "relaxed", fill=(60, 60, 70), font=font)
    d.text((268, size + 8), "where it breaks first", fill=(60, 60, 70), font=font)
    buf = io.BytesIO()
    sheet.save(buf, "PNG", optimize=True)
    return buf.getvalue()
