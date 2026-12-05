"""The LayerCAD scan rig: a printed stage with marker walls and phone docks, so three phone
photos measure an object in 3D (lib/scan.py does the measuring).

This module is the one source of truth for where every marker is. The printable pieces
(scan_rig_parts) and the photo measuring (scan.py) both read RIG, so they can't disagree.

Coordinates, mm: the origin is the middle of the floor's top surface, X to the right,
Y to the back, Z up. The back wall's inner face is the plane y = HALF, the left wall's is
x = -HALF. The plain (marker-free) floor where objects go is |x|, |y| <= CLEAR.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

VERSION = "LCR1"
FLOOR = 380.0                 # floor outer size
HALF = FLOOR / 2
SEAMS = (-95.0, 0.0, 95.0)    # floor tiles and wall pieces join here (4 x 4 tiles of 95 mm)
WALL_H = 160.0
MARKER = 32.0                 # marker side, black frame included (6 x 6 cells)
CELL = MARKER / 6
BAND_C = 166.0                # marker centres sit this far from the middle
ALONG = (-166.0, -119.0, -47.5, 47.5, 119.0, 166.0)   # clear of the seams
CLEAR = BAND_C - MARKER / 2 - 3.0                     # plain floor: |x|, |y| <= 147
WALL_ROW = WALL_H - 22.0      # wall markers: a row near the top ...
WALL_LOW = 90.0               # ... and one lower at each end
ARUCO = "DICT_4X4_1000"


@dataclass(frozen=True)
class Marker:
    id: int                   # ArUco id in DICT_4X4_1000
    surface: str              # "floor" | "back" | "left"
    center: tuple[float, float, float]
    corners: np.ndarray = field(compare=False)   # 4 x 3: ArUco order TL, TR, BR, BL

    def cells(self) -> np.ndarray:
        """6 x 6 booleans, True = white, row 0 at the marker's top."""
        return marker_cells(self.id)


def _dict():
    import cv2

    return cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, ARUCO))


@lru_cache(maxsize=None)
def marker_cells(mid: int) -> np.ndarray:
    import cv2

    img = cv2.aruco.generateImageMarker(_dict(), mid, 6)
    return img > 127


def _printable(cells: np.ndarray) -> bool:
    """No two cells of one colour meeting only at a corner: those print as knife-edge
    points in the inlay. Also skip near-blank markers (too few white cells)."""
    for r in range(5):
        for c in range(5):
            a, b, d, e = cells[r, c], cells[r, c + 1], cells[r + 1, c], cells[r + 1, c + 1]
            if a == e and b == d and a != b:
                return False
    # every black cell joins the black frame (the black plate behind is cut through where
    # the marker is white, so a lone black cell would be a loose crumb)
    seen = {(r, c) for r in range(6) for c in range(6) if r in (0, 5) or c in (0, 5)}
    todo = list(seen)
    while todo:
        r, c = todo.pop()
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            q = (r + dr, c + dc)
            if 0 <= q[0] < 6 and 0 <= q[1] < 6 and q not in seen and not cells[q]:
                seen.add(q)
                todo.append(q)
    if any(not cells[r, c] and (r, c) not in seen for r in range(6) for c in range(6)):
        return False
    return 4 <= cells.sum() <= 12


@lru_cache(maxsize=None)
def _ids(n: int) -> tuple[int, ...]:
    out = []
    for mid in range(1000):
        if _printable(marker_cells(mid)):
            out.append(mid)
            if len(out) == n:
                return tuple(out)
    raise RuntimeError("not enough printable markers")


def _square(center, right, up, s=MARKER) -> np.ndarray:
    c, r, u = (np.asarray(v, float) for v in (center, right, up))
    h = s / 2
    return np.array([c - r * h + u * h, c + r * h + u * h, c + r * h - u * h, c - r * h - u * h])


@lru_cache(maxsize=None)
def _layout() -> tuple[Marker, ...]:
    spots = []
    # floor: a ring of markers around the plain middle, read from the front (up = +Y)
    ring = []
    for a in ALONG:
        ring.append((a, -BAND_C))
        ring.append((a, BAND_C))
    for a in ALONG[1:-1]:
        ring.append((-BAND_C, a))
        ring.append((BAND_C, a))
    for x, y in sorted(ring, key=lambda p: (p[1], p[0])):
        spots.append(("floor", (x, y, 0.0), (1, 0, 0), (0, 1, 0)))
    # back wall (inner face y = HALF), read from the front: right = +X, up = +Z
    for a in ALONG:
        spots.append(("back", (a, HALF, WALL_ROW), (1, 0, 0), (0, 0, 1)))
    for a in (ALONG[0], ALONG[-1]):
        spots.append(("back", (a, HALF, WALL_LOW), (1, 0, 0), (0, 0, 1)))
    # left wall (inner face x = -HALF), read from the right side: right = +Y, up = +Z
    for a in ALONG:
        spots.append(("left", (-HALF, a, WALL_ROW), (0, 1, 0), (0, 0, 1)))
    for a in (ALONG[0], ALONG[-1]):
        spots.append(("left", (-HALF, a, WALL_LOW), (0, 1, 0), (0, 0, 1)))
    ids = _ids(len(spots))
    return tuple(Marker(i, s, tuple(map(float, c)), _square(c, r, u))
                 for i, (s, c, r, u) in zip(ids, spots))


