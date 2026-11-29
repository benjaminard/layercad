"""Model parameters: declared once in a model file, shown as sliders in the app,
and set by the AI or the user without editing code."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any


@dataclass
class Param:
    """One adjustable value. Numbers are millimetres unless `unit` says otherwise.

    Param(40, min=10, max=120)            -> a slider
    Param(True)                           -> a checkbox
    Param("M3", options=["M2", "M3"])     -> a dropdown
    """

    default: Any
    min: float | None = None
    max: float | None = None
    step: float | None = None
    options: list[Any] | None = None
    unit: str = "mm"
    label: str | None = None
    help: str | None = None

    @property
    def kind(self) -> str:
        if self.options is not None:
            return "choice"
        if isinstance(self.default, bool):
            return "bool"
        if isinstance(self.default, (int, float)):
            return "number"
        return "text"

    def coerce(self, name: str, value: Any) -> Any:
        kind = self.kind
        if kind == "choice":
            if value not in self.options:
                raise ValueError(f"param '{name}': {value!r} is not one of {self.options}")
            return value
        if kind == "bool":
            if isinstance(value, str):
                return value.lower() in ("1", "true", "yes", "on")
            return bool(value)
        if kind == "number":
            v = float(value)
            if v.is_integer() and isinstance(self.default, int):
                v = int(v)
            if self.min is not None and v < self.min:
                raise ValueError(f"param '{name}': {v} is below the minimum {self.min}")
            if self.max is not None and v > self.max:
                raise ValueError(f"param '{name}': {v} is above the maximum {self.max}")
            return v
        return str(value)

    def schema(self, name: str) -> dict[str, Any]:
        return {
            "name": name,
            "kind": self.kind,
            "default": self.default,
            "min": self.min,
            "max": self.max,
            "step": self.step,
            "options": self.options,
            "unit": self.unit if self.kind == "number" else None,
            "label": self.label or name.replace("_", " "),
            "help": self.help,
        }


@dataclass
class Params:
    """All of a model's parameters: `params = Params(width=Param(40, min=10, max=120))`."""

    items: dict[str, Param] = field(default_factory=dict)

    def __init__(self, **items: Param | Any):
        self.items = {k: v if isinstance(v, Param) else Param(v) for k, v in items.items()}

    def schema(self) -> list[dict[str, Any]]:
        return [p.schema(n) for n, p in self.items.items()]

    def resolve(self, overrides: dict[str, Any] | None = None) -> SimpleNamespace:
        overrides = overrides or {}
        unknown = set(overrides) - set(self.items)
        if unknown:
            raise ValueError(
                f"unknown param(s) {sorted(unknown)}; this model has {sorted(self.items)}"
            )
        values = {}
        for name, p in self.items.items():
            values[name] = p.coerce(name, overrides.get(name, p.default))
        return SimpleNamespace(**values)
