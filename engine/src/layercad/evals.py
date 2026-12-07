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
    hole_spacing = [58, 49]            distances that must exist between parallel holes
                                       (within hole_spacing_tol = 0.3 mm)
    holds = [{size = [60, 40, 20]}]    an object this big fits inside one piece, with
                                       material on at least `sides` of its 6 sides
                                       (default 5: an open-topped box). Round things:
                                       {d = 10.5, length = 40}
    lean = {angle = 65, tol = 4, area_min = 1000}   two large flat faces at this angle
    bodies_min = 2                     at least this many bodies
    solids_min = 2                     separate solids (print-in-place parts stay free)
    intent = ["watertight"]            print settings intent is one of these
    works_with = [{rod = 12}]          also builds, with no print errors, with these params
    min_strength = 3                   strength_check: every loaded body holds 3x its load
    load_kg_min = 8                    ... and the model declares at least this load
    text = true                        has engraved/embossed text (many small faces)
    captive_inserts = 2                sealed magnet/nut pockets recognised (print pauses)
    volume_max = 50000                 mm^3, to catch solid blocks where a shell was asked
    swing_min = 90                     a hinged body (Body(swing=...)) turns at least this
                                       many degrees and the swing check finds nothing in its way
    fits = true                        the pieces are shown assembled (at least two come within
                                       1 mm of each other) and none overlap: they go together

A task can start from files (`files = ["jar.stl"]`): evals/fixtures/<name> is copied into
the models folder's imports/ before the agent starts.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .engine import Engine, ModelRef
from .evalgeom import best_hold, face_angles, holes, mesh_holes, spacings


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


def score_sandboxed(task: dict[str, Any], model_path: str | Path) -> Result:
    """`score()` with the model's code in the sandboxed worker, as the app runs it: the model
    being scored was written by an AI."""
    from .server.pool import run_sandboxed

    return run_sandboxed(score, task, str(model_path),
                         writable=[Path(model_path).resolve().parent])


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
    if "bodies_min" in ex:
        check(len(b["bodies"]) >= ex["bodies_min"],
              f">= {ex['bodies_min']} bodies (got {len(b['bodies'])})")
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
    breps = [bd.shape for bd in scene.bodies if bd.is_brep]
    found = []
    if {"holes", "hole_spacing"} & ex.keys():
        from .scene import print_mesh

        found = [h for s in breps for h in holes(s)]
        found += [h for bd in scene.bodies if not bd.is_brep and bd.role == "part"
                  for h in mesh_holes(print_mesh(bd, "export"))]
    if "holes" in ex:
        diams = [h.d for h in found]
        for h in ex["holes"]:
            n = sum(h.get("d_min", 0) <= d <= h.get("d_max", 1e9) for d in diams)
            check(n >= h.get("count", 1),
                  f"{h.get('count', 1)} hole(s) {h.get('d_min', 0)}-{h.get('d_max', 'any')} mm "
                  f"(found {n}; all holes: {[round(d, 2) for d in diams]})")
    if "hole_spacing" in ex:
        have_d = spacings(found)
        tol = ex.get("hole_spacing_tol", 0.3)
        for want_d in ex["hole_spacing"]:
            near = min(have_d, key=lambda d: abs(d - want_d), default=None)
            check(near is not None and abs(near - want_d) <= tol,
                  f"holes {want_d} mm apart (closest: "
                  f"{'no parallel holes' if near is None else f'{near:.2f}'})")
    for h in ex.get("holds", []):
        from .scene import print_mesh

        groups: dict[str, list] = {}
        for bd in scene.bodies:
            if bd.role == "part":
                groups.setdefault(bd.object_name, []).append(print_mesh(bd, "preview"))
        item = [h["d"], h["length"]] if "d" in h else h["size"]
        sides = max((best_hold(ms, item, round_="d" in h) for ms in groups.values()), default=-1)
        need = h.get("sides", 5)
        what = f"{h['d']} x {h['length']} mm round" if "d" in h else f"{h['size']} mm"
        check(sides >= need, f"holds a {what} object, {need} sides enclosed "
                             f"({'it does not fit' if sides < 0 else f'got {sides}'})")
    if "lean" in ex:
        ln = ex["lean"]
        angles = [x for s in breps for x in face_angles(s, ln.get("area_min", 1000))]
        check(any(abs(x - ln["angle"]) <= ln.get("tol", 4) for x in angles),
              f"large faces at {ln['angle']} deg (got {angles})")
    if "solids_min" in ex:
        n = sum(len(s.solids()) for s in breps)
        check(n >= ex["solids_min"], f">= {ex['solids_min']} separate solids (got {n})")
    if "intent" in ex:
        got = scene.print_settings.intent if scene.print_settings else "standard"
        check(got in ex["intent"], f"print settings for {' or '.join(ex['intent'])} (got {got})")
    if "min_strength" in ex:
        try:
            s = e.strength(ref)["bodies"]
        except ValueError as err:
            check(False, f"can be strength-checked ({str(err)[:100]})")
        else:
            worst = min(x["factor"] for x in s)
            check(worst >= ex["min_strength"], f"holds {ex['min_strength']}x its load (got {worst})")
            if "load_kg_min" in ex:
                kg = max(x["load_kg"] for x in s)
                check(kg >= ex["load_kg_min"] - 0.01, f"designed for {ex['load_kg_min']} kg (got {kg})")
    for over in ex.get("works_with", []):
        v = e.build(ModelRef.from_dict({"path": str(model_path), "printer": task.get("printer"),
                                        "material": task.get("material"), "params": over}))
        bad = [f["message"] for f in v["checks"]["findings"] if f["severity"] == "error"] \
            if v["ok"] else [v["summary"]]
        check(not bad, f"still works with {over}" + (f": {bad[0][:120]}" if bad else ""))
    if "captive_inserts" in ex:
        n = sum(int(f["message"].split(" sealed")[0]) if f["message"][0].isdigit() else 1
                for f in checks["findings"] if f["check"] == "captive_insert")
        check(n >= ex["captive_inserts"],
              f">= {ex['captive_inserts']} sealed inserts with a pause (got {n})")
    if "swing_min" in ex:
        movers = [bd for bd in scene.bodies if bd.swing is not None]
        span = max((abs(bd.swing.range[1] - bd.swing.range[0]) for bd in movers), default=0)
        hits = [f["message"] for f in checks["findings"] if f["check"] == "swing"]
        check(span >= ex["swing_min"] - 0.01 and not hits,
              f"swings {ex['swing_min']} deg without hitting anything (" +
              ("no Body(swing=...) declared" if not movers else
               hits[0][:120] if hits else f"declared {span:g} deg") + ")")
    if ex.get("fits"):
        pairs = e.fits(ref)["pairs"]
        over = [p["summary"] for p in pairs if p["overlap_mm3"] > 0.05]
        check(bool(pairs) and not over, "pieces go together without overlapping (" +
              (over[0][:120] if over else "not shown assembled" if not pairs else "ok") + ")")
    if ex.get("text"):
        faces = sum(len(bd.shape.faces()) for bd in scene.bodies if bd.is_brep)
        check(faces >= 40, f"has text or detailed lettering ({faces} faces)")
    return res