class _Rig:
    """RIG.markers, RIG.by_id, RIG.planes (for the plain areas photos are read in)."""

    @property
    def markers(self) -> tuple[Marker, ...]:
        return _layout()

    @property
    def by_id(self) -> dict[int, Marker]:
        return {m.id: m for m in _layout()}

    @property
    def plain(self) -> dict[str, np.ndarray]:
        """The marker-free areas where an object's outline is read, as 3D polygons."""
        c, h, t = CLEAR, HALF, WALL_ROW - MARKER / 2 - 3
        return {
            "floor": np.array([[-c, -c, 0], [c, -c, 0], [c, c, 0], [-c, c, 0]], float),
            "back": np.array([[-c, h, 0], [c, h, 0], [c, h, t], [-c, h, t]], float),
            "left": np.array([[-h, -c, 0], [-h, c, 0], [-h, c, t], [-h, -c, t]], float),
        }

    @property
    def surfaces(self) -> dict[str, np.ndarray]:
        """The whole floor and walls (anything outside them in a photo is the room)."""
        h, w = HALF, WALL_H
        return {
            "floor": np.array([[-h, -h, 0], [h, -h, 0], [h, h, 0], [-h, h, 0]], float),
            "back": np.array([[-h, h, 0], [h, h, 0], [h, h, w], [-h, h, w]], float),
            "left": np.array([[-h, -h, 0], [-h, h, 0], [-h, h, w], [-h, -h, w]], float),
        }


RIG = _Rig()

__all__ = ["RIG", "Marker", "marker_cells", "CLEAR", "HALF", "FLOOR", "WALL_H", "MARKER",
           "VERSION"]


# --- the printable rig -------------------------------------------------------------------
#
# White pieces (one plate colour) and black pieces (another), no AMS needed. Each marker
# is inlaid in three layers so both colours come out flush and every piece is one solid:
# the white floor/wall has a window the marker's black square pokes up through; below it,
# a black plate carries that square (with holes where the marker is white); below that, a
# white plate's posts fill those holes. The black and white plates press in from behind.

FLOOR_T = 6.0         # floor thickness (top surface at z = 0)
WALL_T = 8.0          # wall thickness
INLAY_BASE = 1.2      # thickness of each marker plate behind the surface
INLAY_MARGIN = 3.0    # how far the marker plates reach past the marker
WHITE = "#F2F2EE"
BLACK = "#1E1E1E"
POST = 24.0           # mast and stand posts, square
TENON = 12.0          # square tenons between post pieces
DOVE = (8.0, 11.6, 6.0)          # dovetail neck, wide end, depth (rig joints)
SHOE = (16.0, 22.0, 6.0, 40.0)   # the phone clamp's dock dovetail: neck, wide, depth, length


def _frame(center, right, up):
    from build123d import Location, Plane

    r = np.asarray(right, float)
    u = np.asarray(up, float)
    return Plane(origin=tuple(center), x_dir=tuple(r), z_dir=tuple(np.cross(r, u))).location


def _surface_frame(m: Marker):
    tl, tr, br, bl = m.corners
    return _frame(m.center, tr - tl, tl - bl)


def _cells_face(cells: np.ndarray, white: bool, grow: float):
    """The marker's white (or black) cells as one 2D face, in the marker's own frame
    (x right, y up, centred), grown by `grow` (negative shrinks)."""
    from build123d import Kind, Pos, Rectangle, offset

    c = CELL
    face = None
    for r in range(6):
        for k in range(6):
            if bool(cells[r, k]) != white:
                continue
            sq = Pos(-MARKER / 2 + (k + 0.5) * c, MARKER / 2 - (r + 0.5) * c) * Rectangle(c, c)
            face = sq if face is None else face + sq
    if face is None:
        return None
    if grow:
        face = offset(face, grow, kind=Kind.INTERSECTION)
    return face


