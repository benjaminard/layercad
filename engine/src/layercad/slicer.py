"""Slicer in the loop: slice each printed piece with a real slicer and report print time,
filament, support material and slicer warnings.

Uses OrcaSlicer's command line (open source, reads the same Bambu presets). Bambu Studio's
own CLI slices whole 3MFs for the MakerWorld check (export/bambu_presets.py: bambu_check).
The presets come from the installed Bambu Studio (export/bambu_presets.py), flattened to
full JSON, because OrcaSlicer 2.5 packs its own profiles in a format the CLI can't read
until the app has been opened once.

    from layercad.slicer import find_slicer, slice_scene
    report = slice_scene(printed_scene, profile, settings, supports={"ramp"})

Each object is sliced on its own (in parallel), as an STL in its print orientation, with
the model's print settings and supports switched on only where the checks say they're
needed. Multi-colour objects are sliced in one filament, so colour-change time and purge
waste aren't counted.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import trimesh

CANDIDATES = [
    os.environ.get("LAYERCAD_SLICER", ""),
    "/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer",
    str(Path.home() / "Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer"),
    "C:/Program Files/OrcaSlicer/orca-slicer.exe",
]


def find_slicer() -> Path | None:
    for c in CANDIDATES:
        if c and Path(c).exists():
            return Path(c)
    for name in ("orca-slicer", "OrcaSlicer"):
        w = shutil.which(name)
        if w:
            return Path(w)
    return None


@dataclass
class PieceResult:
    name: str
    ok: bool
    time_s: float = 0.0
    weight_g: float = 0.0
    support_g: float = 0.0
    cost: float = 0.0
    layers: int = 0
    features: dict[str, float] = field(default_factory=dict)   # feature -> grams
    error: str = ""


@dataclass
class SliceReport:
    slicer: str
    printer: str
    process: str
    filament: str
    pieces: list[PieceResult]

    @property
    def time_s(self) -> float:
        return sum(p.time_s for p in self.pieces)

    @property
    def weight_g(self) -> float:
        return sum(p.weight_g for p in self.pieces)

    def to_dict(self) -> dict[str, Any]:
        return {"slicer": self.slicer, "printer": self.printer, "process": self.process,
                "filament": self.filament, "time_s": round(self.time_s),
                "weight_g": round(self.weight_g, 1),
                "support_g": round(sum(p.support_g for p in self.pieces), 1),
                "cost": round(sum(p.cost for p in self.pieces), 2),
                "pieces": [p.__dict__ for p in self.pieces], "summary": self.summary()}

    def summary(self) -> str:
        sup = sum(p.support_g for p in self.pieces)
        cost = sum(p.cost for p in self.pieces)
        lines = [f"Slicer check ({self.slicer}, {self.printer}, {self.process}, "
                 f"{self.filament}): {_hm(self.time_s)}, {self.weight_g:.0f} g"
                 + (f" (about ${cost:.2f})" if cost else "")
                 + (f", including {sup:.1f} g of supports." if sup > 0.05 else
                    ", no support material.")]
        if len(self.pieces) > 1:
            for p in self.pieces:
                lines.append(f"- {p.name}: " + (f"{_hm(p.time_s)}, {p.weight_g:.1f} g"
                             + (f" ({p.support_g:.1f} g supports)" if p.support_g > 0.05 else "")
                             if p.ok else f"failed: {p.error}"))
        else:
            p = self.pieces[0]
            if not p.ok:
                lines.append(f"- {p.name} failed: {p.error}")
        return "\n".join(lines)


def _hm(s: float) -> str:
    m = int(round(s / 60))
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def _presets(profile, settings: dict | None) -> tuple[dict, dict, dict, tuple[str, str, str]]:
    from .export.bambu_presets import flattened, preset_names

    names = preset_names(profile)
    out = []
    for kind, name in zip(("machine", "process", "filament"), names):
        flat = flattened(kind, name)
        if flat is None:
            raise RuntimeError(f"no '{name}' preset found (the slicer check reads Bambu "
                               "Studio's presets; is Bambu Studio installed?)")
        flat = dict(flat)
        flat.pop("inherits", None)
        flat["from"] = "system"
        out.append(flat)
    machine, process, filament = out
    process["layer_height"] = f"{profile.layer_height:g}"
    if settings:
        from .api.printsettings import bambu_keys

        process.update(bambu_keys(settings))
    return machine, process, filament, names


def _slice_one(exe: Path, work: Path, name: str, mesh: trimesh.Trimesh, files: tuple[Path, Path, Path],
               support: bool) -> PieceResult:
    d = work / f"piece_{abs(hash(name)) % 10**8}"
    d.mkdir()
    stl = d / "piece.stl"
    mesh.export(stl)
    m, p, f = files
    if support:
        sp = json.loads(p.read_text())
        sp["enable_support"] = "1"
        sp["support_type"] = "tree(auto)"
        p = d / "process.json"
        p.write_text(json.dumps(sp))
    cmd = [str(exe), "--load-settings", f"{m};{p}", "--load-filaments", str(f), "--arrange", "1",
           "--export-statistics", "--slice", "0", "--outputdir", str(d), str(stl)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return PieceResult(name, False, error="the slicer took over 10 minutes")
    stats = d / "plate_1.statistics.json"
    if r.returncode != 0 or not stats.exists():
        msg = (r.stdout + r.stderr).strip().splitlines()
        return PieceResult(name, False, error=f"slicer exit {r.returncode}: "
                                             + (msg[-1] if msg else "no output"))
    s = json.loads(stats.read_text())["summary"]
    fil = s.get("filaments") or [{}]
    return PieceResult(
        name, True, time_s=float(s.get("time", 0)), weight_g=float(s.get("weight", 0)),
        support_g=sum(float(x.get("support", {}).get("weight", 0)) for x in fil),
        cost=float(s.get("filament_cost", 0)), layers=int(s.get("layer_count", 0)),
        features={k: round(float(v.get("weight", 0)), 3) for k, v in s.get("features", {}).items()})


def slice_scene(scene, profile, settings: dict | None = None,
                supports: set[str] | None = None) -> SliceReport:
    """Slice every object of a printed scene (print orientation applied)."""
    from .scene import print_mesh

    exe = find_slicer()
    if exe is None:
        raise RuntimeError("no slicer found: install OrcaSlicer (free, open source) to get "
                           "print time, filament and slicer warnings")
    machine, process, filament, names = _presets(profile, settings)
    groups: dict[str, list] = {}
    for b in scene.bodies:
        if b.role == "part":
            groups.setdefault(b.object_name, []).append(b)
    version = "OrcaSlicer"
    with tempfile.TemporaryDirectory(prefix="layercad-slice-") as tmp:
        work = Path(tmp)
        files = (work / "machine.json", work / "process.json", work / "filament.json")
        for path, data in zip(files, (machine, process, filament)):
            path.write_text(json.dumps(data))
        jobs = {}
        with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as pool:
            for g, bodies in groups.items():
                mesh = trimesh.util.concatenate([print_mesh(b, "export") for b in bodies])
                jobs[g] = pool.submit(_slice_one, exe, work, g, mesh, files,
                                      bool(supports and g in supports))
            pieces = [jobs[g].result() for g in groups]
        for st in work.glob("*/plate_1.statistics.json"):
            version = json.loads(st.read_text()).get("generator", version)
            break
    return SliceReport(slicer=version, printer=names[0], process=names[1], filament=names[2],
                       pieces=pieces)


__all__ = ["PieceResult", "SliceReport", "find_slicer", "slice_scene"]
