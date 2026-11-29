"""Your printer's real fits, measured once with the fit gauge.

Every printer, material and nozzle prints holes and pegs a little differently. The built-in
fits (profiles/data/materials/*.toml) are good starting points; the fit gauge measures
yours. Print it, try the peg in each hole, and report three holes:

    press    the first hole the peg goes into at all (pushed hard)
    sliding  the first hole it slides into by hand, smoothly
    loose    the first hole where it wobbles or drops through

    layercad calibrate --press 5 --sliding 15 --loose 25      (the numbers on the gauge)

From then on fit("sliding") and every hole(fit=...) use your printer's numbers, for that
printer + material + nozzle. Stored in ~/.layercad/calibration.toml; `layercad calibrate
--reset` goes back to the defaults.
"""

from __future__ import annotations

import datetime as _dt
import tomllib
from typing import Any

from .config import home

# The gauge's holes: radial gaps 0.00 .. 0.50 mm in 0.05 steps, labelled 0, 5, ... 50
# (hundredths of a mm), so the label you read is the number you report.
GAUGE_GAPS = [round(0.05 * i, 2) for i in range(11)]


def path():
    return home() / "calibration.toml"


def key(printer: str, material: str, nozzle: float) -> str:
    return f"{printer}/{material}/{nozzle:g}"


def load() -> dict[str, dict[str, Any]]:
    try:
        return tomllib.loads(path().read_text())
    except FileNotFoundError:
        return {}


def get(printer: str, material: str, nozzle: float) -> dict[str, Any] | None:
    return load().get(key(printer, material, nozzle))


def _mm(v: float) -> float:
    """Accept the gauge label (15) or millimetres (0.15)."""
    v = float(v)
    return round(v / 100, 3) if v >= 1 else round(v, 3)


def fits_from_gauge(press: float, sliding: float, loose: float) -> dict[str, float]:
    """The five named fits from three observations on the gauge."""
    p, s, lo = _mm(press), _mm(sliding), _mm(loose)
    if not p <= s <= lo:
        raise ValueError("expected press <= sliding <= loose (the peg gets looser as the "
                         f"holes get bigger); got {p}, {s}, {lo} mm")
    return {
        "press": p,
        "snug": round((p + s) / 2, 3),
        "sliding": s,
        "loose": lo,
        # parts printed together need more room than a peg in a hole: never less than
        # loose, and at least 0.15 mm more than sliding
        "print_in_place": round(max(lo, s + 0.15), 3),
    }


def save(printer: str, material: str, nozzle: float, press: float, sliding: float,
         loose: float) -> dict[str, Any]:
    fits = fits_from_gauge(press, sliding, loose)
    data = load()
    entry = {**fits, "measured": _dt.date.today().isoformat(),
             "gauge": {"press": _mm(press), "sliding": _mm(sliding), "loose": _mm(loose)}}
    data[key(printer, material, nozzle)] = entry
    _write(data)
    return entry


def reset(printer: str, material: str, nozzle: float) -> bool:
    data = load()
    if data.pop(key(printer, material, nozzle), None) is None:
        return False
    _write(data)
    return True


def _write(data: dict[str, dict[str, Any]]) -> None:
    lines = ["# Measured fits (layercad calibrate). One table per printer/material/nozzle.\n"]
    for k in sorted(data):
        e = data[k]
        lines.append(f'\n["{k}"]\n')
        for name in ("press", "snug", "sliding", "loose", "print_in_place"):
            lines.append(f"{name} = {e[name]}\n")
        lines.append(f'measured = "{e.get("measured", "")}"\n')
        g = e.get("gauge", {})
        if g:
            lines.append("gauge = { " + ", ".join(f"{a} = {b}" for a, b in g.items()) + " }\n")
    path().parent.mkdir(parents=True, exist_ok=True)
    path().write_text("".join(lines))


__all__ = ["GAUGE_GAPS", "fits_from_gauge", "get", "key", "load", "path", "reset", "save"]


# The fit_test.py starter before it became the gauge: an untouched copy gets upgraded.
_OLD_STARTER = "2a7f2b0065c7c36158088abf9e8c3ee2a13340619b905553b918434ecbb8ae9b"


def gauge_model(workspace) -> str:
    """Make sure the models folder has the fit gauge; return its model name. Never
    overwrites a file the user changed (writes fit_gauge.py beside it instead)."""
    import hashlib
    from importlib import resources
    from pathlib import Path

    ws = Path(workspace)
    gauge = (resources.files("layercad") / "starters" / "fit_test.py").read_text()
    target = ws / "fit_test.py"
    if target.exists():
        cur = target.read_text()
        if "fit_gauge(" in cur:
            return "fit_test"
        if hashlib.sha256(cur.encode()).hexdigest() != _OLD_STARTER:
            target = ws / "fit_gauge.py"     # the user's own fit_test: leave it alone
            if target.exists() and "fit_gauge(" in target.read_text():
                return "fit_gauge"
    ws.mkdir(parents=True, exist_ok=True)
    target.write_text(gauge)
    return target.stem


__all__ += ["gauge_model"]