def _inlay(m: Marker, t: float, clr: float):
    """(cut, black piece, white piece) for one marker in a surface `t` thick, in place."""
    from build123d import Box, Pos, extrude

    loc = _surface_frame(m)
    win_d = t - 2 * INLAY_BASE                       # window depth (black square's height)
    side = MARKER + 2 * INLAY_MARGIN
    cut = Pos(0, 0, -win_d / 2 + 0.01) * Box(MARKER + 2 * clr, MARKER + 2 * clr, win_d + 0.02)
    cut += Pos(0, 0, -t + INLAY_BASE - 0.01) * Box(side + 2 * clr, side + 2 * clr,
                                                   2 * INLAY_BASE + 0.02)
    black = Pos(0, 0, -win_d - INLAY_BASE / 2) * Box(side, side, INLAY_BASE)
    black += Pos(0, 0, -win_d / 2) * Box(MARKER, MARKER, win_d)
    holes = _cells_face(m.cells(), True, clr)
    white = Pos(0, 0, -t + INLAY_BASE / 2) * Box(side, side, INLAY_BASE)
    if holes is not None:
        black -= Pos(0, 0, -t) * extrude(holes, t + 1)
        posts = _cells_face(m.cells(), True, -clr)
        white += Pos(0, 0, -t + INLAY_BASE) * extrude(posts, t - INLAY_BASE)
    return loc * cut, loc * black, loc * white


def _dove(at, out, z0, z1, *, grow=0.0, size=DOVE):
    """A dovetail prism standing in Z: narrow end on the line through `at` (across
    `out`), flaring to the wide end `depth` along `out`."""
    from build123d import Polygon, Pos, extrude

    neck, wide, depth = size
    o = np.asarray(out, float) / np.linalg.norm(out)
    a = np.array([-o[1], o[0]])
    p0 = np.asarray(at, float)
    pts = [p0 - o * grow - a * (neck / 2 + grow), p0 - o * grow + a * (neck / 2 + grow),
           p0 + o * (depth + grow) + a * (wide / 2 + grow),
           p0 + o * (depth + grow) - a * (wide / 2 + grow)]
    return Pos(0, 0, z0) * extrude(Polygon(*[tuple(p) for p in pts], align=None), z1 - z0,
                                   dir=(0, 0, 1))


def _recess_boxes(surface: str, grow: float = 2.0):
    """Marker plate footprints on a surface, for keeping joints clear of them."""
    out = []
    h = MARKER / 2 + INLAY_MARGIN + grow
    for m in RIG.markers:
        if m.surface == surface:
            out.append((np.asarray(m.center), h))
    return out


def _clear_of(surface: str, pts) -> bool:
    for c, h in _recess_boxes(surface):
        for p in pts:
            q = np.asarray(p, float)
            if surface == "floor" and abs(q[0] - c[0]) < h and abs(q[1] - c[1]) < h:
                return False
    return True


@dataclass
class RigPart:
    name: str
    shape: object
    color: str
    orientation: tuple[float, float, float] | None = None


