"""Read Bambu Studio's own system presets from an installed copy, so a project file can
carry complete settings. Nothing from Bambu is bundled with LayerCAD: if Bambu Studio isn't
installed, exports fall back to preset names only.

With Bambu Studio installed, `project_config()` has Bambu Studio's own command line write
the complete project settings (about 640 values, ~190 of them built-in defaults that no
preset file holds) for the printer, process and filaments, and caches them. A 3MF with only
preset names opens in the Bambu Studio app, but Bambu's slicing engine crashes on it, and
MakerWorld slices every upload with that engine ("Please refresh the page and try again").
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from functools import lru_cache
from pathlib import Path

CANDIDATES = [
    os.environ.get("LAYERCAD_BAMBU_PROFILES", ""),
    # the copy Bambu Studio keeps up to date and uses itself, then the one it shipped with
    str(Path.home() / "Library/Application Support/BambuStudio/system/BBL"),
    str(Path.home() / "AppData/Roaming/BambuStudio/system/BBL"),
    str(Path.home() / ".config/BambuStudio/system/BBL"),
    "/Applications/BambuStudio.app/Contents/Resources/profiles/BBL",
    "/Applications/OrcaSlicer.app/Contents/Resources/profiles/BBL",
    "/usr/share/bambu-studio/profiles/BBL",
]

CLI_CANDIDATES = [
    os.environ.get("LAYERCAD_BAMBU_CLI", ""),
    "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio",
    str(Path.home() / "Applications/BambuStudio.app/Contents/MacOS/BambuStudio"),
    "C:/Program Files/Bambu Studio/bambu-studio.exe",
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
    # "include" pulls in templates (the printers' start/end/change G-code)
    included: dict = {}
    for t in data.get("include", []):
        if t in idx:
            tpl = json.loads(idx[t].read_text())
            included.update({k: v for k, v in tpl.items() if k not in _META})
    merged = {**(base or {}), **included, **data}
    merged.pop("include", None)
    return merged


_META = ("name", "type", "from", "inherits", "include", "instantiation", "setting_id")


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


# --- complete project settings, written by Bambu Studio itself ----------------------------

# Values the Bambu Studio app adds when it saves a project (the command line leaves them out).
_APP_DEFAULTS = {
    "host_type": "octoprint", "printhost_authorization_type": "key",
    "printhost_ssl_ignore_revoke": "0", "multi_nozzle_diameter_mode": "0",
    "printer_nozzle_diameter_mode": "", "process_nozzle_diameter_mode": "",
    "project_support_bottom_z_distance": "-1", "project_support_top_z_distance": "-1",
}
# Bookkeeping the command line adds that the app doesn't write.
_CLI_ONLY = ("inherits_group", "different_settings_to_system", "filament_map_2",
             "compatible_printers_condition")


def find_bambu_cli() -> Path | None:
    """Bambu Studio's executable (its command line), or None."""
    for c in CLI_CANDIDATES:
        if c and Path(c).exists():
            return Path(c)
    w = shutil.which("bambu-studio")
    return Path(w) if w else None


def _cache_dir() -> Path:
    from ..config import home

    return home() / "cache" / "bambu"


def _cli_config(printer: str, process: str, filament: str) -> dict | None:
    from ..sandbox import on_host

    return on_host("bambu_cli_config", cli_config_here, printer, process, filament)


def cli_config_here(printer: str, process: str, filament: str) -> dict | None:
    """The project settings Bambu Studio's command line writes for one printer, process and
    filament (cached per Bambu Studio version and preset folder). None if it can't."""
    cli, root = find_bambu_cli(), profiles_dir()
    if cli is None or root is None:
        return None
    flats = {"m": flattened("machine", printer), "p": flattened("process", process),
             "f": flattened("filament", filament)}
    if any(v is None for v in flats.values()):
        return None
    key = hashlib.sha1(json.dumps([str(cli), cli.stat().st_mtime, str(root), flats],
                                  sort_keys=True).encode()).hexdigest()[:20]
    cached = _cache_dir() / f"{key}.json"
    if cached.exists():
        try:
            return json.loads(cached.read_text())
        except ValueError:
            pass
    with tempfile.TemporaryDirectory(prefix="layercad-bambu-") as t:
        tmp = Path(t)
        for n, d in flats.items():
            (tmp / f"{n}.json").write_text(json.dumps(
                {k: v for k, v in d.items() if k not in ("inherits", "include")}))
        import trimesh

        trimesh.creation.box((10, 10, 10)).export(tmp / "cube.stl")
        (tmp / "out").mkdir()
        try:
            subprocess.run([str(cli), "--load-settings", "m.json;p.json", "--load-filaments",
                            "f.json", "--export-3mf", "settings.3mf", "--outputdir",
                            str(tmp / "out"), "cube.stl"],
                           cwd=tmp, capture_output=True, timeout=180)
            with zipfile.ZipFile(tmp / "out" / "settings.3mf") as z:
                cfg = json.loads(z.read("Metadata/project_settings.config"))
        except (OSError, subprocess.SubprocessError, KeyError, ValueError, zipfile.BadZipFile):
            return None
    if not isinstance(cfg, dict) or len(cfg) < 300:     # not a complete config
        return None
    # the command line cuts some per-filament lists to one value; the preset has them all
    for k, v in flats["f"].items():
        if isinstance(cfg.get(k), list) and isinstance(v, list) and len(v) > len(cfg[k]):
            cfg[k] = v
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(cfg))
    return cfg


