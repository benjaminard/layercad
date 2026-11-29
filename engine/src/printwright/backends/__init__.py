"""Model backends. Each turns a model file into a Scene."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import build123d_backend
from .base import EvalResult, ModelError

BACKENDS = {".py": build123d_backend}


def evaluate(path: str | Path, code: str | None = None,
             overrides: dict[str, Any] | None = None) -> EvalResult:
    ext = Path(path).suffix.lower()
    if ext not in BACKENDS:
        raise ModelError("api", f"don't know how to build '{ext}' files; "
                                f"supported: {sorted(BACKENDS)}", file=str(path))
    return BACKENDS[ext].evaluate(path, code=code, overrides=overrides)


__all__ = ["BACKENDS", "EvalResult", "ModelError", "evaluate"]