def _floor(clr: float, slide: float) -> tuple[list[RigPart], list[RigPart]]:
    from build123d import Box, Pos

    slab = Pos(0, 0, -FLOOR_T / 2) * Box(FLOOR, FLOOR, FLOOR_T)
    inlays = []
    for m in RIG.markers:
        if m.surface != "floor":
            continue
        cut, b, w = _inlay(m, FLOOR_T, clr)
        slab -= cut
        inlays.append((m, b, w))
    edges = (-HALF,) + SEAMS + (HALF,)
    tiles = {}
    for i in range(4):
        for j in range(4):
            x0, x1, y0, y1 = edges[i], edges[i + 1], edges[j], edges[j + 1]
            box = Pos((x0 + x1) / 2, (y0 + y1) / 2, -FLOOR_T / 2) * Box(x1 - x0, y1 - y0, FLOOR_T)
            tiles[(i, j)] = slab & box
    z0, z1 = -FLOOR_T, 0.0
    # tile to tile: one dovetail per shared edge, placed clear of the marker plates
    for i in range(4):
        for j in range(4):
            for di, dj in ((1, 0), (0, 1)):
                a, b = (i, j), (i + di, j + dj)
                if b not in tiles:
                    continue
                if di:          # seam x = edges[i + 1], along y
                    x = edges[i + 1]
                    spans = [(x, edges[j] + (edges[j + 1] - edges[j]) * f) for f in (0.5, 0.3, 0.7)]
                    dirs = [(1, 0), (-1, 0)]
                else:
                    y = edges[j + 1]
                    spans = [(edges[i] + (edges[i + 1] - edges[i]) * f, y) for f in (0.5, 0.3, 0.7)]
                    dirs = [(0, 1), (0, -1)]
                done = False
                for at in spans:
                    for d in dirs:
                        far = np.asarray(at) + np.asarray(d) * (DOVE[2] + 2)
                        side = np.array([-d[1], d[0]]) * (DOVE[1] / 2 + 2)
                        if not _clear_of("floor", [far + side, far - side, np.asarray(at) + side,
                                                   np.asarray(at) - side]):
                            continue
                        # the tongue grows from the tile behind `at`, into the one ahead
                        src, dst = (a, b) if (d[0] + d[1]) > 0 else (b, a)
                        tiles[src] = tiles[src] + _dove(at, d, z0, z1)
                        tiles[dst] = tiles[dst] - _dove(at, d, z0 - 1, z1 + 1, grow=clr)
                        done = True
                        break
                    if done:
                        break
                if not done:
                    raise RuntimeError(f"no room for a joint between tiles {a} and {b}")
    # outer edges: tongues the walls and camera stands slide down onto
    for (i, j), t in list(tiles.items()):
        for at, d in _edge_tongues(i, j, edges):
            tiles[(i, j)] = tiles[(i, j)] + _dove(at, d, z0, z1)
    whites = [RigPart(f"floor_{i + 1}{'ABCD'[j]}", tiles[(i, j)], WHITE, (180, 0, 0))
              for j in range(4) for i in range(4)]
    marks = []
    for m, b, w in inlays:
        marks.append(RigPart(f"marker_{m.id}_black", b, BLACK))
        marks.append(RigPart(f"marker_{m.id}_white", w, WHITE))
    return whites, marks


EDGE_AT = (-142.5, -47.5, 47.5, 142.5)    # where the floor's outer edge has tongues


def _edge_tongues(i: int, j: int, edges) -> list[tuple[tuple[float, float], tuple[int, int]]]:
    out = []
    for a in EDGE_AT:
        if j == 3 and edges[i] < a < edges[i + 1]:
            out.append(((a, HALF), (0, 1)))
        if j == 0 and edges[i] < a < edges[i + 1]:
            out.append(((a, -HALF), (0, -1)))
        if i == 0 and edges[j] < a < edges[j + 1]:
            out.append(((-HALF, a), (-1, 0)))
        if i == 3 and edges[j] < a < edges[j + 1]:
            out.append(((HALF, a), (1, 0)))
    return out


def _wall(which: str, clr: float, slide: float) -> tuple[list[RigPart], list[RigPart]]:
    """The back wall (inner face y = HALF) or left wall (inner face x = -HALF), in pieces
    joined by dovetails, with slots for the floor's edge tongues."""
    from build123d import Box, Pos, Rot

    z0, z1 = -FLOOR_T, WALL_H
    if which == "back":
        wall = Pos((-HALF - WALL_T + HALF) / 2, HALF + WALL_T / 2, (z0 + z1) / 2) * Box(
            FLOOR + WALL_T, WALL_T, z1 - z0)
        for a in EDGE_AT:
            wall -= _dove((a, HALF), (0, 1), z0 - 1, 0.0 + clr, grow=clr)
    else:
        wall = Pos(-HALF - WALL_T / 2, 0, (z0 + z1) / 2) * Box(WALL_T, FLOOR, z1 - z0)
        for a in EDGE_AT:
            wall -= _dove((-HALF, a), (-1, 0), z0 - 1, 0.0 + clr, grow=clr)
    inlays = []
    for m in RIG.markers:
        if m.surface != which:
            continue
        cut, b, w = _inlay(m, WALL_T, clr)
        wall -= cut
        inlays.append((m, b, w))
    # mast rails on the back wall's outer face
    if which == "back":
        for x in (-15.0, 15.0):
            wall += _dove((x, HALF + WALL_T), (0, 1), 0.0, 150.0, size=(8.0, 11.6, 5.0))
    lo = -HALF - WALL_T if which == "back" else -HALF
    edges = (lo,) + SEAMS + (HALF,)
    pieces = []
    for k in range(4):
        a0, a1 = edges[k], edges[k + 1]
        if which == "back":
            box = Pos((a0 + a1) / 2, HALF + WALL_T / 2 + 5, (z0 + z1) / 2) * Box(a1 - a0, WALL_T + 10, z1 - z0)
        else:
            box = Pos(-HALF - WALL_T / 2, (a0 + a1) / 2, (z0 + z1) / 2) * Box(WALL_T, a1 - a0, z1 - z0)
        pieces.append(wall & box)
    # piece to piece: dovetails flaring in the wall's plane, through its thickness, so the
    # pieces slide together face-on and lock in both directions along the wall
    for k, s in enumerate(SEAMS):
        for zc in (30.0, 95.0):
            neck, wide, depth = DOVE

            def prism(g: float, s=s, zc=zc, neck=neck, wide=wide, depth=depth):
                from build123d import Polygon, extrude

                pts = [(s - g, zc - neck / 2 - g), (s - g, zc + neck / 2 + g),
                       (s + depth + g, zc + wide / 2 + g), (s + depth + g, zc - wide / 2 - g)]
                body = extrude(Polygon(*pts, align=None), WALL_T + 0.02, dir=(0, 0, 1))
                # XY (x along the wall, y = height) -> the back wall's XZ, through its
                # thickness; the left wall is the back wall turned a quarter about Z
                body = Pos(0, HALF + WALL_T + 0.01, 0) * Rot(90, 0, 0) * body
                return body if which == "back" else Rot(0, 0, 90) * body
            pieces[k] = pieces[k] + (prism(0.0) & _slab_of(which))
            pieces[k + 1] = pieces[k + 1] - prism(clr)
    rot = (90, 0, 0) if which == "back" else (0, 90, 0)
    whites = [RigPart(f"{which}_wall_{k + 1}", p, WHITE, rot) for k, p in enumerate(pieces)]
    mrot = (-90, 0, 0) if which == "back" else (0, -90, 0)
    marks = []
    for m, b, w in inlays:
        marks.append(RigPart(f"marker_{m.id}_black", b, BLACK, mrot))
        marks.append(RigPart(f"marker_{m.id}_white", w, WHITE, mrot))
    return whites, marks


