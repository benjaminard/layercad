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

    def __post_init__(self) -> None:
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

    def __init__(self, *bodies: Body | Any, print_orientation=None, print_settings=None):
        self.print_orientation = _orient(print_orientation)
        self.print_settings = print_settings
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
