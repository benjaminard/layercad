"""Open an exported file in the user's slicer."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path

# id -> (app name, macOS app bundle names, command on other systems)
SLICERS = {
    "bambu": ("Bambu Studio", ("BambuStudio", "Bambu Studio"), "bambu-studio"),
    "orca": ("OrcaSlicer", ("OrcaSlicer",), "orca-slicer"),
    "prusa": ("PrusaSlicer", ("PrusaSlicer", "Original Prusa Drivers/PrusaSlicer"), "prusa-slicer"),
}


def _mac_app(slicer: str) -> Path | None:
    for d in (Path("/Applications"), Path.home() / "Applications"):
        for n in SLICERS[slicer][1]:
            if (d / f"{n}.app").exists():
                return d / f"{n}.app"
    return None


def open_in_slicer(path: str, slicer: str | None = None) -> str:
    """Open `path` in the slicer ("bambu", "orca", "prusa"), or in whatever opens this kind of
    file. Returns the name of what it opened in; raises RuntimeError if a named slicer isn't
    installed."""
    if slicer and slicer not in SLICERS:
        raise ValueError(f"slicer must be one of {list(SLICERS)}")
    name = SLICERS[slicer][0] if slicer else "the default 3MF app"
    system = platform.system()
    if system == "Darwin":
        app = _mac_app(slicer) if slicer else None
        if slicer and not app:
            raise RuntimeError(f"{name} isn't in your Applications folder. The file is ready: {path}")
        subprocess.Popen(["open", *(["-a", str(app)] if app else []), path])
    elif system == "Windows":
        os.startfile(path)  # type: ignore[attr-defined]
        name = "the default 3MF app"
    else:
        exe = shutil.which(SLICERS[slicer][2]) if slicer else None
        subprocess.Popen([exe or "xdg-open", path])
        name = name if exe else "the default 3MF app"
    return name