def _slab_of(which: str):
    from build123d import Box, Pos

    if which == "back":
        return Pos(0, HALF + WALL_T / 2, WALL_H / 2) * Box(FLOOR * 2, WALL_T, WALL_H * 2)
    return Pos(-HALF - WALL_T / 2, 0, WALL_H / 2) * Box(WALL_T, FLOOR * 2, WALL_H * 2)



def _along_x():
    from build123d import Plane

    return Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0)).location




def _post(x, y, z0, z1, *, tenon_top=True, socket_bottom=True, clr=0.1):
    """A square post piece with a tenon on top and a socket underneath."""
    from build123d import Box, Pos

    p = Pos(x, y, (z0 + z1) / 2) * Box(POST, POST, z1 - z0)
    if tenon_top:
        p += Pos(x, y, z1 + 7.5) * Box(TENON, TENON, 15)
    if socket_bottom:
        p -= Pos(x, y, z0 + 8) * Box(TENON + 2 * clr, TENON + 2 * clr, 16)
    return p


def _head(center, look, mount, clr: float, diamond: bool = False):
    """A dock: a block with the dovetail channel the phone clamp's tongue slides into
    (facing `look`, the way the camera will look), closed at one end, and a socket that a
    post's or the arm's tenon goes into, along `mount` (from the dock toward its support).
    `diamond` turns the socket 45 degrees on its axis, for a dock that prints tilted
    against its socket (a square hole tilted 50 degrees has a 50-degree ceiling; as a
    diamond, its two ceiling faces are 33 degrees). Returns (part, socket mouth point, in world coordinates)."""
    from build123d import Box, Location, Plane, Polygon, Pos, extrude

    neck, wide, depth, length = SHOE
    lx, ly, lz = length + 6, 40.0, 26.0
    block = Pos(0, 0, lz / 2) * Box(lx, ly, lz)
    # the channel the clamp's tongue slides into: narrow at the face, wider inside, open
    # at +X, closed at -X (the stop the clamp's end rests on)
    pts = [(-neck / 2 - clr, 0), (neck / 2 + clr, 0), (wide / 2 + clr, -depth - clr),
           (-wide / 2 - clr, -depth - clr)]
    chan = Pos(-lx / 2 + 6, 0, lz + 0.01) * _along_x() * extrude(Polygon(*pts, align=None),
                                                                  length + 1, dir=(0, 0, 1))
    local = block - chan
    z = np.asarray(look, float) / np.linalg.norm(look)
    x = np.cross((0, 0, 1), z) if abs(z[2]) < 0.9 else np.array([1.0, 0, 0])
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    loc = Plane(origin=tuple(center), x_dir=tuple(x), z_dir=tuple(z)).location
    part = loc * local
    # the socket: along `mount`, from where that line leaves the block, 15 mm in
    m = np.asarray(mount, float) / np.linalg.norm(mount)
    ml = np.array([m @ x, m @ y, m @ z])
    c0 = np.array([0, 0, lz / 2])
    half = np.array([lx / 2, ly / 2, lz / 2])
    t = min((half[i] * np.sign(ml[i])) / ml[i] for i in range(3) if abs(ml[i]) > 1e-6)
    mouth_l = c0 + ml * t
    mouth = np.asarray(center) + mouth_l[0] * x + mouth_l[1] * y + mouth_l[2] * z
    sock = Box(TENON + 2 * clr, TENON + 2 * clr, 26)      # 16 deep, and through a tilted face
    up = -m
    ax = np.cross((0, 0, 1), up) if abs(up[2]) < 0.9 else np.array([1.0, 0, 0])
    ax /= np.linalg.norm(ax)
    if diamond:
        ax = (ax + np.cross(up, ax)) / np.sqrt(2)
    frame = Plane(origin=tuple(mouth + up * 3.0), x_dir=tuple(ax),
                  z_dir=tuple(up)).location
    return part - frame * sock, mouth


