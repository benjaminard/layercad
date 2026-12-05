"""Trace objects from a photo, using a sheet of paper as the ruler.

Lay the objects on a sheet of printer paper (Letter or A4), on a darker table, and take
a photo from straight above (or close to it). LayerCAD finds the paper, uses its known size
to undo the camera's angle and scale, and traces each object's outline in millimetres:

    t = trace_photo("imports/drawer.jpg", paper="letter", height=18)
    t.save_debug("imports/drawer.trace.png")      # the outlines drawn on the paper: check them
    fit = gridfinity_fit(t.items)                  # a bin with a pocket for each object

A photo shows the outline, not the height: pass `height` (or `heights`, one per object).
Accuracy is about +-1 mm on a phone photo taken square-on. Tips (also in t.warnings):
light from above without hard shadows; objects inside the paper, not touching its edge;
white objects need a darker sheet (use paper="custom", size=(w, h)). Tall objects look
bigger from close up (the camera sees their top): step back and zoom in.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

PAPERS = {"letter": (215.9, 279.4), "a4": (210.0, 297.0), "legal": (215.9, 355.6),
          "a5": (148.0, 210.0), "a3": (297.0, 420.0), "tabloid": (279.4, 431.8)}
PX_PER_MM = 6.0       # resolution of the straightened paper image
EDGE_MM = 4.0         # ignore this much around the paper's edge (shadows, curl)


@dataclass
class Traced:
    items: list                                  # organizer.Item, outlines in mm
    paper: str
    paper_mm: tuple[float, float]
    warnings: list[str] = field(default_factory=list)
    debug: bytes = b""                           # PNG: the outlines drawn on the paper

    def save_debug(self, path: str | Path) -> Path:
        p = Path(path)
        p.write_bytes(self.debug)
        return p

    def to_json(self) -> str:
        return json.dumps({"paper": self.paper, "paper_mm": self.paper_mm,
                           "objects": [{"name": i.name, "height": i.height,
                                        "outline": [[round(x, 2), round(y, 2)] for x, y in i.outline]}
                                       for i in self.items]}, indent=1)

    def summary(self) -> str:
        lines = [f"Found {len(self.items)} object(s) on {self.paper} paper:"]
        for i in self.items:
            w, d = _true_size(i.outline)
            lines.append(f"- {i.name}: {w:.1f} x {d:.1f} mm")
        return "\n".join(lines + [f"Note: {w}" for w in self.warnings])


def _true_size(pts) -> tuple[float, float]:
    """Length x width of an outline however it lies (its smallest enclosing rectangle)."""
    import cv2

    (_, _), (a, b), _ = cv2.minAreaRect(np.asarray(pts, np.float32))
    return max(a, b), min(a, b)


def _load(path: str | Path):
    from PIL import Image, ImageOps

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()       # iPhone photos (.heic)
    except ImportError:
        pass
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    s = 2400 / max(img.size)
    if s < 1:
        img = img.resize((round(img.size[0] * s), round(img.size[1] * s)), Image.LANCZOS)
    return np.asarray(img)[:, :, ::-1].copy()     # BGR for OpenCV


def _order(q: np.ndarray) -> np.ndarray:
    """Corners as top-left, top-right, bottom-right, bottom-left."""
    s, d = q.sum(1), np.diff(q, axis=1).ravel()
    return np.array([q[np.argmin(s)], q[np.argmin(d)], q[np.argmax(s)], q[np.argmax(d)]],
                    np.float32)


def find_paper(bgr: np.ndarray) -> np.ndarray:
    """The paper's four corners in the photo (raises if there's no clear sheet)."""
    import cv2

    gray = cv2.GaussianBlur(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (7, 7), 0)
    _, white = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    white = cv2.morphologyEx(white, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    contours, _ = cv2.findContours(white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area = bgr.shape[0] * bgr.shape[1]
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        if cv2.contourArea(c) < 0.08 * area:
            break
        # paper is clearly brighter than what's around it (a plain photo is not a sheet)
        inside = np.zeros(gray.shape, np.uint8)
        cv2.drawContours(inside, [c], -1, 255, -1)
        if cv2.countNonZero(inside) > 0.97 * area:
            continue
        if float(gray[inside > 0].mean()) - float(gray[inside == 0].mean()) < 40:
            continue
        hull = cv2.convexHull(c)                  # objects at the edge don't dent it
        peri = cv2.arcLength(hull, True)
        for eps in (0.01, 0.02, 0.03, 0.05):
            q = cv2.approxPolyDP(hull, eps * peri, True)
            if len(q) == 4:
                return _order(q.reshape(4, 2).astype(np.float32))
        box = cv2.boxPoints(cv2.minAreaRect(hull))
        return _order(box.astype(np.float32))
    raise ValueError("couldn't find the sheet of paper: lay it on a darker surface, keep "
                     "all four corners in the photo, and light it evenly")


def trace_photo(path: str | Path, *, paper: str = "letter", size: tuple[float, float] | None = None,
                height: float = 20.0, heights: list[float] | None = None,
                names: list[str] | None = None, min_area: float = 40.0,
                shrink: float = 0.0) -> Traced:
    """Outlines (mm) of the objects lying on a sheet of paper in a photo. See the module
    doc. `shrink` (mm) trims every outline, e.g. 0.5 if shadows made them fat."""
    import cv2

    from .organizer import Item

    if size is None:
        if paper not in PAPERS:
            raise ValueError(f"paper must be one of {sorted(PAPERS)}, or give size=(w, h) mm")
        size = PAPERS[paper]
    from ..backends.build123d_backend import model_dir

    p = Path(path).expanduser()
    if not p.is_absolute():
        p = model_dir() / p
    bgr = _load(p)
    corners = find_paper(bgr)
    # which way round is the sheet? the longer pair of sides is the paper's length
    w_px = (np.linalg.norm(corners[1] - corners[0]) + np.linalg.norm(corners[2] - corners[3])) / 2
    h_px = (np.linalg.norm(corners[3] - corners[0]) + np.linalg.norm(corners[2] - corners[1])) / 2
    short, long_ = sorted(size)
    pw, ph = (long_, short) if w_px > h_px else (short, long_)
    W, H = round(pw * PX_PER_MM), round(ph * PX_PER_MM)
    m = cv2.getPerspectiveTransform(corners, np.float32([[0, 0], [W, 0], [W, H], [0, H]]))
    flat = cv2.warpPerspective(bgr, m, (W, H), flags=cv2.INTER_CUBIC)

    # Paper brightness varies across the sheet: estimate it with a big max-filter on a small
    # copy (the paper is the brightest thing), then mark what's clearly darker or coloured.
    gray = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY).astype(np.float32)
    small = cv2.resize(gray, (W // 6, H // 6), interpolation=cv2.INTER_AREA)
    k = max(31, (min(small.shape) // 3) | 1)
    bg = cv2.dilate(small, np.ones((k, k), np.uint8))
    bg = cv2.GaussianBlur(bg, (k, k), 0)
    bg = cv2.resize(bg, (W, H), interpolation=cv2.INTER_LINEAR)
    rel = gray / np.maximum(bg, 1)
    hsv = cv2.cvtColor(flat, cv2.COLOR_BGR2HSV)
    paper_sat = float(np.median(hsv[:, :, 1]))
    mask = ((rel < 0.72) | (hsv[:, :, 1] > paper_sat + 60)).astype(np.uint8) * 255
    e = round(EDGE_MM * PX_PER_MM)
    mask[:e, :] = 0
    mask[-e:, :] = 0
    mask[:, :e] = 0
    mask[:, -e:] = 0
    mm = lambda v: max(1, round(v * PX_PER_MM))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (mm(3), mm(3))))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (mm(1), mm(1))))
    if shrink > 0:
        mask = cv2.erode(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (mm(2 * shrink), mm(2 * shrink))))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    contours = [c for c in contours if cv2.contourArea(c) >= min_area * PX_PER_MM ** 2]
    # left to right, then top to bottom, so "object 1" is the top-left one
    contours.sort(key=lambda c: (round(cv2.boundingRect(c)[1] / (40 * PX_PER_MM)),
                                 cv2.boundingRect(c)[0]))
    warnings = []
    items, debug = [], flat.copy()
    for n, c in enumerate(contours):
        x, y, bw, bh = cv2.boundingRect(c)
        if x <= e + 1 or y <= e + 1 or x + bw >= W - e - 1 or y + bh >= H - e - 1:
            warnings.append(f"object {n + 1} touches the edge of the paper, so part of it "
                            "may be missing; move it inside the sheet")
        poly = cv2.approxPolyDP(c, 0.25 * PX_PER_MM, True).reshape(-1, 2)
        pts = [(float(px) / PX_PER_MM, float(H - py) / PX_PER_MM) for px, py in poly]
        name = names[n] if names and n < len(names) else f"object {n + 1}"
        h = heights[n] if heights and n < len(heights) else height
        it = Item(pts, h, name)
        items.append(it)
        sw, sd = _true_size(pts)
        cv2.drawContours(debug, [c], -1, (60, 200, 60), 3)
        cv2.putText(debug, f"{n + 1}: {sw:.0f}x{sd:.0f}", (x, max(y - 8, 20)),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, (40, 40, 220), 3)
    if not items:
        warnings.append("no objects found on the paper: they need to be darker or more "
                        "colourful than the sheet (white things: use a dark sheet)")
    if len(items) > 1:
        # a shadow joins objects that touch: say so when an outline is much bigger than usual
        areas = [cv2.contourArea(c) for c in contours]
        if max(areas) > 6 * np.median(areas):
            warnings.append("one outline is much bigger than the others: objects that touch "
                            "trace as one; space them a finger apart")
    small_dbg = cv2.resize(debug, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
    ok, png = cv2.imencode(".png", small_dbg)
    return Traced(items=items, paper=paper if size == PAPERS.get(paper) else "custom",
                  paper_mm=(pw, ph), warnings=warnings, debug=png.tobytes() if ok else b"")


def traced(path: str | Path, *, height: float | None = None,
           heights: dict[str, float] | None = None) -> list:
    """Load outlines saved by a trace (the .outlines.json next to the photo) as Items.
    `height` overrides every object's height; `heights` sets them by name."""
    from ..backends.build123d_backend import model_dir
    from .organizer import Item

    p = Path(path).expanduser()
    if not p.is_absolute():
        p = model_dir() / p
    data = json.loads(p.read_text())
    out = []
    for o in data["objects"]:
        h = (heights or {}).get(o["name"], height if height is not None else o["height"])
        out.append(Item([tuple(v) for v in o["outline"]], float(h), o["name"]))
    return out


