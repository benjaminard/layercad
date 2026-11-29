"""Print settings that travel with the model, chosen from what the part is FOR.

    print_settings = PrintSettings("strong")                     at module level
    print_settings = PrintSettings("cosmetic", infill=10)        override any value

Intents: standard, strong, light, flexible, cosmetic, watertight. LayerCAD turns the
intent into walls, infill and shells, adds a brim when the part stands tall on a small
base, writes it all into the 3MF, and reports it in every build.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

INTENTS: dict[str, dict[str, Any]] = {
    "standard":   dict(walls=2, infill=15, pattern="grid", top=5, bottom=3,
                       why="everyday parts"),
    "strong":     dict(walls=4, infill=40, pattern="gyroid", top=6, bottom=5,
                       why="brackets, hooks, anything that carries load"),
    "light":      dict(walls=2, infill=8, pattern="grid", top=4, bottom=3,
                       why="fast and cheap: prototypes, fit tests, decorative parts"),
    "flexible":   dict(walls=2, infill=10, pattern="gyroid", top=4, bottom=3,
                       why="TPU and parts that should bend"),
    "cosmetic":   dict(walls=3, infill=12, pattern="gyroid", top=6, bottom=4, ironing=True,
                       why="display pieces and nameplates: smooth ironed top"),
    "watertight": dict(walls=4, infill=20, pattern="gyroid", top=6, bottom=6,
                       why="cups, planters, anything that holds liquid"),
}
PATTERNS = ("grid", "gyroid", "cubic", "honeycomb", "line", "triangles", "adaptivecubic",
            "lightning")


@dataclass
class PrintSettings:
    intent: str = "standard"
    infill: float | None = None       # percent
    pattern: str | None = None
    walls: int | None = None
    top: int | None = None            # solid top layers
    bottom: int | None = None
    brim: float | None = None         # mm; None = automatic, 0 = never
    ironing: bool | None = None
    # Direction of the main force on the part, in model coordinates, e.g. (0, 0, -1) for
    # weight hanging down. Layers are several times weaker pulled apart than along their
    # length, so LayerCAD checks and orients the print to keep layers along the load.
    load: tuple[float, float, float] | None = None

    def __post_init__(self) -> None:
        if self.load is not None:
            import numpy as np

            v = np.array(self.load, float)
            if v.shape != (3,) or np.linalg.norm(v) < 1e-9:
                raise ValueError("load is a direction like (0, 0, -1)")
            self.load = tuple(float(x) for x in v / np.linalg.norm(v))
        if self.intent not in INTENTS:
            raise ValueError(f"intent must be one of {list(INTENTS)}")
        if self.pattern is not None and self.pattern not in PATTERNS:
            raise ValueError(f"pattern must be one of {PATTERNS}")
        if self.infill is not None and not 0 <= self.infill <= 100:
            raise ValueError("infill is a percentage, 0 to 100")

    def resolved(self, needs_brim: bool = False) -> dict[str, Any]:
        base = dict(INTENTS[self.intent])
        for k in ("infill", "pattern", "walls", "top", "bottom", "ironing"):
            v = getattr(self, k)
            if v is not None:
                base[k] = v
        base["brim"] = self.brim if self.brim is not None else (5.0 if needs_brim else 0.0)
        base["intent"] = self.intent
        return base


def describe(s: dict[str, Any]) -> str:
    parts = [f"{s['walls']} walls", f"{s['infill']:g}% {s['pattern']} infill",
             f"{s['top']} top / {s['bottom']} bottom layers"]
    if s.get("ironing"):
        parts.append("ironed top")
    if s.get("brim"):
        parts.append(f"{s['brim']:g} mm brim")
    return f"{s['intent']} ({', '.join(parts)})"


def bambu_keys(s: dict[str, Any]) -> dict[str, str]:
    """The settings as Bambu Studio / OrcaSlicer project keys."""
    out = {
        "wall_loops": str(int(s["walls"])),
        "sparse_infill_density": f"{s['infill']:g}%",
        "sparse_infill_pattern": s["pattern"],
        "top_shell_layers": str(int(s["top"])),
        "bottom_shell_layers": str(int(s["bottom"])),
    }
    if s.get("brim"):
        out["brim_type"] = "outer_only"
        out["brim_width"] = f"{s['brim']:g}"
    if s.get("ironing"):
        out["ironing_type"] = "top"
    return out