def _place(part, center, look):
    """Turn a receiver built facing +Z so its tongue faces `look`, centred at `center`."""
    from build123d import Location, Plane

    z = np.asarray(look, float)
    z /= np.linalg.norm(z)
    x = np.cross((0, 0, 1), z) if abs(z[2]) < 0.9 else np.array([1.0, 0, 0])
    x /= np.linalg.norm(x)
    return Plane(origin=tuple(center), x_dir=tuple(x), z_dir=tuple(z)).location * part


def _clamp(clr: float, width: float = 80.0):
    """A screw clamp for any phone in its case (60-100 mm wide, up to 22 mm thick).

    The phone's screen rests on a bar; a fixed jaw and a sliding jaw grip its edges, with
    45-degree lips over the back edges so it can't drop out of the top dock; a thumbscrew
    pushes the sliding jaw. A dovetail tongue under the bar slides into the docks (it
    runs the bar's whole length, so the body prints standing on it). Everything prints without supports: the bar's underside is chamfered at 45
    degrees (the sliding jaw hooks under those chamfers), and the lips are 45-degree
    wedges. Returns (body, jaw, screw), bar along X, phone above, at a phone `width`."""
    from build123d import Box, Cylinder, Polygon, Pos, Rot, extrude

    from .threads import threaded_rod, tap

    bw, bt, ch = 30.0, 10.0, 7.0        # bar width, thickness, underside chamfer
    neck, wide, depth, length = SHOE
    x0, x1 = -60.0, 70.0

    def bar_profile(g: float = 0.0):
        # cross-section in (y, z): flat bottom |y| <= neck/2, 45 deg up to the sides
        n = neck / 2
        return [(-n - g, -g), (n + g, -g), (bw / 2 + g, ch - g * 0.41), (bw / 2 + g, bt + g),
                (-bw / 2 - g, bt + g), (-bw / 2 - g, ch - g * 0.41)]

    def along(pts, xa, xb):
        return Pos(xa, 0, 0) * _along_x() * extrude(Polygon(*pts, align=None), xb - xa,
                                                     dir=(0, 0, 1))

    def jaw_upright(xi: float, sign: int):
        """An upright 6 thick with its inner face at xi (sign: +1 = phone toward +X), and a
        45-degree lip over the phone's back edge."""
        up = Pos(xi - sign * 3, 0, bt + 14) * Box(6, bw, 28)
        # lip: a wedge in (x, z), 3 mm over the phone, flat on top, 45 deg underneath
        tri = [(xi, bt + 28), (xi + sign * 3.5, bt + 28), (xi, bt + 28 - 3.5)]
        lip = Pos(0, -bw / 2, 0) * Rot(90, 0, 0) * extrude(Polygon(*tri, align=None), bw,
                                                          dir=(0, 0, -1))
        return up + lip

    body = along(bar_profile(), x0, x1)
    body += jaw_upright(-54.0, +1)                                   # fixed jaw
    body += Pos(64, 0, bt + 9) * Box(10, bw, 18)                     # screw block
    body = tap(body, Pos(69, 0, bt + 8) * Rot(0, 90, 0), "M10", depth=10)
    # the dock tongue, the bar's whole length so the bar prints standing on it (nothing
    # hangs over the bed); the fixed-jaw end slides into the docks
    tpts = [(-neck / 2, 0), (neck / 2, 0), (wide / 2, -depth), (-wide / 2, -depth)]
    body += along(tpts, x0, x1)
    xj = -54.0 + width                    # the jaw's inner face at the phone's far edge
    # sliding jaw: a sleeve over the bar that hooks under its chamfers. Its roof is a
    # 45-degree gable inside and out, so it needs no bridge; it bears on the bar's top
    # edges.
    g, ow = 0.3, bw / 2 + 2.4
    jaw = Pos(xj + 7, 0, (bt + 2.4) / 2) * Box(14, 2 * ow, bt + 2.4)
    jaw += along([(-ow, bt + 2.4), (ow, bt + 2.4), (0, bt + 2.4 + ow)], xj, xj + 14)
    jaw += jaw_upright(xj, -1)
    jaw -= along(bar_profile(g), xj - 1, xj + 16)
    jaw -= along([(-bw / 2 - g, bt + g), (bw / 2 + g, bt + g), (0, bt + g + bw / 2 + g)],
                 xj - 1, xj + 16)
    jaw -= Pos(xj + 7, 0, 0) * Box(16, neck + 2 * g, 1.0)          # open under the bar
    # thumbscrew: M10 with a knob. Its tip starts a whole number of turns from where the
    # tapped thread starts, turned half a turn, so the threads mesh as modelled.
    tip = 59 - 1.5 * round((59 - (xj + 6)) / 1.5)
    screw = threaded_rod("M10", length=60)
    screw += Pos(0, 0, 60) * Cylinder(11, 10, align=None)
    screw = Pos(tip, 0, bt + 8) * Rot(0, 90, 0) * Rot(0, 0, 180) * screw
    return body, jaw, screw


