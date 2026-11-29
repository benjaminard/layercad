"""Runs a Python/build123d model file and returns its Scene."""

from __future__ import annotations

import contextlib
import inspect
import io
import time
from pathlib import Path
from typing import Any

from ..api import API_VERSION, Params, Scene
from .base import EvalResult, ModelError, hint_for, model_frames

NAME = "build123d"


def evaluate(path: str | Path, code: str | None = None,
             overrides: dict[str, Any] | None = None) -> EvalResult:
    path = str(Path(path).resolve())
    src = code if code is not None else Path(path).read_text()
    t0 = time.perf_counter()
    try:
        compiled = compile(src, path, "exec")
    except SyntaxError as e:
        raise ModelError("syntax", e.msg, line=e.lineno, file=path,
                         hint="Fix the Python syntax on that line.") from None

    ns: dict[str, Any] = {"__name__": "__layercad_model__", "__file__": path}
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            exec(compiled, ns)
            params = ns.get("params", Params())
            if not isinstance(params, Params):
                raise ModelError("api", "`params` must be a Params(...)", file=path)
            fn = ns.get("model")
            if not callable(fn):
                raise ModelError(
                    "api", "the file has no model() function", file=path,
                    hint="Define `def model(p):` that returns a shape, a Body or a Scene.",
                )
            _check_api_version(ns.get("layercad_api"), path)
            try:
                values = params.resolve(overrides)
            except ValueError as e:
                raise ModelError("api", str(e), file=path) from None
            result = fn(values) if inspect.signature(fn).parameters else fn()
            scene = Scene.coerce(result)
            if scene.print_orientation is None and ns.get("print_orientation") is not None:
                from ..api.scene import _orient

                scene.print_orientation = _orient(ns["print_orientation"])
    except ModelError:
        raise
    except Exception as e:  # anything raised by the model's own code or the kernel
        line, trace = model_frames(e, path)
        msg = f"{type(e).__name__}: {e}"
        raise ModelError("runtime", msg, line=line, file=path, trace=trace,
                         hint=hint_for(msg)) from None

    warnings = _validate(scene)
    return EvalResult(
        scene=scene, params=params.schema(), values=vars(values), logs=out.getvalue(),
        seconds=time.perf_counter() - t0, backend=NAME, warnings=warnings,
    )


def _check_api_version(declared: Any, path: str) -> None:
    if declared is None:
        return
    want_major = str(declared).split(".")[0]
    have_major = API_VERSION.split(".")[0]
    if want_major != have_major:
        raise ModelError("api", f"model targets layercad API {declared}, this is {API_VERSION}",
                         file=path)


def _validate(scene: Scene) -> list[str]:
    warnings = []
    for b in scene.bodies:
        if not b.is_brep:
            continue
        solids = b.shape.solids()
        if not solids:
            raise ModelError("geometry", f"body '{b.name}' has no solid volume",
                             hint="Extrude sketches into solids before returning them.")
        if not b.shape.is_valid:
            warnings.append(f"body '{b.name}': the kernel reports invalid geometry; "
                            "export may fail or contain holes")
        if len(solids) > 1:
            warnings.append(f"body '{b.name}' is {len(solids)} separate pieces; that's fine "
                            "for printing, but check it's intended")
    return warnings
