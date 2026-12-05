"""Measure objects in 3D from phone photos taken in the LayerCAD scan rig (lib/scanrig.py).

Put the object on the rig's plain floor and take three photos with the phone in the rig's
docks: from above, from the front and from the right side (1x camera, same zoom for all).

    s = scan_photos(["top.heic", "front.heic", "side.heic"])
    s.save_debug("imports/pliers.scan.png")    # what it saw: check it
    fit = gridfinity_fit(s.items)             # outlines AND heights, nothing to measure

How it works: every photo shows some of the rig's markers, whose 3D positions are known
exactly. From them LayerCAD works out the phone's lens (focal length and distortion, from
all the photos together) and exactly where the phone was for each photo, so the docks
only need to hold the phone roughly in place. In each photo the object is whatever isn't
the rig's white floor or walls. A block of tiny cubes over the floor is then carved: a
cube is kept only if every photo that can see the rig behind it sees the object there
(the "visual hull", the object's shape worked out from its silhouettes). What's left is
the object's true footprint on the floor (a top photo alone makes tall things look too
big) and its height everywhere.

One photo from above still works (outlines only, give the height). Cavities the
silhouettes can't see, like the inside of a cup, come out filled, which is what a pocket
wants anyway.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .scanrig import CLEAR, HALF, RIG, WALL_H

MAX_SIDE = 3200          # photos are read at most this big (px)
MAX_H = 125.0            # tallest object the carving looks for (mm)
REL_DARK = 0.72          # darker than this x the local white = object
SAT_JUMP = 60            # or this much more colourful than the white


# --- photos ------------------------------------------------------------------------------

@dataclass
class View:
    path: str
    image: np.ndarray                    # BGR, landscape
    f35: float | None                    # 35 mm equivalent focal length from EXIF
    ids: np.ndarray = None               # detected marker ids
    corners: np.ndarray = None           # n x 4 x 2
    rvec: np.ndarray = None
    tvec: np.ndarray = None
    kind: str = ""                       # "top" | "front" | "side" | "other"
    error: float = 0.0                   # mean marker reprojection error, px
    state: np.ndarray = None             # 1 object, 0 background, 2 can't tell
    room_hit: bool = False               # the object's outline reaches above the walls

    @property
    def center(self) -> np.ndarray:
        import cv2

        r, _ = cv2.Rodrigues(self.rvec)
        return (-r.T @ self.tvec).ravel()

    @property
    def size(self) -> tuple[int, int]:
        return self.image.shape[1], self.image.shape[0]


def _load(path: str | Path) -> View:
    from PIL import Image, ImageOps

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    raw = Image.open(path)
    f35 = None
    try:
        exif = raw.getexif().get_ifd(0x8769)
        f35 = float(exif.get(0xA405) or 0) or None        # FocalLengthIn35mmFilm
    except Exception:
        pass
    img = ImageOps.exif_transpose(raw).convert("RGB")
    if img.size[1] > img.size[0]:                        # portrait: turn it landscape
        img = img.transpose(Image.Transpose.ROTATE_270)
    s = MAX_SIDE / max(img.size)
    if s < 1:
        img = img.resize((round(img.size[0] * s), round(img.size[1] * s)), Image.LANCZOS)
    return View(str(path), np.asarray(img)[:, :, ::-1].copy(), f35)


def _detect(v: View) -> None:
    import cv2

    from .scanrig import _dict

    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    params.cornerRefinementWinSize = 7
    gray = cv2.cvtColor(v.image, cv2.COLOR_BGR2GRAY)
    corners, ids, _ = cv2.aruco.ArucoDetector(_dict(), params).detectMarkers(gray)
    known = RIG.by_id
    ids = np.zeros(0, int) if ids is None else np.asarray(ids).ravel()
    keep = [k for k in range(len(ids)) if int(ids[k]) in known]
    v.ids = np.array([int(ids[k]) for k in keep], int)
    v.corners = np.array([corners[k].reshape(4, 2) for k in keep], np.float32).reshape(-1, 4, 2)


def _points(v: View) -> tuple[np.ndarray, np.ndarray]:
    known = RIG.by_id
    obj = np.concatenate([known[i].corners for i in v.ids]).astype(np.float32)
    return obj, v.corners.reshape(-1, 2).astype(np.float32)


# --- cameras -----------------------------------------------------------------------------

def _solve(views: list[View]) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """The lens (K, distortion) from all photos together, and each photo's pose."""
    import cv2

    warnings = []
    w, h = views[0].size
    f35 = next((v.f35 for v in views if v.f35), None) or 26.0
    f = f35 / math.hypot(36, 24) * math.hypot(w, h)
    k0 = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], float)
    objs, imgs = zip(*(_points(v) for v in views))
    planar = all(len({RIG.by_id[i].surface for i in v.ids}) == 1 for v in views)
    flags = (cv2.CALIB_USE_INTRINSIC_GUESS | cv2.CALIB_FIX_ASPECT_RATIO
             | cv2.CALIB_ZERO_TANGENT_DIST | cv2.CALIB_FIX_K3 | cv2.CALIB_FIX_PRINCIPAL_POINT)
    if planar and len(views) == 1:
        flags |= cv2.CALIB_FIX_K2
    _, k, dist, rvecs, tvecs = cv2.calibrateCamera(list(objs), list(imgs), (w, h), k0,
                                                   np.zeros(5), flags=flags)
    if not 0.5 * f < k[0, 0] < 2 * f:       # nonsense: keep the EXIF lens instead
        warnings.append("couldn't measure the lens well; used the photo's focal length")
        k, dist = k0, np.zeros(5)
        rvecs, tvecs = [], []
        for o, i in zip(objs, imgs):
            _, r, t = cv2.solvePnP(o, i, k, dist)
            rvecs.append(r)
            tvecs.append(t)
    for v, r, t, o, i in zip(views, rvecs, tvecs, objs, imgs):
        v.rvec, v.tvec = r, t
        proj, _ = cv2.projectPoints(o, r, t, k, dist)
        v.error = float(np.linalg.norm(proj.reshape(-1, 2) - i, axis=1).mean())
        c = v.center
        look = cv2.Rodrigues(r)[0].T @ np.array([0, 0, 1.0])      # camera's viewing direction
        v.kind = ("top" if look[2] < -0.75 else "front" if c[1] < -HALF * 0.6
                  else "side" if c[0] > HALF * 0.6 else "other")
    return k, dist, warnings


