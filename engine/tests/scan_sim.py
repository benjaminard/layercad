"""Synthetic phone photos of the scan rig, for testing lib/scan.py without a printer.

A pinhole camera looks at the rig (floor and walls with the real marker layout from
scanrig.RIG) and an object mesh, with soft shadows, uneven light, noise and JPEG.
"""
from __future__ import annotations

import math

import cv2
import numpy as np
import trimesh

from layercad.lib.scanrig import HALF, RIG, WALL_H

TEX = 4.0      # texture px per mm


def look_at(c, target, up=(0, 0, 1)):
    c, target = np.asarray(c, float), np.asarray(target, float)
    f = target - c
    f /= np.linalg.norm(f)
    r = np.cross(f, up)
    if np.linalg.norm(r) < 1e-6:
        r = np.cross(f, (0, 1, 0))
    r /= np.linalg.norm(r)
    d = np.cross(f, r)
    rot = np.stack([r, d, f])
    return cv2.Rodrigues(rot)[0], (-rot @ c).reshape(3, 1)


# surface: (3D corners TL, TR, BR, BL of the texture, texture size px, 3D -> uv)
def _surfaces():
    h, w = HALF, WALL_H
    n, m = round(2 * h * TEX), round(w * TEX)
    return {
        "floor": (np.array([[-h, h, 0], [h, h, 0], [h, -h, 0], [-h, -h, 0]], float), (n, n),
                  lambda p: ((p[0] + h) * TEX, (h - p[1]) * TEX)),
        "back": (np.array([[-h, h, w], [h, h, w], [h, h, 0], [-h, h, 0]], float), (n, m),
                 lambda p: ((p[0] + h) * TEX, (w - p[2]) * TEX)),
        "left": (np.array([[-h, -h, w], [-h, h, w], [-h, h, 0], [-h, -h, 0]], float), (n, m),
                 lambda p: ((p[1] + h) * TEX, (w - p[2]) * TEX)),
    }


def _texture(name, size, to_uv, shade):
    wpx, hpx = size
    yy, xx = np.mgrid[0:hpx, 0:wpx]
    base = shade - 18 * xx / wpx - 10 * yy / hpx
    tex = np.dstack([base - 3, base, base + 2]).astype(np.float32)
    for mk in RIG.markers:
        if mk.surface != name:
            continue
        tl, tr, br, bl = mk.corners
        cells = mk.cells()
        for r in range(6):
            for c in range(6):
                if cells[r, c]:
                    continue

                def at(a, b):     # a: across (0..1), b: down (0..1)
                    top = tl + (tr - tl) * a
                    bot = bl + (br - bl) * a
                    return to_uv(top + (bot - top) * b)
                quad = [at(c / 6, r / 6), at((c + 1) / 6, r / 6), at((c + 1) / 6, (r + 1) / 6),
                        at(c / 6, (r + 1) / 6)]
                cv2.fillPoly(tex, [np.round(np.array(quad) * 16).astype(np.int32)],
                             (28, 28, 28), lineType=cv2.LINE_AA, shift=4)
    return tex


def render(mesh: trimesh.Trimesh | None, rvec, tvec, *, size=(2016, 1512), f=None,
           color=(40, 40, 40), light=(0.25, -0.2, -1.0), seed=0, jpeg=90) -> bytes:
    w, h = size
    f = f or 26 / math.hypot(36, 24) * math.hypot(w, h)
    k = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], float)
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), (60, 80, 100), np.float32)            # a wooden table / room
    img += rng.normal(0, 8, img.shape)
    lt = np.asarray(light, float)
    lt /= np.linalg.norm(lt)
    for name, (corners, tsize, to_uv) in _surfaces().items():
        tex = _texture(name, tsize, to_uv, 236 if name == "floor" else 222)
        if name == "floor" and mesh is not None:
            v = mesh.vertices
            sh = v[:, :2] - lt[:2] * (v[:, 2:] / lt[2])               # along the light to z=0
            hull = cv2.convexHull(np.array([to_uv((x, y, 0)) for x, y in sh], np.float32))
            m = np.zeros(tex.shape[:2], np.float32)
            cv2.fillPoly(m, [np.round(hull).astype(np.int32)], 1.0)
            m = cv2.GaussianBlur(m, (0, 0), 5 * TEX)
            tex *= (1 - 0.22 * m)[..., None]
        src = np.float32([[0, 0], [tsize[0], 0], [tsize[0], tsize[1]], [0, tsize[1]]])
        dst, _ = cv2.projectPoints(corners, rvec, tvec, k, np.zeros(5))
        hm = cv2.getPerspectiveTransform(src, dst.reshape(4, 2).astype(np.float32))
        warped = cv2.warpPerspective(tex, hm, (w, h), flags=cv2.INTER_AREA)
        inside = cv2.warpPerspective(np.ones(tex.shape[:2], np.float32), hm, (w, h))[..., None]
        img = img * (1 - inside) + warped * inside
    if mesh is not None:
        rot = cv2.Rodrigues(rvec)[0]
        cam = -rot.T @ tvec.ravel()
        tri = mesh.triangles
        depth = ((rot @ tri.reshape(-1, 3).T).T + tvec.ravel())[:, 2].reshape(-1, 3).mean(1)
        uv, _ = cv2.projectPoints(tri.reshape(-1, 3), rvec, tvec, k, np.zeros(5))
        uv = uv.reshape(-1, 3, 2)
        for i in np.argsort(-depth):
            n = mesh.face_normals[i]
            if np.dot(n, cam - tri[i].mean(0)) <= 0:
                continue
            s = 0.45 + 0.55 * max(0.0, float(np.dot(n, -lt)))
            cv2.fillPoly(img, [np.round(uv[i] * 16).astype(np.int32)],
                         tuple(float(c) * s for c in color), lineType=cv2.LINE_AA, shift=4)
    img = cv2.GaussianBlur(img, (0, 0), 0.8)
    img += rng.normal(0, 2.5, img.shape)
    ok, buf = cv2.imencode(".jpg", np.clip(img, 0, 255).astype(np.uint8),
                           [cv2.IMWRITE_JPEG_QUALITY, jpeg])
    return buf.tobytes()


# where the docks hold the phone (roughly: the scan doesn't rely on it)
TOP = look_at((0, 70, 430), (0, 0, 0), up=(0, 1, 0))
FRONT = look_at((0, -260, 230), (0, 0, 10))
SIDE = look_at((330, 0, 22), (0, 0, 22))


def photos(tmp_path, mesh, *, views=(TOP, FRONT, SIDE), stem="obj", **kw) -> list[str]:
    out = []
    for n, (r, t) in enumerate(views):
        p = tmp_path / f"{stem}_{n}.jpg"
        p.write_bytes(render(mesh, r, t, seed=n, **kw))
        out.append(str(p))
    return out