__all__ = ["PAPERS", "Traced", "find_paper", "trace_photo", "traced"]


PHOTO_TYPES = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp")

_MODEL = '''"""Organizer bin for the objects traced from {photo} ({paper} paper).

Check the outlines in imports/{stem}.trace.png before printing. A photo can't show
height: set `height` for all of them, or per object in `heights` (names as in the trace).
"""
from layercad import *

params = Params(
    height=Param({height:g}, min=1, max=150, help="how tall the objects are, mm"),
    clearance=Param(1.0, min=0.3, max=3, help="gap around each object, mm"),
    labels=Param(False, help="engrave the names beside the pockets"),
    magnets=Param(False, help="press-fit magnet holes under the bin"),
)
heights = {{}}   # e.g. {{"object 1": 12, "object 2": 30}}


def model(p):
    items = traced("imports/{stem}.outlines.json", height=p.height, heights=heights)
    fit = gridfinity_fit(items, clearance=p.clearance, labels=p.labels,
                         magnets="press" if p.magnets else False)
    return Scene(Body(fit.bin, name="organizer", color="#2C6FD3"))
'''


def photo_bin_model(workspace: str | Path, photo: str | Path, name: str, *,
                    paper: str = "letter", height: float = 20.0) -> dict:
    """Trace a photo in the models folder's imports/ and write a model for a fitted bin.
    Writes imports/<stem>.outlines.json and .trace.png; never overwrites a model."""
    ws, photo = Path(workspace), Path(photo)
    t = trace_photo(photo, paper=paper, height=height)
    if not t.items:
        raise ValueError(" ".join(t.warnings) or "no objects found on the paper")
    stem = photo.stem
    (photo.parent / f"{stem}.outlines.json").write_text(t.to_json())
    t.save_debug(photo.parent / f"{stem}.trace.png")
    model = ws / f"{name}.py"
    n = 2
    while model.exists():
        model = ws / f"{name}_{n}.py"
        n += 1
    model.write_text(_MODEL.format(photo=photo.name, paper=t.paper, stem=stem, height=height))
    return {"model": str(model.relative_to(ws)), "summary": t.summary(),
            "trace_image": f"imports/{stem}.trace.png", "warnings": t.warnings,
            "objects": len(t.items)}


__all__ += ["PHOTO_TYPES", "photo_bin_model"]