# --- silhouettes -------------------------------------------------------------------------

def _poly_mask(v: View, k, dist, poly3: np.ndarray, n: int = 40) -> np.ndarray:
    """Fill a 3D polygon's image in this photo (edges sampled, so lens distortion bends them)."""
    import cv2

    pts = []
    for a, b in zip(poly3, np.roll(poly3, -1, axis=0)):
        for t in np.linspace(0, 1, n, endpoint=False):
            pts.append(a + (b - a) * t)
    pts = np.array(pts, float)
    # only the part in front of the camera
    r = cv2.Rodrigues(v.rvec)[0]
    if ((r @ pts.T).T + v.tvec.ravel())[:, 2].min() <= 1:
        return np.zeros(v.image.shape[:2], np.uint8)
    img, _ = cv2.projectPoints(pts, v.rvec, v.tvec, k, dist)
    m = np.zeros(v.image.shape[:2], np.uint8)
    cv2.fillPoly(m, [np.round(img.reshape(-1, 2)).astype(np.int32)], 255)
    return m


def _silhouette(v: View, k, dist) -> None:
    """state: 1 where the photo sees the object, 0 where it sees plain rig (background),
    2 where it can't tell (markers, the room, outside the photo)."""
    import cv2

    hgt, wid = v.image.shape[:2]
    # the rig's white: the floor and walls, minus the markers (each marker's black cells
    # are drawn where they must appear; its white cells count as white)
    plain = np.zeros((hgt, wid), np.uint8)
    for poly in RIG.surfaces.values():
        plain |= _poly_mask(v, k, dist, poly)
    marks = np.zeros((hgt, wid), np.uint8)
    black = np.zeros((hgt, wid), np.uint8)
    for mk in RIG.markers:
        tl, tr, br, bl = mk.corners
        grow = (mk.corners - mk.corners.mean(0)) * 0.06          # a little margin
        marks |= _poly_mask(v, k, dist, mk.corners + grow, n=4)
        cells = mk.cells()
        for r in range(6):
            for c in range(6):
                if cells[r, c]:
                    continue

                def at(a, b, tl=tl, tr=tr, bl=bl, br=br):
                    top = tl + (tr - tl) * a
                    return top + (bl + (br - bl) * a - top) * b
                quad = np.array([at(c / 6, r / 6), at((c + 1) / 6, r / 6),
                                 at((c + 1) / 6, (r + 1) / 6), at(c / 6, (r + 1) / 6)])
                black |= _poly_mask(v, k, dist, quad, n=1)
    px = max(3, wid // 600)
    black = cv2.dilate(black, np.ones((2 * px + 1, 2 * px + 1), np.uint8))
    gray = cv2.cvtColor(v.image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    # the white's brightness varies (light, the walls' angle): estimate it locally from the
    # brightest nearby pixels, on a small copy for speed
    s = 6
    small = cv2.resize(gray, (wid // s, hgt // s), interpolation=cv2.INTER_AREA)
    kk = max(31, (min(small.shape) // 4) | 1)
    bg = cv2.dilate(small, np.ones((kk, kk), np.uint8))
    bg = cv2.GaussianBlur(bg, (kk, kk), 0)
    bg = cv2.resize(bg, (wid, hgt), interpolation=cv2.INTER_LINEAR)
    rel = gray / np.maximum(bg, 1)
    sat = cv2.cvtColor(v.image, cv2.COLOR_BGR2HSV)[:, :, 1].astype(np.float32)
    white_sat = float(np.median(sat[plain > 0])) if plain.any() else 20.0
    obj = ((rel < REL_DARK) | (sat > white_sat + SAT_JUMP)).astype(np.uint8) * 255
    obj[(marks > 0) & (black > 0)] = 0           # dark where a marker is dark: expected
    obj = cv2.morphologyEx(obj, cv2.MORPH_OPEN,
                           cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (px, px)))
    obj = cv2.morphologyEx(obj, cv2.MORPH_CLOSE,
                           cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3 * px, 3 * px)))
    # A marker's black cells look the same with or without a dark object in front. Far
    # from anything object-like they're rig (background); near it, nobody can tell.
    side = float(np.linalg.norm(np.diff(v.corners, axis=1), axis=2).mean()) if len(v.corners) else 60
    r = max(5, int(side / 6 * 1.5))
    near = cv2.dilate(obj, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    state = np.full((hgt, wid), 2, np.uint8)
    state[(plain > 0) & (marks == 0)] = 0
    state[(marks > 0) & (obj == 0)] = 0                 # a marker as it should look ...
    state[(marks > 0) & (black > 0) & (near > 0)] = 2    # ... unless something dark is next to it
    plain = ((plain > 0) & (marks == 0)).astype(np.uint8)
    link = obj | ((black > 0) & (near > 0)).astype(np.uint8) * 255
    n, lab = cv2.connectedComponents(link)
    for j in range(1, n):
        blob = lab == j
        if (plain[blob] > 0).mean() > 0.02 and (obj[blob] > 0).sum() > 50 * px * px:
            # fill holes: the pocket should hold a ring, not leave a post in the middle
            cnts, _ = cv2.findContours(blob.astype(np.uint8), cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_NONE)
            filled = np.zeros((hgt, wid), np.uint8)
            cv2.drawContours(filled, cnts, -1, 1, -1)
            state[(filled > 0) & ~((black > 0) & (marks > 0))] = 1
    if v.kind in ("front", "side"):
        # level photos: above the walls is the room, and nothing there is the object (an
        # object that tall would stick out above the walls; the scan warns about that)
        rig = np.zeros((hgt, wid), np.uint8)
        for poly in RIG.surfaces.values():
            rig |= _poly_mask(v, k, dist, poly)
        room = rig == 0
        v.room_hit = bool((state[room] == 1).any()) if room.any() else False
        state[room & (state == 2)] = 0
    v.state = state


# --- carving -----------------------------------------------------------------------------

def _carve(views: list[View], k, dist, x0, x1, y0, y1, z1, step, z0=0.0) -> np.ndarray:
    """Occupancy grid [nx, ny, nz] over the box, cube centres at x0 + (i + 0.5) * step
    (at least one layer, however thin the box)."""
    import cv2

    xs = np.arange(x0 + step / 2, x1, step)
    ys = np.arange(y0 + step / 2, y1, step)
    zs = np.arange(z0 + step / 2, max(z1, z0 + step), step)
    keep = np.ones((len(xs), len(ys), len(zs)), bool)
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    pts = np.stack([gx.ravel(), gy.ravel(), gz.ravel()], 1)
    flat = keep.ravel()
    level = [v for v in views if v.kind in ("front", "side")]
    seen = np.zeros(len(flat), bool) if level else np.ones(len(flat), bool)
    for v in views:
        hgt, wid = v.state.shape
        for a in range(0, len(pts), 2_000_000):
            sl = slice(a, a + 2_000_000)
            live = np.nonzero(flat[sl])[0] + a
            if not len(live):
                continue
            img, _ = cv2.projectPoints(pts[live], v.rvec, v.tvec, k, dist)
            uv = np.round(img.reshape(-1, 2)).astype(int)
            inside = (uv[:, 0] >= 0) & (uv[:, 0] < wid) & (uv[:, 1] >= 0) & (uv[:, 1] < hgt)
            st = np.full(len(live), 2, np.uint8)
            st[inside] = v.state[uv[inside, 1], uv[inside, 0]]
            flat[live[st == 0]] = False              # this photo sees plain rig there
            if v.kind == "top":                      # and from above it must look like object
                flat[live[st != 1]] = False
            elif v.kind in ("front", "side"):
                seen[live[st == 1]] = True
    # a level photo must actually see the object there (not just fail to see the rig)
    return (flat & seen).reshape(keep.shape)


@dataclass
class Scanned:
    items: list                                   # organizer.Item: outline (mm) and height
    views: list[View]
    lens: tuple[np.ndarray, np.ndarray]
    heightmaps: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    debug: bytes = b""

    def save_debug(self, path: str | Path) -> Path:
        p = Path(path)
        p.write_bytes(self.debug)
        return p

    def to_json(self) -> str:
        """Same format as a paper trace (lib/trace.traced() loads it), heights included."""
        return json.dumps({"paper": "scan rig", "paper_mm": [2 * CLEAR, 2 * CLEAR],
                           "views": [v.kind for v in self.views],
                           "objects": [{"name": i.name, "height": round(i.height, 1),
                                        "outline": [[round(x, 2), round(y, 2)]
                                                    for x, y in i.outline]}
                                       for i in self.items]}, indent=1)

    def summary(self) -> str:
        from .trace import _true_size

        kinds = ", ".join(v.kind for v in self.views)
        lines = [f"Scanned {len(self.items)} object(s) from {len(self.views)} photo(s) ({kinds}):"]
        for i in self.items:
            w, d = _true_size(i.outline)
            lines.append(f"- {i.name}: {w:.1f} x {d:.1f} mm, {i.height:.1f} mm tall")
        return "\n".join(lines + [f"Note: {w}" for w in self.warnings])


def scan_photos(paths: list[str | Path], *, names: list[str] | None = None,
                height: float | None = None, step: float = 0.5,
                min_area: float = 40.0) -> Scanned:
    """Objects' outlines and heights from 1-3 photos taken in the scan rig (module doc).
    `height` is needed only with a single photo from above."""
    import cv2

    from ..backends.build123d_backend import model_dir
    from .organizer import Item

    if not paths:
        raise ValueError("give the photos: from above, from the front, from the side")
    views = []
    for p in paths:
        p = Path(p).expanduser()
        if not p.is_absolute():
            p = model_dir() / p
        v = _load(p)
        _detect(v)
        if len(v.ids) < 3:
            raise ValueError(f"{p.name}: found {len(v.ids)} rig markers, need at least 3. "
                             "Keep the rig's marker edges in the photo, in focus, and light "
                             "it evenly (no glare on the markers)")
        views.append(v)
    if len({v.size for v in views}) > 1:
        raise ValueError("the photos are different sizes: take all of them with the same "
                         "phone at the same zoom (1x)")
    if len({v.f35 for v in views if v.f35}) > 1:
        raise ValueError("the photos were taken at different zooms: use 1x for all of them")
    k, dist, warnings = _solve(views)
    for v in views:
        if v.error > 3:
            warnings.append(f"{Path(v.path).name}: the markers don't line up well "
                            f"({v.error:.1f} px); is the rig fully assembled and flat?")
        _silhouette(v, k, dist)
    kinds = [v.kind for v in views]
    if "top" not in kinds:
        raise ValueError("one photo must be from above (the top dock)")
    z0 = 0.0
    if len(views) == 1:
        if height is None:
            warnings.append("only a photo from above: heights need the front and side photos "
                            "(using 20 mm; set it in the model)")
            z1 = 1.0    # a thin slab on the floor: right for flat things
        else:
            # a thin slab at the object's top: what the camera sees from above, so the
            # outline is exact for straight-sided things however tall
            z0, z1 = max(0.0, height - 1.0), max(height, 1.0)
            if height > 5:
                warnings.append("from one photo, tall things come out a few mm too big on the "
                                "side away from the camera; add the front and side photos for "
                                "an exact outline")
    else:
        z1 = MAX_H
        if not {"front", "side"} & set(kinds):
            warnings.append("add a photo from the front or side dock to measure height")
    # coarse pass over the whole plain floor finds where things are; fine passes per object
    c = CLEAR
    coarse = _carve(views, k, dist, -c, c, -c, c, z1, 2.0, z0)
    foot = coarse.any(2).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(foot, connectivity=8)
    items, maps = [], []
    for j in sorted(range(1, n), key=lambda j: (-stats[j][1], stats[j][0])):
        if stats[j][cv2.CC_STAT_AREA] * 4 < min_area:
            continue
        i0, j0, wi, hj = (stats[j][s] for s in (cv2.CC_STAT_LEFT, cv2.CC_STAT_TOP,
                                                cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT))
        # stats are (col = y index, row = x index) since foot is [x, y]
        xa, xb = -c + j0 * 2.0 - 2, -c + (j0 + hj) * 2.0 + 2
        ya, yb = -c + i0 * 2.0 - 2, -c + (i0 + wi) * 2.0 + 2
        flat = len(views) == 1
        zmax = z1 if flat else min(z1, (np.nonzero(coarse[lab == j].any(0))[0].max() + 2) * 2.0)
        vol = (xb - xa) * (yb - ya) * zmax
        st = max(step, (vol / 8e6) ** (1 / 3))
        fine = _carve(views, k, dist, xa, xb, ya, yb, zmax, st, z0)
        hm = np.where(fine.any(2), (fine.shape[2] - np.argmax(fine[:, :, ::-1], axis=2)) * st, 0.0)
        if not flat:
            top = next(v for v in views if v.kind == "top")
            hm = _on_the_floor(hm, st, top, k, dist, (xa, ya))
            # silhouettes from a low camera leave a wedge over a flat top (rays skimming the
            # near edge rise over the rest): cap it at the measured height first
            h_est = _height(views, k, dist, (hm > 0).astype(np.uint8), (xa, ya), st,
                            float(hm.max()))
            hm = np.minimum(hm, h_est)
            hm = _seen_from_above(hm, (xa, ya), st, top.center)
        mask = (hm > 0).astype(np.uint8)
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not cnts:
            continue
        cnt = max(cnts, key=cv2.contourArea)
        if cv2.contourArea(cnt) * st * st < min_area:
            continue
        # contour points are (col = y index, row = x index): cube edges, not centres
        poly = cv2.approxPolyDP(cnt, 0.5, True).reshape(-1, 2)[:, ::-1]     # (x idx, y idx)
        outline = [(xa + (i + 0.5) * st, ya + (j + 0.5) * st) for i, j in _grow(poly, 0.5)]
        name = names[len(items)] if names and len(items) < len(names) else f"object {len(items) + 1}"
        h = (height or 20.0) if flat else _height(views, k, dist, mask, (xa, ya), st,
                                                  float(hm.max()))
        items.append(Item(outline, round(h, 1), name))
        maps.append({"name": name, "origin": (xa, ya), "step": st, "height": hm})
    if not items:
        warnings.append("no object found: it needs to be darker or more colourful than the "
                        "floor (white or very pale things don't show on the white floor)")
    for it in items:
        ext = np.asarray(it.outline)
        if np.abs(ext).max() > CLEAR - 3:
            warnings.append(f"{it.name} reaches the marker border; move it to the middle")
    for v in views:
        if v.room_hit:
            warnings.append(f"in the {v.kind} photo the object reaches above the walls, so its "
                            "height may be cut short; lay it down or use a taller wall")
    if len(items) > 1 and len(views) > 1:
        warnings.append("scan one object at a time for exact shapes (objects behind each "
                        "other in the side photos can merge)")
    out = Scanned(items, views, (k, dist), maps, warnings)
    out.debug = _debug(out)
    return out


def _height(views, k, dist, foot: np.ndarray, origin, st: float, hull_top: float) -> float:
    """The object's height, from where the side photos' outline grazes it.

    The carved shape's top is only as good as the silhouettes: a ray that skims the
    object's near top edge rises on over the rest of it, so the top looks a bit high
    further back. Each ray along the top of the outline touches the object somewhere
    over its footprint; the lower end of that stretch is the honest height (exact for
    flat tops, a fraction of a mm low over a rounded crest)."""
    import cv2

    best = 0.0
    for v in views:
        if v.kind == "top":
            continue
        obj = (v.state == 1).astype(np.uint8)
        cnts, _ = cv2.findContours(obj, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not cnts:
            continue
        px = np.concatenate([c.reshape(-1, 2) for c in cnts]).astype(np.float64)
        px = px[:: max(1, len(px) // 3000)]
        rays = cv2.undistortPoints(px.reshape(-1, 1, 2), k, dist).reshape(-1, 2)
        r = cv2.Rodrigues(v.rvec)[0]
        dirs = (r.T @ np.column_stack([rays, np.ones(len(rays))]).T).T
        c = v.center
        horiz = np.hypot(dirs[:, 0], dirs[:, 1])
        dirs = dirs / np.maximum(horiz, 1e-9)[:, None]          # unit step across the floor
        # where each ray crosses the footprint, by marching across it
        span = np.hypot(*foot.shape) * st
        start = np.hypot(origin[0] + foot.shape[0] * st / 2 - c[0],
                         origin[1] + foot.shape[1] * st / 2 - c[1]) - span / 2
        first = np.full(len(px), np.nan)
        last = np.full(len(px), np.nan)
        for t in np.arange(max(start, 0), start + span, st / 2):
            x, y, z = c[0] + dirs[:, 0] * t, c[1] + dirs[:, 1] * t, c[2] + dirs[:, 2] * t
            a = np.floor((x - origin[0]) / st).astype(int)
            b = np.floor((y - origin[1]) / st).astype(int)
            ok = (a >= 0) & (a < foot.shape[0]) & (b >= 0) & (b < foot.shape[1])
            hit = np.zeros(len(px), bool)
            hit[ok] = foot[a[ok], b[ok]] > 0
            first = np.where(hit & np.isnan(first), z, first)
            last = np.where(hit, z, last)
        lo = np.fmin(first, last)
        lo = lo[np.isfinite(lo)]
        if len(lo):
            best = max(best, float(np.percentile(lo, 99.5)))
    return round(min(best, hull_top) if best > 0 else hull_top, 1)


def _on_the_floor(hm: np.ndarray, st: float, top: View, k, dist, origin) -> np.ndarray:
    """Drop columns whose spot on the floor the photo from above sees as bare floor.

    Silhouettes leave "maybe object" slivers hugging the sides that face the top camera:
    it sees the floor right up to their foot, so the sliver's bottom is carved, but its
    upper part lines up with the object behind it. Real overhangs (a pen's rounded side,
    a mug's handle) hide the floor under them from above, so they stay."""
    import cv2

    ii, jj = np.nonzero(hm > 0)
    if not len(ii):
        return hm
    pts = np.column_stack([origin[0] + (ii + 0.5) * st, origin[1] + (jj + 0.5) * st,
                           np.full(len(ii), 0.0)])
    uv, _ = cv2.projectPoints(pts, top.rvec, top.tvec, k, dist)
    uv = np.round(uv.reshape(-1, 2)).astype(int)
    h, w = top.state.shape
    ok = (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
    bare = np.zeros(len(ii), bool)
    bare[ok] = top.state[uv[ok, 1], uv[ok, 0]] == 0
    out = hm.copy()
    out[ii[bare], jj[bare]] = 0
    return out


def _seen_from_above(hm: np.ndarray, origin, step: float, cam: np.ndarray) -> np.ndarray:
    """Drop columns whose top the photo from above can't see.

    Silhouettes can't tell what's tucked against an object's foot on the side away from
    the top camera: there the camera sees the object's top edge, so the floor next to it
    stays "maybe object" up to h * r / H out (r: distance from below the camera, H: its
    height; ~5 mm for a 25 mm tall box). Real objects show their top to the camera
    above; those phantom columns are hidden behind the object's top edge, so they go.
    A closing then puts back the thin slivers a taller part hides (pliers' handles where
    they meet the joint)."""
    import cv2

    ii, jj = np.nonzero(hm > 0)
    if not len(ii):
        return hm
    x = origin[0] + (ii + 0.5) * step
    y = origin[1] + (jj + 0.5) * step
    z = hm[ii, jj]
    d = np.stack([cam[0] - x, cam[1] - y, cam[2] - z], 1)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    hidden = np.zeros(len(ii), bool)
    top = hm.max()
    # march toward the camera until the ray is above everything
    reach = (top - z.min()) / max(float(d[:, 2].min()), 0.2) + step
    for t in np.arange(step, reach + step, step / 2):
        px, py, pz = x + d[:, 0] * t, y + d[:, 1] * t, z + d[:, 2] * t
        a = np.floor((px - origin[0]) / step).astype(int)
        b = np.floor((py - origin[1]) / step).astype(int)
        ok = (a >= 0) & (a < hm.shape[0]) & (b >= 0) & (b < hm.shape[1]) & (pz < top)
        h = np.zeros(len(ii))
        h[ok] = hm[a[ok], b[ok]]
        # a phantom column's top sits right on the ray that grazes the object's top edge,
        # so "hidden" includes rays that pass that edge within a hair
        flat = t * np.hypot(d[:, 0], d[:, 1])
        # ... by something clearly taller (a sliver's top falls away from the edge it
        # hides behind; the object's own top is about level with its neighbours)
        hidden |= ok & (flat >= 1.0) & (h >= pz - 0.75) & (h >= z + 1.5)
    out = hm.copy()
    out[ii[hidden], jj[hidden]] = 0
    keep = (out > 0).astype(np.uint8)
    r = max(1, int(round(1.5 / step)))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    back = cv2.morphologyEx(keep, cv2.MORPH_CLOSE, k) & (hm > 0)
    return np.where(back > 0, hm, 0.0)


def _grow(poly: np.ndarray, d: float) -> np.ndarray:
    """Move a polygon's edges outward by d (contours run through the edge cubes' centres;
    the object's edge is half a cube further out)."""
    p = poly.astype(float)
    if len(p) < 3:
        return p
    area = 0.5 * np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1])
    out = []
    for i in range(len(p)):
        a, b, c = p[i - 1], p[i], p[(i + 1) % len(p)]
        n1, n2 = b - a, c - b
        n1 = np.array([n1[1], -n1[0]]) / max(np.linalg.norm(n1), 1e-9)
        n2 = np.array([n2[1], -n2[0]]) / max(np.linalg.norm(n2), 1e-9)
        if area < 0:
            n1, n2 = -n1, -n2
        m = n1 + n2
        cos = max(0.3, np.linalg.norm(m) / 2)
        out.append(b + m / max(np.linalg.norm(m), 1e-9) * d / cos)
    return np.array(out)


def _debug(s: Scanned) -> bytes:
    """The photos with what was read in each (markers, object), and the measured outlines."""
    import cv2

    from .trace import _true_size

    k, dist = s.lens
    tiles = []
    for v in s.views:
        img = v.image.copy()
        tint = img.copy()
        tint[v.state == 1] = (60, 200, 60)
        tint[v.state == 2] = (img[v.state == 2] * 0.5).astype(np.uint8)
        img = cv2.addWeighted(img, 0.55, tint, 0.45, 0)
        cv2.aruco.drawDetectedMarkers(img, list(v.corners.reshape(-1, 1, 4, 2)), v.ids)
        for it in s.items:
            o = np.array([(x, y, 0.0) for x, y in it.outline])
            for z in (0.0, it.height):
                o[:, 2] = z
                pts, _ = cv2.projectPoints(o, v.rvec, v.tvec, k, dist)
                cv2.polylines(img, [np.round(pts.reshape(-1, 2)).astype(np.int32)], True,
                              (40, 40, 230), max(2, img.shape[1] // 800))
        cv2.putText(img, f"{v.kind} ({v.error:.1f} px)", (30, 90), cv2.FONT_HERSHEY_SIMPLEX,
                    img.shape[1] / 1100, (230, 60, 40), max(2, img.shape[1] // 600))
        tiles.append(cv2.resize(img, (800, round(800 * img.shape[0] / img.shape[1]))))
    # a plan view of the outlines, 1 px = 0.5 mm, with sizes
    plan = np.full((600, 800, 3), 255, np.uint8)
    for n, it in enumerate(s.items):
        o = np.asarray(it.outline)
        px = np.stack([400 + o[:, 0] * 2, 300 - o[:, 1] * 2], 1).round().astype(np.int32)
        cv2.polylines(plan, [px], True, (40, 40, 230), 2)
        w, d = _true_size(it.outline)
        cv2.putText(plan, f"{n + 1}: {w:.1f} x {d:.1f} x {it.height:.1f} mm",
                    (int(px[:, 0].min()), max(20, int(px[:, 1].min()) - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (30, 30, 30), 2)
    tiles.append(plan[: tiles[0].shape[0]] if tiles else plan)
    h = max(t.shape[0] for t in tiles)
    tiles = [np.vstack([t, np.full((h - t.shape[0], 800, 3), 255, np.uint8)]) for t in tiles]
    while len(tiles) % 2:
        tiles.append(np.full((h, 800, 3), 255, np.uint8))
    rows = [np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)]
    ok, png = cv2.imencode(".png", np.vstack(rows))
    return png.tobytes() if ok else b""


def is_rig_photo(path: str | Path) -> bool:
    """Whether a photo was taken in the scan rig (shows at least 3 of its markers)."""
    try:
        v = _load(path)
        _detect(v)
    except Exception:
        return False
    return len(v.ids) >= 3


_MODEL = '''"""Organizer bin for {what}, measured in the LayerCAD scan rig.

Check imports/{stem}.trace.png before printing: each object's outline and height. The
heights were measured; change one in `heights` (names as in the scan) if you like.
"""
from layercad import *

params = Params(
    clearance=Param(1.0, min=0.3, max=3, help="gap around each object, mm"),
    labels=Param(False, help="engrave the names beside the pockets"),
    magnets=Param(False, help="press-fit magnet holes under the bin"),
)
heights = {{}}   # e.g. {{"object 1": 12}}: overrides the measured height


def model(p):
    items = traced("imports/{stem}.outlines.json", heights=heights)
    fit = gridfinity_fit(items, clearance=p.clearance, labels=p.labels,
                         magnets="press" if p.magnets else False)
    return Scene(Body(fit.bin, name="organizer", color="#2C6FD3"))
'''


def scan_bin_model(workspace: str | Path, photos: list[str | Path], name: str, *,
                   height: float | None = None) -> dict:
    """Scan photos in the models folder's imports/ and write a model for a fitted bin.
    Writes imports/<name>_scan.outlines.json and _scan.trace.png, and the model
    <name>_bin.py; never overwrites a model."""
    ws = Path(workspace)
    photos = [Path(x) for x in photos]
    s = scan_photos(photos, height=height)
    if not s.items:
        raise ValueError(" ".join(s.warnings) or "no object found on the rig's floor")
    stem = f"{name}_scan"
    folder = photos[0].parent
    (folder / f"{stem}.outlines.json").write_text(s.to_json())
    s.save_debug(folder / f"{stem}.trace.png")
    model = ws / f"{name}_bin.py"
    n = 2
    while model.exists():
        model = ws / f"{name}_bin_{n}.py"
        n += 1
    what = ", ".join(x.name for x in photos)
    model.write_text(_MODEL.format(what=f"the object(s) in {what}", stem=stem))
    return {"model": str(model.relative_to(ws)), "summary": s.summary(),
            "trace_image": f"imports/{stem}.trace.png", "warnings": s.warnings,
            "objects": len(s.items), "scan": True}


__all__ = ["Scanned", "is_rig_photo", "scan_bin_model", "scan_photos"]