def _tenon(mouth, out, length=15.0, diamond: bool = False):
    """A square tenon from `mouth` pointing along `out` (into a dock's socket); `diamond`
    matches a diamond socket."""
    from build123d import Box, Plane

    o = np.asarray(out, float) / np.linalg.norm(out)
    ax = np.cross((0, 0, 1), o) if abs(o[2]) < 0.9 else np.array([1.0, 0, 0])
    ax = ax / np.linalg.norm(ax)
    if diamond:
        ax = (ax + np.cross(o, ax)) / np.sqrt(2)
    return Plane(origin=tuple(np.asarray(mouth) + o * (length / 2 - 0.5)),
                 x_dir=tuple(ax / np.linalg.norm(ax)), z_dir=tuple(o)).location * \
        Box(TENON, TENON, length)


# Where the docks hold the phone (roughly: the scan measures the real camera every time).
TOP_DOCK = ((0.0, 64.0, 428.0), (0.0, 0.0, -1.0))           # under the arm, looking down
FRONT_DOCK = ((0.0, -282.0, 205.0), (0.0, 0.766, -0.643))   # 40 degrees down at the stage
SIDE_DOCK = ((303.0, 0.0, 96.0), (-1.0, 0.0, 0.0))          # level, at object height


def _stands(clr: float, slide: float) -> list[RigPart]:
    """The mast (top dock), the front stand and the side stand."""
    from build123d import Box, Pos

    parts = []
    # mast bracket: slides down the two rails on the back wall's outer face
    y0, y1 = HALF + WALL_T + 0.1, HALF + WALL_T + 24.0
    zc = (y0 + y1) / 2
    brk = Pos(0, zc, 79) * Box(64, y1 - y0, 158)
    for x in (-15.0, 15.0):
        brk -= _dove((x, HALF + WALL_T), (0, 1), -1, 150.0 + slide, grow=slide,
                     size=(8.0, 11.6, 5.0))
    brk += Pos(0, zc, 158 + 7.5) * Box(TENON, TENON, 15)
    parts.append(RigPart("mast_bracket", brk, WHITE))
    mast_top = 428.0
    seams = [158.0, 293.0, mast_top]
    for k in range(2):
        parts.append(RigPart(f"mast_{k + 1}", _post(0, zc, seams[k], seams[k + 1], clr=clr),
                             WHITE))
    # arm over the stage, and the top dock under its far end
    head, mouth = _head(TOP_DOCK[0], TOP_DOCK[1], (0, 0, 1), clr)
    arm_y0 = mouth[1] - POST / 2
    arm = Pos(0, (arm_y0 + zc + POST / 2) / 2, mast_top + POST / 2) * Box(
        POST, zc + POST / 2 - arm_y0, POST)
    arm -= Pos(0, zc, mast_top + 8 - 0.01) * Box(TENON + 2 * clr, TENON + 2 * clr, 16)
    arm += _tenon((mouth[0], mouth[1], mast_top), (0, 0, -1), length=mast_top - mouth[2] + 15)
    parts.append(RigPart("mast_arm", arm, WHITE, (180, 0, 0)))       # tenon up
    parts.append(RigPart("dock_top", head, WHITE, (180, 0, 0)))      # docks print tongue up
    # front stand: a base that slides down onto the floor's front edge tongues, a post,
    # and the dock looking down at the stage
    base = Pos(0, -HALF - 60.1, -FLOOR_T / 2) * Box(140, 120, FLOOR_T)
    for a in (-47.5, 47.5):
        base -= _dove((a, -HALF), (0, -1), -FLOOR_T - 1, 1, grow=slide)
    head, mouth = _head(FRONT_DOCK[0], FRONT_DOCK[1], (0, 0, -1), clr, diamond=True)
    px, py = mouth[0], mouth[1]
    base += Pos(px, py, 7.5) * Box(TENON, TENON, 15)
    parts.append(RigPart("front_base", base, WHITE))
    # the dock is tilted: stop the post below its lowest corner, and reach up with a
    # longer tenon
    drop = POST / 2 * 1.2 + 1
    post_top = mouth[2] - drop
    mid = post_top / 2
    parts.append(RigPart("front_post_1", _post(px, py, 0.0, mid, clr=clr), WHITE))
    parts.append(RigPart("front_post_2", _post(px, py, mid, post_top, tenon_top=False, clr=clr)
                         + _tenon((px, py, post_top), (0, 0, 1), 15 + drop, diamond=True), WHITE))
    parts.append(RigPart("dock_front", head, WHITE, (130, 0, 0)))
    # side stand: same, on the right edge, with a low dock looking straight across
    base = Pos(HALF + 70.1, 0, -FLOOR_T / 2) * Box(140, 140, FLOOR_T)
    for a in (-47.5, 47.5):
        base -= _dove((HALF, a), (1, 0), -FLOOR_T - 1, 1, grow=slide)
    head, mouth = _head(SIDE_DOCK[0], SIDE_DOCK[1], (0, 0, -1), clr)
    sx, sy = mouth[0], mouth[1]
    base += Pos(sx, sy, 7.5) * Box(TENON, TENON, 15)
    parts.append(RigPart("side_base", base, WHITE))
    parts.append(RigPart("side_post", _post(sx, sy, 0.0, mouth[2], tenon_top=False, clr=clr)
                         + _tenon((sx, sy, mouth[2]), (0, 0, 1)), WHITE))
    parts.append(RigPart("dock_side", head, WHITE, (0, 90, 0)))
    return parts


