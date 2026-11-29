"""Put features on existing geometry without calculating positions by hand.

    base_top = face(part, "+Z", "largest")      # pick a face by what it faces
    part -= on(base_top, at=(10, 0)) * hole(screw="M3", through=True)

`at=(right, up)` is measured from the face's centre as you'd see it looking straight
at the face from outside the part: "up" is world +Z on side faces; on faces pointing
up or down, "right" is world +X.
"""

from __future__ import annotations

from build123d import Face, GeomType, Location, Plane, Vector

_DIRS = {
    "+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0),
    "-Y": (0, -1, 0), "+Z": (0, 0, 1), "-Z": (0, 0, -1),
}
_PICKS = ("largest", "smallest", "outermost", "innermost")


def _frame(face: Face) -> tuple[Vector, Vector, Vector]:
    n = Plane(face).z_dir
    world_up = Vector(0, 0, 1)
    if abs(n.dot(world_up)) > 0.999:  # face points up or down
        x = Vector(1, 0, 0)
        y = n.cross(x)
    else:
        x = world_up.cross(n).normalized()
        y = n.cross(x)
    return x, y, n


def on(face: Face, at: tuple[float, float] = (0.0, 0.0), *, spin: float = 0.0) -> Location:
    """A location on a flat face with +Z pointing out of the part.

    Tools from printwright (hole, insert_hole, nut_trap) point down -Z, so
    `part -= on(f) * hole(...)` cuts *into* the face. `spin` rotates about the normal
    in degrees (useful for nut traps and slots).
    """
    if not isinstance(face, Face):
        raise TypeError(
            f"on() needs a Face, e.g. face(part, '+Z', 'largest'); got {type(face).__name__}"
        )
    if face.geom_type != GeomType.PLANE:
        raise ValueError(
            f"on() needs a flat face; this one is {face.geom_type.name.lower()}. "
            "Pick a planar face, or place with Pos()/Rot() directly."
        )
    x, y, n = _frame(face)
    origin = face.center() + x * at[0] + y * at[1]
    loc = Location(Plane(origin=origin, x_dir=x, z_dir=n))
    if spin:
        loc = loc * Location((0, 0, 0), (0, 0, spin))
    return loc


def face(shape, facing: str = "+Z", pick: str = "largest") -> Face:
    """Pick one flat face of `shape` by the direction it faces.

    facing: "+X" "-X" "+Y" "-Y" "+Z" "-Z"
    pick:   "largest" / "smallest" (by area),
            "outermost" / "innermost" (furthest / nearest along `facing`)
    """
    if facing not in _DIRS:
        raise ValueError(f"facing must be one of {list(_DIRS)}, got {facing!r}")
    if pick not in _PICKS:
        raise ValueError(f"pick must be one of {list(_PICKS)}, got {pick!r}")
    d = Vector(*_DIRS[facing])
    cands = [
        f for f in shape.faces()
        if f.geom_type == GeomType.PLANE and Plane(f).z_dir.dot(d) > 0.999
    ]
    if not cands:
        raise ValueError(f"no flat face points {facing}")
    if pick in ("largest", "smallest"):
        cands.sort(key=lambda f: f.area)
    else:
        cands.sort(key=lambda f: f.center().dot(d))
    return cands[-1] if pick in ("largest", "outermost") else cands[0]


def top(shape) -> Face:
    """The highest upward-facing flat face."""
    return face(shape, "+Z", "outermost")


def bottom(shape) -> Face:
    """The lowest downward-facing flat face — what sits on the bed."""
    return face(shape, "-Z", "outermost")


__all__ = ["on", "face", "top", "bottom"]
