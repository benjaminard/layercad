"""Read Bambu Studio's own system presets from an installed copy, so a project file can
carry complete filament settings per slot. Nothing from Bambu is bundled with LayerCAD:
if Bambu Studio isn't installed, exports fall back to preset names only."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

CANDIDATES = [
    os.environ.get("LAYERCAD_BAMBU_PROFILES", ""),
    "/Applications/BambuStudio.app/Contents/Resources/profiles/BBL",
    "/Applications/OrcaSlicer.app/Contents/Resources/profiles/BBL",
    str(Path.home() / "AppData/Roaming/BambuStudio/system/BBL"),
    "/usr/share/bambu-studio/profiles/BBL",
]


def profiles_dir() -> Path | None:
    for c in CANDIDATES:
        if c and Path(c).is_dir():
            return Path(c)
    return None


@lru_cache(maxsize=None)
def _index(kind: str) -> dict[str, Path]:
    root = profiles_dir()
    out: dict[str, Path] = {}
    if root is None or not (root / kind).is_dir():
        return out
    for f in (root / kind).rglob("*.json"):
        try:
            name = json.loads(f.read_text()).get("name")
        except (OSError, ValueError):
            continue
        if name:
            out[name] = f
    return out


@lru_cache(maxsize=None)
def flattened(kind: str, name: str) -> dict | None:
    """A system preset with its whole `inherits` chain merged in, or None."""
    idx = _index(kind)
    if name not in idx:
        return None
    data = json.loads(idx[name].read_text())
    parent = data.get("inherits")
    base = flattened(kind, parent) if parent else {}
    if parent and base is None:
        return None
    merged = {**(base or {}), **data}
    return merged


def resolve(kind: str, candidates: list[str]) -> str | None:
    """The first candidate preset name that this Bambu Studio has (None if none do, or
    Bambu Studio isn't installed)."""
    idx = _index(kind)
    return next((c for c in candidates if c in idx), None)


def machine_default(printer_preset: str, key: str) -> str | None:
    """A value from a printer preset, e.g. its default_print_profile."""
    flat = flattened("machine", printer_preset)
    v = flat.get(key) if flat else None
    return (v[0] if isinstance(v, list) and v else v) or None


def preset_names(profile) -> tuple[str, str, str]:
    """(printer, process, filament) preset names for a profile. Bambu names presets per
    printer family and nozzle, not always the same way ("Generic PCTG @BBL P3C 0.4
    nozzle", "0.30mm Standard @BBL P3C 0.6 nozzle"): use the first name the installed
    Bambu Studio has, else the usual pattern."""
    pr, mat = profile.printer, profile.material
    sfx = f" @BBL {pr.slicer_suffix}" if pr.slicer_suffix else ""
    nozzle = f"{profile.nozzle:g}"
    printer_id = f"{pr.slicer_printer} {nozzle} nozzle"
    lh = f"{profile.layer_height:.2f}mm Standard{sfx}"
    process = (resolve("process", [lh, f"{lh} {nozzle} nozzle"])
               or machine_default(printer_id, "default_print_profile") or lh)
    names = [mat.slicer_filament, *mat.slicer_filament_alt]
    if mat.slicer_type:
        names.append(f"Generic {mat.slicer_type}")
    tries = [f"{n}{sfx}{extra}" for n in names for extra in ("", f" {nozzle} nozzle")]
    filament = resolve("filament", tries) or f"{mat.slicer_filament}{sfx}"
    return printer_id, process, filament


# Only plain material values: copying a whole preset drags in printer-specific keys that
# make Bambu Studio switch printers and flag the project as "customized".
KEEP = (
    "filament_density", "filament_cost", "filament_flow_ratio",
    "filament_max_volumetric_speed", "nozzle_temperature",
    "nozzle_temperature_initial_layer", "hot_plate_temp", "hot_plate_temp_initial_layer",
    "textured_plate_temp", "textured_plate_temp_initial_layer", "cool_plate_temp",
    "cool_plate_temp_initial_layer", "eng_plate_temp", "eng_plate_temp_initial_layer",
)


def filament_arrays(name: str, slots: int) -> dict[str, list[str]] | None:
    """Per-slot values of the essential filament settings (first value of each)."""
    flat = flattened("filament", name)
    if flat is None:
        return None
    out = {}
    for k in KEEP:
        if k in flat:
            v = flat[k]
            first = v[0] if isinstance(v, list) and v else v
            out[k] = [str(first)] * slots
    return out