def scan_rig(*, clamp_width: float = 80.0) -> list[RigPart]:
    """Every printable piece of the scan rig, assembled in place. White pieces go on
    white plates, black on black (Scene(..., one_color_per_plate=True) lays them out
    that way); no AMS needed. See docs/scan-rig.md for printing and assembly."""
    from ..profiles import fit

    clr, slide = fit("snug"), fit("sliding")
    floor, fmarks = _floor(clr, slide)
    back, bmarks = _wall("back", clr, slide)
    left, lmarks = _wall("left", clr, slide)
    parts = floor + back + left + fmarks + bmarks + lmarks + _stands(clr, slide)
    body, jaw, screw = _clamp(slide, clamp_width)
    # the clamp is shown on the top dock, phone side down
    from build123d import Location, Plane

    c, look = TOP_DOCK
    z = -np.asarray(look, float)
    # slid on until its end meets the dock's stop
    stop_x = -(SHOE[3] + 6) / 2 + 6
    on_dock = Plane(origin=tuple(np.asarray(c) + np.asarray(look) * (26 + 0.1)
                                 + np.array([stop_x + 60.0 + 0.3, 0, 0])),
                    x_dir=(1, 0, 0), z_dir=tuple(-z)).location
    # shown upside down on the dock; printed the right way up (tongue and sleeve down)
    parts += [RigPart("clamp_body", on_dock * body, WHITE, (180, 0, 0)),
              RigPart("clamp_jaw", on_dock * jaw, WHITE, (180, 0, 0)),
              RigPart("clamp_screw", on_dock * screw, WHITE, (0, 90, 0))]
    return parts


def scan_rig_bodies(*, clamp_width: float = 80.0, white: str = WHITE, black: str = BLACK):
    """scan_rig() as Bodies for a Scene: white on filament 1, black on filament 2, each
    piece its own object lying the way it prints. Use with one_color_per_plate=True."""
    from ..api import Body

    out = []
    for p in scan_rig(clamp_width=clamp_width):
        dark = p.color == BLACK
        out.append(Body(p.shape, name=p.name, color=black if dark else white,
                        filament=2 if dark else 1, group=p.name, orientation=p.orientation))
    return out


__all__ += ["scan_rig", "scan_rig_bodies", "RigPart", "TOP_DOCK", "FRONT_DOCK", "SIDE_DOCK"]