def project_config(printer: str, process: str, filaments: list[str],
                   colours: list[str], bed: str = "Textured PEI Plate") -> dict | None:
    """Complete project settings, as the Bambu Studio app saves them, for one filament preset
    and colour per slot. None if Bambu Studio (or one of the presets) isn't installed.

    Per-filament values are lists with one block per slot, each block as long as that
    filament's own list (two values where a preset has one per nozzle type)."""
    per = {}
    for f in dict.fromkeys(filaments):
        per[f] = _cli_config(printer, process, f)
        if per[f] is None:
            return None
    cfg = dict(per[filaments[0]])
    n = len(filaments)
    fil_keys = set()
    for f in per:
        fil_keys |= set(flattened("filament", f) or {})
    fil_keys |= {k for k in cfg if k.startswith("filament_")}
    special = {"filament_settings_id", "filament_colour", "filament_multi_colour",
               "filament_colour_type", "filament_self_index", "filament_map"}
    for k in fil_keys - special:
        if isinstance(cfg.get(k), list) and all(isinstance(per[f].get(k), list) for f in per):
            cfg[k] = [v for f in filaments for v in per[f][k]]
    self_index = []
    for i, f in enumerate(filaments):
        self_index += [str(i + 1)] * max(1, len(per[f].get("filament_self_index", ["1"])))
    cfg.update({
        "filament_settings_id": list(filaments), "filament_colour": list(colours),
        "filament_multi_colour": list(colours), "filament_colour_type": ["1"] * n,
        "filament_self_index": self_index, "filament_map": ["1"] * n,
        "flush_volumes_matrix": [("0" if r == c else "280") for r in range(n) for c in range(n)],
        "flush_volumes_vector": ["140"] * (2 * n),
        "curr_bed_type": bed,
    })
    extruders = max(1, len(cfg.get("nozzle_diameter", ["0.4"])))
    if not cfg.get("extruder_ams_count"):
        cfg["extruder_ams_count"] = ["1#0|4#0"] * max(2, extruders)
    if not cfg.get("extruder_nozzle_slot"):
        cfg["extruder_nozzle_slot"] = ["0"] * extruders
    if not cfg.get("extruder_nozzle_stats"):
        cfg["extruder_nozzle_stats"] = ["Standard#1"] * extruders
    cfg.setdefault("extruder_nozzle_stats_new", list(cfg["extruder_nozzle_stats"]))
    for k, v in _APP_DEFAULTS.items():
        cfg.setdefault(k, v)
    for k in _CLI_ONLY:
        cfg.pop(k, None)
    return cfg


def bambu_check(path: str | Path) -> dict:
    from ..sandbox import on_host

    return on_host("bambu_check", bambu_check_here, str(Path(path).resolve()))


def bambu_check_here(path: str | Path, timeout: float = 600) -> dict:
    """Slice every plate of a 3MF with Bambu Studio's own engine, the one MakerWorld runs on
    uploads. {"ok", "error", "plates": [{"time_s", "weight_g"}]}; ok is None when Bambu
    Studio isn't installed."""
    cli = find_bambu_cli()
    if cli is None:
        return {"ok": None, "error": "Bambu Studio isn't installed", "plates": []}
    with tempfile.TemporaryDirectory(prefix="layercad-bambu-") as t:
        try:
            p = subprocess.run([str(cli), "--slice", "0", "--outputdir", t, str(Path(path).resolve())],
                               cwd=t, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "Bambu Studio took too long to slice it", "plates": []}
        res = Path(t) / "result.json"
        info = json.loads(res.read_text()) if res.exists() else {}
    plates = [{"time_s": float(pl.get("main_predication", 0)),
               "weight_g": sum(float(f.get("total_used_g", 0)) for f in pl.get("filaments", []))}
              for pl in info.get("sliced_plates", [])]
    if p.returncode == 0 and plates:
        return {"ok": True, "error": "", "plates": plates}
    why = info.get("error_string") or ("Bambu Studio crashed reading it" if p.returncode < 0
                                       or p.returncode > 128 else f"exit code {p.returncode}")
    return {"ok": False, "error": why, "plates": plates}
