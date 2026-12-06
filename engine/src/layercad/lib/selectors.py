"""Turn a picked face or edge into code that finds it again.

When you click a face in the viewer, or the AI asks which faces a part has, we hand back
a *selector*: a short build123d/layercad expression that resolves to that face. Code
written this way keeps working when dimensions change, unlike stored face numbers.
Every selector is checked by evaluating it before it's returned.
"""

from __future__ import annotations

from build123d import Axis, GeomType, Plane, Vector

from .place import _DIRS, face as _face


def _same(a, b) -> bool:
    return a.wrapped.IsSame(b.wrapped)


def _try(expr: str, shape, target, var: str) -> bool:
    import build123d as bd

    from . import place

    ns = {**vars(bd), "face": place.face, var: shape}
    try:
        got = eval(expr, ns)  # noqa: S307 - expressions we generated ourselves
    except Exception:
        return False
    return hasattr(got, "wrapped") and _same(got, target)


def _pt(v) -> str:
    return f"({v.X:.2f}, {v.Y:.2f}, {v.Z:.2f})"


def face_selector(shape, index: int, var: str = "part") -> str:
    target = shape.faces()[index]
    cands = []
    if target.geom_type == GeomType.PLANE:
        n = Plane(target).z_dir
        for name, d in _DIRS.items():
            if n.dot(Vector(*d)) > 0.999:
                for pick in ("largest", "outermost", "innermost", "smallest"):
                    cands.append(f'face({var}, "{name}", "{pick}")')
    for ax in ("Z", "X", "Y"):
        for k in (-1, 0):
            cands.append(f"{var}.faces().sort_by(Axis.{ax})[{k}]")
    gt = target.geom_type.name
    cands.append(f"{var}.faces().filter_by(GeomType.{gt}).sort_by(SortBy.AREA)[-1]")
    cands.append(f"{var}.faces().sort_by_distance({_pt(target.center())})[0]")
    for c in cands:
        if _try(c, shape, target, var):
            return c
    return f"{var}.faces()[{index}]"  # last resort; breaks if topology changes


def edge_selector(shape, index: int, var: str = "part") -> str:
    target = shape.edges()[index]
    cands = []
    if target.geom_type == GeomType.LINE:
        for ax in ("X", "Y", "Z"):
            d = target.tangent_at(0.5)
            if abs(d.dot(getattr(Axis, ax).direction)) > 0.999:
                cands.append(f"{var}.edges().filter_by(Axis.{ax})"
                             f".sort_by_distance({_pt(target.center())})[0]")
    cands.append(f"{var}.edges().sort_by_distance({_pt(target.center())})[0]")
    for c in cands:
        if _try(c, shape, target, var):
            return c
    return f"{var}.edges()[{index}]"


def _cyl_radius(f) -> float:
    """A cylindrical face's radius; build123d's f.radius is None for trimmed cylinders
    (faces left by cuts and splits)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    return BRepAdaptor_Surface(f.wrapped).Cylinder().Radius()


def describe_faces(shape, var: str = "part", limit: int = 60) -> list[dict]:
    out = []
    for i, f in enumerate(shape.faces()[:limit]):
        d = {"index": i, "type": f.geom_type.name.lower(), "area": round(f.area, 2),
             "center": [round(c, 2) for c in f.center()]}
        if f.geom_type == GeomType.PLANE:
            d["normal"] = [round(c, 3) for c in Plane(f).z_dir]
        elif f.geom_type == GeomType.CYLINDER:
            d["radius"] = round(_cyl_radius(f), 3)
        d["selector"] = face_selector(shape, i, var)
        out.append(d)
    return out


def describe_edges(shape, var: str = "part", limit: int = 80) -> list[dict]:
    out = []
    for i, e in enumerate(shape.edges()[:limit]):
        out.append({"index": i, "type": e.geom_type.name.lower(), "length": round(e.length, 2),
                    "center": [round(c, 2) for c in e.center()],
                    "selector": edge_selector(shape, i, var)})
    return out


__all__ = ["face_selector", "edge_selector", "describe_faces", "describe_edges", "_face"]
