"""Score a model against a design request, automatically.

An eval task (TOML, see evals/tasks/) is a plain-language request plus checkable
expectations. `score(task, model_path)` builds the model and checks each expectation,
so we can measure how well an AI (or a person) turns requests into printable parts and
track it over time.

Expectations (all optional):
    builds = true                      the model builds without errors (always checked)
    watertight = true                  every body is a closed solid
    max_errors = 0                     print-check errors allowed
    support_free = true                prints without supports
    size_min = [x, y, z]               overall size bounds (mm), as printed
    size_max = [x, y, z]
    bodies = 2                         exact number of bodies
    filaments_min = 2                  colours / filament slots used
    params = ["width", "rod"]          parameters the model must expose
    holes = [{d_min = 4.4, d_max = 5.2, count = 2}]   round holes by diameter
    text = true                        has engraved/embossed text (many small faces)
    captive_inserts = 2                sealed magnet/nut pockets recognised (print pauses)
    volume_max = 50000                 mm^3, to catch solid blocks where a shell was asked
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .engine import Engine, ModelRef


@dataclass
class Result:
    task: str
    passed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    @property
    def score(self) -> float:
        n = len(self.passed) + len(self.failed)
        return round(100.0 * len(self.passed) / n, 1) if n else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"task": self.task, "score": self.score, "passed": self.passed,
                "failed": self.failed}

    def summary(self) -> str:
        lines = [f"{self.task}: {self.score:.0f}%"]
        lines += [f"  ok    {p}" for p in self.passed]
        lines += [f"  FAIL  {f}" for f in self.failed]
        return "\n".join(lines)


def load_task(path: str | Path) -> dict[str, Any]:
    d = tomllib.loads(Path(path).read_text())
    d.setdefault("id", Path(path).stem)
    d.setdefault("expect", {})
    return d


def _holes(shape) -> list[float]:
    """Diameters of round holes (concave cylindrical faces), one per hole."""
    from .support.fixes import _axis, _is_hole

    out = []
    seen: list[tuple] = []
    for f in shape.faces():
        if f.geom_type.name != "CYLINDER":
            continue
        try:
            if not _is_hole(f):
                continue
        except Exception:
            continue
        from OCP.BRepAdaptor import BRepAdaptor_Surface

        cyl = BRepAdaptor_Surface(f.wrapped).Cylinder()
        loc = cyl.Axis().Location()
        key = (round(cyl.Radius(), 2), round(loc.X(), 1), round(loc.Y(), 1), round(loc.Z(), 1),
               tuple(round(abs(c), 2) for c in _axis(f)))
        # a hole split into several faces (e.g. two half-cylinders) counts once
        if any(k[0] == key[0] and k[4] == key[4] and
               sum(abs(a - b) for a, b in zip(k[1:4], key[1:4])) < 0.5 for k in seen):
            continue
        seen.append(key)
        out.append(2 * cyl.Radius())
    return out


def score(task: dict[str, Any], model_path: str | Path, engine: Engine | None = None) -> Result:
    e = engine or Engine()
    ex = task.get("expect", {})
    res = Result(task=task["id"])

    def check(ok: bool, what: str) -> None:
        (res.passed if ok else res.failed).append(what)

    ref = ModelRef.from_dict({"path": str(model_path), "printer": task.get("printer"),
                              "material": task.get("material")})
    b = e.build(ref)
    check(b["ok"], "builds without errors")
    if not b["ok"]:
        res.failed.append(f"build error: {b['summary'][:200]}")
        return res
    checks = b["checks"]
    errors = [f for f in checks["findings"] if f["severity"] == "error"]
    if "max_errors" in ex:
        check(len(errors) <= ex["max_errors"],
              f"print-check errors <= {ex['max_errors']} (got {len(errors)})")
    if ex.get("watertight", True):
        check(not any(f["check"] == "watertight" for f in checks["findings"]), "watertight")
    if ex.get("support_free"):
        check(not checks["supports"]["needed"],
              f"prints without supports (needs {checks['supports']['area_mm2']} mm^2)")
    lo = [min(bd["bbox_min"][i] for bd in b["bodies"]) for i in range(3)]
    hi = [max(bd["bbox_max"][i] for bd in b["bodies"]) for i in range(3)]
    size = sorted(h - l for h, l in zip(hi, lo))  # orientation-independent
    if "size_min" in ex:
        want = sorted(ex["size_min"])
        check(all(s >= w - 0.01 for s, w in zip(size, want)),
              f"at least {want} mm (got {[round(s, 1) for s in size]})")
    if "size_max" in ex:
        want = sorted(ex["size_max"])
        check(all(s <= w + 0.01 for s, w in zip(size, want)),
              f"at most {want} mm (got {[round(s, 1) for s in size]})")
    if "bodies" in ex:
        check(len(b["bodies"]) == ex["bodies"], f"{ex['bodies']} bodies (got {len(b['bodies'])})")
    if "filaments_min" in ex:
        n = len({bd["filament"] for bd in b["bodies"]})
        check(n >= ex["filaments_min"], f">= {ex['filaments_min']} colours (got {n})")
    if "params" in ex:
        have = {p["name"] for p in b["params"]}
        missing = [p for p in ex["params"] if p not in have]
        check(not missing, f"exposes params {ex['params']}" + (f" (missing {missing})"
                                                               if missing else ""))
    if "volume_max" in ex:
        vol = sum(bd["volume_mm3"] for bd in b["bodies"])
        check(vol <= ex["volume_max"], f"volume <= {ex['volume_max']} mm^3 (got {vol:.0f})")
    scene = e.scene(ref)
    if "holes" in ex:
        diams = [d for bd in scene.bodies if bd.is_brep for d in _holes(bd.shape)]
        for h in ex["holes"]:
            n = sum(h.get("d_min", 0) <= d <= h.get("d_max", 1e9) for d in diams)
            check(n >= h.get("count", 1),
                  f"{h.get('count', 1)} hole(s) {h.get('d_min', 0)}-{h.get('d_max', 'any')} mm "
                  f"(found {n}; all holes: {[round(d, 2) for d in diams]})")
    if "captive_inserts" in ex:
        n = sum(int(f["message"].split(" sealed")[0]) if f["message"][0].isdigit() else 1
                for f in checks["findings"] if f["check"] == "captive_insert")
        check(n >= ex["captive_inserts"],
              f">= {ex['captive_inserts']} sealed inserts with a pause (got {n})")
    if ex.get("text"):
        faces = sum(len(bd.shape.faces()) for bd in scene.bodies if bd.is_brep)
        check(faces >= 40, f"has text or detailed lettering ({faces} faces)")
    return res
