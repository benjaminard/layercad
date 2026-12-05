"""The Scene: what every model returns, whatever language it was written in.

A Scene is a list of Bodies. Each Body is one printable piece with a name, a colour
and the filament slot it prints with. Checks, export, preview and the AI tools all
work on Scenes, so they work the same for build123d, OpenSCAD and imported meshes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

# A body's role in the slicer. "part" is normal printed geometry; a "modifier" changes
# settings inside its volume; the blockers/enforcers control supports there.
Role = Literal["part", "modifier", "support_blocker", "support_enforcer"]

DEFAULT_COLORS = ["#E8E8E8", "#D33A2C", "#2C6FD3", "#2CA35A", "#F2B705", "#8E44AD", "#222222"]


@dataclass(frozen=True)
class Swing:
    """How a hinged body moves: it turns about the axis through `origin` along
    `direction`, by any angle in `range` (degrees, right-hand rule, 0 = as modelled).

        Body(place * door, name="door", swing=place * hinge_swing(d=8, range=(0, 100)))

    The `swing` check turns the body through its range every `step` degrees and reports
    other bodies it runs into. Move a Swing exactly like the shape it belongs to:
    `Pos(...) * Rot(...) * swing`, and `swing.mirror(Plane.YZ)` where the shape is mirrored.
    """

    origin: tuple[float, float, float]
    direction: tuple[float, float, float]
    range: tuple[float, float] = (0.0, 90.0)
    step: float = 10.0

    def __post_init__(self) -> None:
        o = _vec(self.origin, "origin")
        d = _vec(self.direction, "direction")
        n = sum(c * c for c in d) ** 0.5
        if n < 1e-9:
            raise ValueError("Swing direction can't be zero; give the hinge axis, e.g. (1, 0, 0)")
        try:
            lo, hi = (float(v) for v in self.range)
        except (TypeError, ValueError):
            raise ValueError(f"Swing range must be (min, max) degrees, got {self.range!r}") from None
        if lo > hi:
            lo, hi = hi, lo
        if self.step <= 0:
            raise ValueError("Swing step must be positive (degrees)")
        object.__setattr__(self, "origin", o)
        object.__setattr__(self, "direction", tuple(c / n for c in d))
        object.__setattr__(self, "range", (lo + 0.0, hi + 0.0))  # no -0.0
        object.__setattr__(self, "step", float(self.step))

    def angles(self) -> list[float]:
        """The angles the check tries: every `step` from 0 out to both ends, ends included."""
        lo, hi = self.range
        out = {lo, hi}
        k = 1
        while k * self.step < max(abs(lo), abs(hi)):
            a = k * self.step
            out.update(x for x in (a, -a) if lo <= x <= hi)
            k += 1
        return sorted(round(a, 6) for a in out if a != 0)

    def moved(self, loc: Any) -> "Swing":
        """This swing moved by a build123d Location (so `Pos(...) * swing` works)."""
        from build123d import Location, Vector

        def at(p):
            return (loc * Location(Vector(*p))).position

        o = at(self.origin)
        tip = at(tuple(a + b for a, b in zip(self.origin, self.direction)))
        return Swing(tuple(o), tuple(tip - o), self.range, self.step)

    def mirror(self, about: Any) -> "Swing":
        """This swing mirrored over a build123d Plane. A mirror reverses the sense of
        rotation, so the range is negated too: a mirrored door still opens the same way."""
        po, n = tuple(about.origin), tuple(about.z_dir)

        def refl(v, base=(0.0, 0.0, 0.0)):
            rel = [a - b for a, b in zip(v, base)]
            k = 2 * sum(a * b for a, b in zip(rel, n))
            return tuple(a - k * c + b for a, c, b in zip(rel, n, base))

        lo, hi = self.range
        return Swing(refl(self.origin, po), refl(self.direction), (-hi, -lo), self.step)


def _vec(v, what: str) -> tuple[float, float, float]:
    try:
        x, y, z = (float(c) for c in v)
    except (TypeError, ValueError):
        raise ValueError(f"Swing {what} must be (x, y, z), got {v!r}") from None
    return (x, y, z)


@dataclass
class Load:
    """A weight or push on a body, for strength_check.

    Load(face(hook, "+Z", "smallest"), kg=3)                 hangs or rests there, pulling down
    Load(tab_face, newtons=20, direction=(1, 0, 0))          a push along +X

    `where` is a face (or a list of faces) of the finished part.
    """

    where: Any
    kg: float | None = None
    newtons: float | None = None
    direction: tuple[float, float, float] = (0.0, 0.0, -1.0)

    def __post_init__(self) -> None:
        if (self.kg is None) == (self.newtons is None):
            raise ValueError("Load: give kg= or newtons=")
        if self.force <= 0:
            raise ValueError("Load: the force must be more than zero; turn it with direction=")
        n = sum(c * c for c in self.direction) ** 0.5
        if n < 1e-9:
            raise ValueError("Load: direction is a vector like (0, 0, -1)")
        self.direction = tuple(float(c) / n for c in self.direction)

    @property
    def force(self) -> float:
        return float(self.newtons if self.newtons is not None else self.kg * 9.81)


@dataclass
class Body:
    """One printable piece.

    Body(shape, name="lid", color="#d33", filament=2)

    `shape` is a build123d Part/Solid/Compound, or (for mesh backends) a trimesh.Trimesh.
    `filament` is the AMS / tool slot (1-based).

    `group` decides how bodies become slicer objects. Bodies with the same group are one
    object, keeping their positions relative to each other (a base plus a coloured inlay).
    By default every body is in one group, so a multi-colour model arrives assembled. Give
    bodies different groups (group="lid") to make them separate objects you can arrange.
    """

    shape: Any
    name: str = "body"
    color: str | None = None
    filament: int = 1
    role: Role = "part"
    group: str | None = None
    # How this body's object lies on the bed, as Rot(x, y, z) degrees about its centre.
    # None = as modelled (or the model's `print_orientation`). Bodies in one group share it.
    orientation: tuple[float, float, float] | None = None
    # A hinged part (door, lid): how it moves in the assembly. The `swing` check turns it
    # through its range and reports what it hits. In scene (assembled) coordinates.
    swing: Swing | None = None
    # For strength_check: the faces that hold the part (around screw holes, a clamped end)
    # and what pulls on it. In scene coordinates, taken from the finished shape.
    fixed: Any = None
    loads: list[Load] | None = None

    def __post_init__(self) -> None:
        if self.swing is not None and not isinstance(self.swing, Swing):
            raise ValueError(f"body '{self.name}': swing must be a Swing(origin, direction, "
                             f"range=(0, 90)), got {type(self.swing).__name__}")
        if type(self.shape).__name__ == "MeshPart":  # imported mesh -> plain trimesh
            self.shape = self.shape.mesh
        self.orientation = _orient(self.orientation)
        if self.filament < 1:
            raise ValueError(f"body '{self.name}': filament slots start at 1")
        if self.color is None:
            self.color = DEFAULT_COLORS[(self.filament - 1) % len(DEFAULT_COLORS)]
        self.color = _norm_color(self.color)

    @property
    def object_name(self) -> str:
        return self.group or "model"

    @property
    def is_brep(self) -> bool:
        return hasattr(self.shape, "wrapped")


@dataclass
class Scene:
    """Everything a model produces: Scene(Body(...), Body(...))."""

    bodies: list[Body] = field(default_factory=list)
    # Default print orientation for every object (model files set `print_orientation`).
    print_orientation: tuple[float, float, float] | None = None
    # PrintSettings from the model file's `print_settings` (None = standard).
    print_settings: Any = None
    # Lay each colour out on plates of its own, so a printer without an AMS prints every
    # plate with one spool (a white plate, then a black plate...).
    one_color_per_plate: bool = False

    def __init__(self, *bodies: Body | Any, print_orientation=None, print_settings=None,
                 one_color_per_plate: bool = False):
        self.print_orientation = _orient(print_orientation)
        self.print_settings = print_settings
        self.one_color_per_plate = bool(one_color_per_plate)
        self.bodies = []
        for i, b in enumerate(bodies):
            self.bodies.append(b if isinstance(b, Body) else Body(b, name=f"body_{i + 1}"))
        names = [b.name for b in self.bodies]
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            raise ValueError(f"body names must be unique; repeated: {sorted(dupes)}")

    @staticmethod
    def coerce(value: Any) -> "Scene":
        """Turn whatever a model() returned into a Scene."""
        if isinstance(value, Scene):
            return value
        if isinstance(value, Body):
            return Scene(value)
        if isinstance(value, (list, tuple)):
            return Scene(*value)
        if value is None:
            raise TypeError("model() returned None; return a shape, a Body or a Scene")
        if hasattr(value, "wrapped") or hasattr(value, "vertices") or \
                type(value).__name__ == "MeshPart":
            return Scene(Body(value, name="body"))
        raise TypeError(
            f"model() returned {type(value).__name__}; return a build123d shape, a Body or a Scene"
        )

    def body(self, name: str) -> Body:
        for b in self.bodies:
            if b.name == name:
                return b
        raise KeyError(f"no body named '{name}'; bodies are {[b.name for b in self.bodies]}")

    @property
    def filaments(self) -> list[int]:
        return sorted({b.filament for b in self.bodies})


def _norm_color(c: str) -> str:
    c = c.strip()
    if not c.startswith("#"):
        raise ValueError(f"colour {c!r} must be a hex string like '#d33' or '#D33A2C'")
    h = c[1:]
    if len(h) in (3, 4):
        h = "".join(ch * 2 for ch in h)
    if len(h) not in (6, 8) or any(ch not in "0123456789abcdefABCDEF" for ch in h):
        raise ValueError(f"colour {c!r} is not a valid hex colour")
    return "#" + h[:6].upper()


def _orient(o) -> tuple[float, float, float] | None:
    if o is None:
        return None
    try:
        x, y, z = (float(v) for v in o)
    except (TypeError, ValueError):
        raise ValueError(f"orientation must be (x, y, z) rotation in degrees, got {o!r}") from None
    return (x, y, z)
