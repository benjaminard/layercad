"""What every model backend produces, and how errors are reported.

Errors are written for the AI as much as for people: they say which line, what went
wrong, and what to try, with library internals stripped from the traceback.
"""

from __future__ import annotations

import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..api import Scene


@dataclass
class ModelError(Exception):
    kind: str  # "syntax" | "runtime" | "api" | "geometry" | "timeout"
    message: str
    line: int | None = None
    file: str | None = None
    trace: list[str] = field(default_factory=list)
    hint: str | None = None

    def __str__(self) -> str:
        where = f" (line {self.line})" if self.line else ""
        s = f"{self.kind} error{where}: {self.message}"
        if self.hint:
            s += f"\nhint: {self.hint}"
        return s

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "message": self.message, "line": self.line,
            "file": self.file, "trace": self.trace, "hint": self.hint,
        }


@dataclass
class EvalResult:
    scene: Scene
    params: list[dict[str, Any]]
    values: dict[str, Any]
    logs: str
    seconds: float
    backend: str
    warnings: list[str] = field(default_factory=list)


def model_frames(exc: BaseException, model_file: str) -> tuple[int | None, list[str]]:
    """Line number in the model file where the error surfaced, plus a short trace of
    only the model's own frames."""
    tb = traceback.extract_tb(exc.__traceback__)
    mine = [f for f in tb if Path(f.filename).resolve() == Path(model_file).resolve()]
    line = mine[-1].lineno if mine else None
    trace = [f"line {f.lineno} in {f.name}: {(f.line or '').strip()}" for f in mine]
    return line, trace


HINTS = [
    ("fillet", "Try a smaller radius, or fillet fewer edges at once. Fillets fail when the "
               "radius is bigger than an adjacent face or wall."),
    ("chamfer", "Try a smaller length, or chamfer fewer edges at once."),
    ("BRep_API: command not done", "A boolean or feature failed in the kernel. Check that "
               "the shapes overlap properly and avoid exactly-touching faces."),
    ("StdFail_NotDone", "The kernel could not complete this feature. Try smaller values "
               "or split the operation into steps."),
    ("Null", "An operation produced empty geometry. Check that cut tools actually overlap the part."),
]


def hint_for(message: str) -> str | None:
    for needle, hint in HINTS:
        if needle.lower() in message.lower():
            return hint
    return None
