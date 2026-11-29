"""Headless software renderer: PNG views of a scene so an AI can *see* what it built.

No GPU or window needed. Faces are shaded in each body's colour, B-rep edges are
drawn in dark lines, and an optional overlay paints faces flagged by print checks.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..api import Scene
from .tessellate import display_mesh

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


def render_view(scene: Scene, view: str = "iso", size: int = 480,
                highlight: dict[str, set[int]] | None = None,
                meshes: dict | None = None) -> Image.Image:
    """Render one view. `highlight` maps body name -> face indices to paint orange."""
    if view not in VIEWS:
        raise ValueError(f"unknown view '{view}'; choose from {list(VIEWS)}")
    R = _camera(*VIEWS[view])
    meshes = meshes or {b.name: display_mesh(b) for b in scene.bodies}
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

    for body in scene.bodies:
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
    d.text((8, 6), view, fill=(90, 90, 100), font=ImageFont.load_default())
    return out


def render_sheet(scene: Scene, views=("iso", "front", "right", "top"), size: int = 420,
                 highlight: dict[str, set[int]] | None = None) -> bytes:
    """A 2x2 (or 1xN) contact sheet of views as PNG bytes, with overall dimensions."""
    meshes = {b.name: display_mesh(b) for b in scene.bodies}
    imgs = [render_view(scene, v, size, highlight, meshes) for v in views]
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
