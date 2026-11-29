"""Geometry fixes for overhangs that orientation alone can't solve.

For each face that still needs support we work out what it is and suggest what an
experienced designer would do, as a line of code using a selector (so it survives
parameter changes). Every suggested line is test-run on the shape before it's offered.

  round hole lying sideways     part -= teardrop(face, up=...)
  ledge / shelf off a wall      part = chamfer(<inside corner edge>, d)   (a 45 deg gusset)
  rounded bottom edge           suggestion: chamfer instead of fillet
  anything else                 suggestion: allow supports there, or split the part
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from build123d import GeomType, Plane, Vector

from ..lib.selectors import edge_selector, face_selector


@dataclass
class Fix:
    body: str
    face: int
    kind: str  # "teardrop" | "gusset" | "bottom_fillet" | "manual"
    description: str
    code: str | None = None  # a line to add before `return`, or None for advice only

    def to_dict(self) -> dict:
        return asdict(self)


def _vec(v) -> np.ndarray:
    return np.array([v.X, v.Y, v.Z], float)


def _fmt_up(up: np.ndarray) -> str:
    if np.allclose(up, (0, 0, 1), atol=1e-6):
        return ""
    vals = [0.0 if abs(c) < 1e-9 else round(float(c), 4) for c in up]
    return ", up=(" + ", ".join(f"{c:g}" for c in vals) + ")"


def _is_hole(face) -> bool:
    """A cylinder whose surface normal points towards its axis (material outside)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    cyl = BRepAdaptor_Surface(face.wrapped).Cylinder()
    ax = cyl.Axis()
    o = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
    a = np.array([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
    c = _vec(face.center())
    radial = (c - o) - a * np.dot(c - o, a)
    return float(np.dot(_vec(face.normal_at(face.center())), radial)) < 0


def _axis(face) -> np.ndarray:
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    d = BRepAdaptor_Surface(face.wrapped).Cylinder().Axis().Direction()
    return np.array([d.X(), d.Y(), d.Z()])


def _gusset(shape, face, up: np.ndarray, var: str) -> tuple[str, str] | None:
    """A ledge's underside meeting a wall in an inside corner -> chamfer that corner."""
    n_f = _vec(Plane(face).z_dir)
    best = None
    for edge in face.edges():
        if edge.geom_type != GeomType.LINE:
            continue
        for g in shape.faces():
            if g.geom_type != GeomType.PLANE or g.is_same(face):
                continue
            if not any(e.is_same(edge) for e in g.edges()):
                continue
            n_g = _vec(Plane(g).z_dir)
            if abs(np.dot(n_g, up)) > 0.1:  # the other face must be a wall
                continue
            mid = _vec(edge.center())
            probe = mid + 0.05 * n_f - 0.05 * n_g
            if not shape.is_inside(Vector(*probe)):  # convex corner, not a ledge
                continue
            # how far the ledge sticks out, and how much wall is below the corner
            depth = max(np.dot(_vec(v) - mid, n_g) for v in face.vertices())
            below = max(np.dot(mid - _vec(v), up) for v in g.vertices())
            d = 0.95 * min(depth, below)
            if d < 0.5:
                continue
            if best is None or edge.length > best[0]:
                best = (edge.length, edge, d)
    if best is None:
        return None
    _, edge, d = best
    idx = next(i for i, e in enumerate(shape.edges()) if e.is_same(edge))
    sel = edge_selector(shape, idx, var)
    return (f"{var} = chamfer({sel}, {d:.2f})  # 45 deg gusset under the overhang",
            f"adds a 45 deg gusset ({d:.1f} mm) under the ledge so it grows out of the wall")


def suggest(shape, face_idx: int, body: str, var: str, up: np.ndarray,
            bed_height: float) -> Fix:
    """What to do about one overhanging face of a B-rep shape (model coordinates)."""
    face = shape.faces()[face_idx]
    sel = face_selector(shape, face_idx, var)
    gt = face.geom_type
    if gt == GeomType.CYLINDER and _is_hole(face) and abs(np.dot(_axis(face), up)) < 0.3:
        return Fix(body, face_idx, "teardrop",
                   "round hole lying sideways: a 45 deg teardrop top makes it print cleanly",
                   f"{var} -= teardrop({sel}{_fmt_up(up)})  # support-free hole")
    if gt == GeomType.PLANE and np.dot(_vec(Plane(face).z_dir), up) < -0.99:
        g = _gusset(shape, face, up, var)
        if g:
            return Fix(body, face_idx, "gusset", g[1], g[0])
    low = min(np.dot(_vec(v), up) for v in face.vertices()) if face.vertices() else 1e9
    if gt != GeomType.PLANE and low - bed_height < 0.2:
        return Fix(body, face_idx, "bottom_fillet",
                   "a rounded edge touching the bed overhangs; use chamfer() instead of "
                   "fillet() on bottom edges (45 deg prints cleanly)")
    return Fix(body, face_idx, "manual",
               "can't be fixed automatically: allow supports here, add a 45 deg slope "
               "underneath, or split the part")


def try_fix(shape, var: str, line: str) -> bool:
    """Does this fix line run, and leave a valid solid?"""
    import build123d as bd

    from .. import lib

    ns = {**vars(bd), **{k: getattr(lib, k) for k in lib.__all__}, var: shape}
    code = line.split("  #")[0]
    try:
        exec(code, ns)  # noqa: S102 - lines we generated ourselves
    except Exception:
        return False
    out = ns[var]
    return hasattr(out, "is_valid") and out.is_valid and len(out.solids()) >= 1
