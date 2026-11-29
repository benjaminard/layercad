"""User settings and the user's models folder.

Everything a normal install needs lives in two places:
  ~/.layercad/          settings (config.toml), the running server's address
                        (server.json), and user profiles (profiles/)
  ~/LayerCAD/           the user's models; created on first run with starter models

Set LAYERCAD_HOME to move ~/.layercad (tests do this). The models folder is the
`workspace` setting.
"""

from __future__ import annotations

import os
import shutil
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "workspace": str(Path.home() / "LayerCAD"),
    "printer": "bambu_p1s",
    "material": "pla",
    "support_free": False,  # treat overhangs that need support as errors
}

WORKSPACE_README = """# Your LayerCAD models

Each `.py` file here is a model. Open them in the LayerCAD app (run `layercad`) or ask
Claude to make or change one ("make a wall hook for 8 mm towels").

The starter models show the main features:
- bracket.py   placing holes on faces, fillets
- coaster.py   two colours (two filaments)
- hinge.py     a print-in-place hinge
- jar.py       printable threads, two separate parts
- nameplate.py    text in a second colour
- fridge_magnet.py  magnets sealed inside; the print pauses to drop them in
- gridfinity_bin.py  a Gridfinity bin with a battery pocket
- big_sign.py  a sign too big for the printer, split into pinned pieces
- fit_test.py  the fit gauge: print it once so LayerCAD learns your printer's real fits

Exports (3MF, STL, STEP) are saved in `exports/`.
"""


def home() -> Path:
    return Path(os.environ.get("LAYERCAD_HOME", Path.home() / ".layercad"))


def config_path() -> Path:
    return home() / "config.toml"


def load() -> dict[str, Any]:
    cfg = dict(DEFAULTS)
    try:
        cfg.update(tomllib.loads(config_path().read_text()))
    except FileNotFoundError:
        pass
    return cfg


def save(cfg: dict[str, Any]) -> None:
    home().mkdir(parents=True, exist_ok=True)
    lines = [f"{k} = {_toml(v)}" for k, v in cfg.items() if k in DEFAULTS]
    config_path().write_text("# LayerCAD settings (`layercad config` edits this)\n"
                             + "\n".join(lines) + "\n")


def _toml(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def get(key: str) -> Any:
    return load()[key]


def set_value(key: str, value: str) -> None:
    if key not in DEFAULTS:
        raise KeyError(f"unknown setting '{key}'; settings are {sorted(DEFAULTS)}")
    if key == "printer":
        from .profiles import printers

        if value not in printers():
            raise ValueError(f"unknown printer '{value}'; known: {sorted(printers())}")
    if key == "material":
        from .profiles import materials

        if value not in materials():
            raise ValueError(f"unknown material '{value}'; known: {sorted(materials())}")
    if key == "workspace":
        value = str(Path(value).expanduser().resolve())
    if isinstance(DEFAULTS[key], bool):
        if str(value).lower() not in ("true", "false", "yes", "no", "on", "off", "1", "0"):
            raise ValueError(f"{key} must be true or false")
        value = str(value).lower() in ("true", "yes", "on", "1")
    cfg = load()
    cfg[key] = value
    save(cfg)


def workspace(create: bool = True) -> Path:
    """The user's models folder; created with starter models the first time, and given
    any new starter models after an upgrade (never overwriting, never re-adding one the
    user deleted)."""
    ws = Path(load()["workspace"]).expanduser()
    if create:
        ws.mkdir(parents=True, exist_ok=True)
        add_new_starters(ws)
    return ws.resolve() if ws.exists() else ws


def add_new_starters(ws: Path) -> list[str]:
    """Copy starter models this user hasn't been given yet; returns their names."""
    seen_file = home() / "starters_seen"
    try:
        seen = set(seen_file.read_text().split())
    except FileNotFoundError:
        seen = set()
    added = []
    starters = resources.files("layercad") / "starters"
    for f in sorted(starters.iterdir(), key=lambda f: f.name):
        if not f.name.endswith(".py") or f.name in seen:
            continue
        if not (ws / f.name).exists():
            (ws / f.name).write_text(f.read_text())
            added.append(f.name)
        seen.add(f.name)
    readme = ws / "README.md"
    if added or not readme.exists():
        readme.write_text(WORKSPACE_README)
    home().mkdir(parents=True, exist_ok=True)
    seen_file.write_text("\n".join(sorted(seen)) + "\n")
    return added


def ui_dir() -> Path | None:
    """The built app: env override, the copy inside the package, or a dev checkout."""
    env = os.environ.get("LAYERCAD_UI")
    candidates = [Path(env)] if env else []
    candidates.append(Path(str(resources.files("layercad") / "ui")))
    candidates.append(Path(__file__).parents[3] / "app" / "dist")
    for c in candidates:
        if (c / "index.html").exists():
            return c
    return None


def mcp_command() -> list[str]:
    """How a GUI app (which has no shell PATH) should launch our MCP server."""
    import sys

    if any(p.suffix == ".app" for p in Path(sys.executable).resolve().parents):
        # running inside LayerCAD.app: use its bundled Python, which updates with the app
        return [sys.executable, "-m", "layercad.cli", "mcp"]
    exe = shutil.which("layercad")
    if exe:
        return [str(Path(exe).absolute()), "mcp"]

    return [sys.executable, "-m", "layercad.cli", "mcp"]
