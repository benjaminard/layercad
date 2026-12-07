"""The engine's operations: everything the app and the AI can ask of a model.

Every operation takes the same model reference (a file path, optional unsaved code,
parameter overrides, and a profile) and builds through one cache, so building, checking,
rendering and exporting the same model only evaluates it once.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .api import Scene
from .backends import EvalResult, ModelError, evaluate
from .checks import assembly_collisions, run_checks, swing_collisions
from .export import FORMATS, export
from .lib.selectors import describe_edges, describe_faces
from .profiles import Profile, make_profile, use_profile


def model_printer(src: str) -> str | None:
    """A model file can say which printer it's for: a top-level `printer = "bambu_p1p"`."""
    import ast

    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "printer"
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            return node.value.value
    return None


@dataclass
class ModelRef:
    path: str
    code: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    printer: str = ""  # empty = the user's default from ~/.layercad/config.toml
    material: str = ""
    nozzle: float | None = None
    support_free: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ModelRef":
        from .config import load

        cfg = load()
        path = str(Path(d["path"]).expanduser().resolve())
        printer = d.get("printer")
        if not printer:  # the model's own `printer = "..."`, else the user's default
            try:
                src = d.get("code") if d.get("code") is not None else Path(path).read_text()
            except OSError:
                src = ""
            printer = model_printer(src) or cfg["printer"]
        return cls(path=path, code=d.get("code"),
                   params=d.get("params") or {}, printer=printer,
                   material=d.get("material") or cfg["material"], nozzle=d.get("nozzle"),
                   support_free=bool(d["support_free"]) if d.get("support_free") is not None
                   else bool(cfg["support_free"]))

    def profile(self) -> Profile:
        return make_profile(self.printer, self.material, self.nozzle,
                            support_free=self.support_free)

    def key(self) -> str:
        src = self.code if self.code is not None else Path(self.path).read_text()
        from .calibration import get as calibration

        cal = calibration(self.printer, self.material, self.profile().nozzle)
        blob = json.dumps([self.path, src, self.params, self.printer, self.material,
                           self.nozzle, self.support_free, cal], sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()


class Engine:
    def __init__(self, cache_size: int = 8):
        self._cache: OrderedDict[str, EvalResult] = OrderedDict()
        self._size = cache_size

    # --- building ------------------------------------------------------------------------
    def _build(self, ref: ModelRef) -> EvalResult:
        k = ref.key()
        if k in self._cache:
            self._cache.move_to_end(k)
            return self._cache[k]
        use_profile(ref.profile())
        res = evaluate(ref.path, code=ref.code, overrides=ref.params)
        self._cache[k] = res
        while len(self._cache) > self._size:
            self._cache.popitem(last=False)
        return res

    def build(self, ref: ModelRef, *, checks: bool = True) -> dict[str, Any]:
        """Build a model and summarise it: parameters, bodies, sizes, warnings, checks."""
        t0 = time.perf_counter()
        try:
            r = self._build(ref)
        except ModelError as e:
            return {"ok": False, "error": e.to_dict(), "summary": str(e)}
        out = {
            "ok": True,
            "params": r.params,
            "values": r.values,
            "bodies": [_body_info(b) for b in self.printed(ref).bodies],
            "orientation": _orientations(r.scene),
            "has_loads": any(b.loads for b in r.scene.bodies),     # strength() has work to do
            "warnings": r.warnings,
            "logs": r.logs[-4000:],
            "build_seconds": round(r.seconds, 3),
        }
        if checks:
            rep = run_checks(self.printed(ref), ref.profile())
            rep.findings.extend(assembly_collisions(r.scene))
            rep.findings.extend(swing_collisions(r.scene))
            out["checks"] = rep.to_dict()
            out["checks_summary"] = rep.summary()
            out["print_settings"] = self._settings(r.scene, rep)
        out["seconds"] = round(time.perf_counter() - t0, 3)
        out["summary"] = _summary(out)
        return out

    @staticmethod
    def _settings(scene: Scene, rep) -> dict[str, Any]:
        from .api import PrintSettings
        from .api.printsettings import describe

        ps = scene.print_settings or PrintSettings()
        needs_brim = any(f.check == "bed_contact" for f in rep.findings)
        s = ps.resolved(needs_brim=needs_brim)
        return {**s, "summary": describe(s)}

    def scene(self, ref: ModelRef) -> Scene:
        """The scene as modelled (for selectors and topology)."""
        return self._build(ref).scene

    def printed(self, ref: ModelRef) -> Scene:
        """The scene as it will be printed (print orientation applied, on the bed). Checks,
        export, renders and the viewer use this."""
        from .scene.orient import as_printed

        r = self._build(ref)
        cached = getattr(r, "_printed", None)
        if cached is None:
            cached = as_printed(r.scene)
            r._printed = cached  # type: ignore[attr-defined]
        return cached

    # --- for the viewer ----------------------------------------------------------------
    def meshes(self, ref: ModelRef, quality: str = "preview",
               layout: str = "printed") -> dict[str, Any]:
        """layout "designed": the model's own coordinates (assemblies look assembled);
        "plate": exactly as the 3MF export lays it out, each object in print orientation,
        packed over as many plates as needed (also returns the plates' corners);
        "printed": print orientation, each object kept at its own XY."""
        from .scene import display_mesh

        place: dict[str, Any] = {}
        plates: list[list[float]] = []
        if layout == "designed":
            scene = self._build(ref).scene
        else:
            scene = self.printed(ref)
            if layout == "plate":
                from .export.threemf import _layout

                objs = _layout(scene, ref.profile(), "preview")
                for o in objs:
                    for part in o.parts:
                        place[part.body.name] = o.place
                corners = {o.plate: o.plate_origin for o in objs}
                plates = [list(corners[k]) for k in sorted(corners)]
        bodies = []
        for b in scene.bodies:
            m = display_mesh(b, quality)
            at = place.get(b.name, lambda pts: pts)
            bodies.append({
                "name": b.name, "color": b.color, "filament": b.filament, "role": b.role,
                "positions": _b64(at(m.positions).astype(np.float32)),
                "indices": _b64(m.indices.astype(np.uint32)),
                "face_ids": _b64(m.face_ids.astype(np.uint32)),
                "edges": [_b64(at(e).astype(np.float32)) for e in m.edges],
            })
        return {"bodies": bodies, "plates": plates}

    # --- for the AI --------------------------------------------------------------------
    def render(self, ref: ModelRef, views: list[str] | None = None, size: int = 420,
               highlight_checks: bool = True, layout: str = "designed") -> bytes:
        """Pictures of the model. layout "designed": as built (assemblies assembled);
        "printed": as the 3MF lays the objects out on the bed. Views can also be cuts
        ("section:x", "section:z=5"). Print problems are found on the printed scene either
        way and marked on the same faces."""
        from .scene.render import render_sheet

        printed = self.printed(ref)
        scene = printed if layout == "printed" else self._build(ref).scene
        hl = None
        if highlight_checks:
            rep = run_checks(printed, ref.profile())
            hl = {}
            for f in rep.findings:
                if f.severity in ("error", "warning"):
                    hl.setdefault(f.body, set()).update(f.faces)
        places = None
        if layout == "printed" and len({b.object_name for b in scene.bodies}) > 1:
            places = self._plate_places(scene, ref.profile())
        return render_sheet(scene, tuple(views or ("iso", "front", "right", "top")), size, hl,
                            places)

    @staticmethod
    def _plate_places(scene: Scene, prof: Profile) -> dict[str, Any]:
        """Where the 3MF's plate layout puts each body: name -> function moving its points."""
        from .export.threemf import _layout

        return {p.body.name: o.place
                for o in _layout(scene, prof, "preview") for p in o.parts}

    def strength(self, ref: ModelRef, picture: bool = False) -> dict[str, Any]:
        """Simulate every body that says how it's held and loaded (Body(fixed=, loads=))."""
        from .scene.orient import matrix
        from .scene.render import heat_sheet
        from .strength import analyse

        scene = self._build(ref).scene
        todo = [b for b in scene.bodies if b.loads]
        if not todo:
            raise ValueError(
                "this model doesn't say what it has to hold. Add to its Body: "
                'fixed=[faces that hold it], loads=[Load(face(part, "+Z", "smallest"), kg=3)], '
                "with faces taken from the finished part (after the last cut).")
        prof = ref.profile()
        settings = self._settings(scene, run_checks(self.printed(ref), prof, only=["bed_contact"]))
        turns = _orientations(scene)
        out = []
        for b in todo:
            up = matrix(tuple(turns.get(b.object_name, (0, 0, 0)))).T @ np.array([0.0, 0.0, 1.0])
            r = analyse(b, prof, settings, up)
            d = r.to_dict()
            if r.factor < 3:
                d["options"] = self._stronger(b, prof, settings, up, r.factor)
                if d["options"]:
                    d["summary"] += "\nWithout changing the shape: " + "; ".join(
                        f"{o['what']} -> {o['factor']:.1f}x" for o in d["options"]) + "."
            if picture:
                d["png_base64"] = base64.b64encode(
                    heat_sheet(scene, b.name, r.centres, r.used)).decode()
            out.append(d)
        return {"bodies": out, "summary": "\n\n".join(d["summary"] for d in out)}

    def publish(self, ref: ModelRef, out: str, listing: dict | None = None) -> dict[str, Any]:
        """A folder ready to post on MakerWorld or Printables (see publish.py). `listing`:
        title, description, tags, category, license, profile_title, profile_description."""
        from .publish import make_package

        return make_package(self, ref, Path(out), listing)

    def fits(self, ref: ModelRef, within: float = 1.0) -> dict[str, Any]:
        """The gap between every two pieces that come within `within` mm where the model puts
        them (the assembled pose), and which fit that is on this printer and material."""
        from .checks import _manifold
        from .scene import print_mesh

        prof = ref.profile()
        groups: dict[str, list] = {}
        for b in self._build(ref).scene.bodies:
            if b.role == "part":
                groups.setdefault(b.object_name if b.group else b.name, []).append(b)
        mf, box = {}, {}
        for g, bodies in groups.items():
            try:
                parts = [_manifold(print_mesh(b, "export")) for b in bodies]
            except ValueError:
                continue
            m = parts[0]
            for p in parts[1:]:
                m = m + p
            mf[g], box[g] = m, np.array(m.bounding_box())
        named = sorted((prof.fit(k), k.replace("_", " ")) for k in prof.material.fits)
        pairs = []
        names = list(mf)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if (box[a][:3] - box[b][3:] > within).any() or (box[b][:3] - box[a][3:] > within).any():
                    continue
                over = float((mf[a] ^ mf[b]).volume())
                gap = 0.0 if over > 0.05 else round(float(mf[a].min_gap(mf[b], within)), 3)
                if over > 0.05:
                    what = f"overlap by {over:.1f} mm^3: they can't be there at the same time"
                elif gap >= within - 1e-6:
                    continue
                elif gap < 0.02:
                    play = _play(mf[a], mf[b], over)
                    what = "touch; " + (f"{b} can move " + ", ".join(
                        f"{d} {v:.2f} mm" if v < 1 else f"{d} freely" for d, v in play.items() if v > 0)
                        if any(play.values()) else f"{b} can't move at all")
                    stuck = [d for d, v in play.items() if v == 0]
                    if stuck and len(stuck) < 6:
                        what += f", not {', '.join(stuck)}"
                else:
                    near = min(named, key=lambda t: abs(t[0] - gap))
                    what = f"come within {gap:.2f} mm: " + (
                        "tighter than a press fit" if gap < named[0][0] - 0.02 else
                        "looser than any named fit" if gap > named[-1][0] + 0.08 else
                        f"about a {near[1]} fit ({near[0]:.2f})")
                pairs.append({"a": a, "b": b, "gap_mm": gap, "overlap_mm3": round(over, 2),
                              "summary": f"{a} and {b} {what}"})
        lines = [p["summary"] for p in pairs] or [
            "No two pieces come near each other where the model puts them. To measure fits, return "
            "the pieces in their assembled positions (each with its own group= and orientation=)."]
        return {"pairs": pairs, "summary": "\n".join(lines)}

    @staticmethod
    def _stronger(body, prof: Profile, settings: dict[str, Any], up: np.ndarray,
                  now: float) -> list[dict[str, Any]]:
        """What other print settings or another way up would do for a part that's too weak."""
        from .api import PrintSettings
        from .strength import analyse

        strong = PrintSettings("strong").resolved()
        tries: list[tuple[str, dict[str, Any], np.ndarray]] = []
        if strong["walls"] > settings["walls"] or strong["infill"] > settings["infill"]:
            tries.append(('PrintSettings("strong")', strong, up))
        for i, name in enumerate("XYZ"):
            if abs(up[i]) < 0.9:
                tries.append((f"layers stacked along {name}", settings, np.eye(3)[i]))
        solid = {**settings, "walls": max(8, 2 * settings["walls"])}
        tries.append((f"PrintSettings(walls={solid['walls']})", solid, up))
        out = [{"what": w, "factor": round(analyse(body, prof, s, u, limit=9000).factor, 2)}
               for w, s, u in tries]
        return sorted((o for o in out if o["factor"] > 1.15 * now), key=lambda o: -o["factor"])

    def sweep(self, ref: ModelRef, seconds: float = 90.0) -> dict[str, Any]:
        """Try every parameter at its limits (and each option), one at a time, then all the
        smallest and all the largest together. A slider someone can move must not break the
        model: reports what stops building or stops printing compared with the current values."""
        base = self._build(ref)
        have = {f.message for f in self._errors(ref)}
        tries: list[dict[str, Any]] = []
        lows, highs = {}, {}
        for p in base.params:
            n, now = p["name"], base.values[p["name"]]
            if p["kind"] == "number":
                for key, store in (("min", lows), ("max", highs)):
                    if p[key] is not None:
                        store[n] = p[key]
                        if p[key] != now:
                            tries.append({n: p[key]})
            elif p["kind"] == "bool":
                tries.append({n: not now})
            elif p["kind"] == "choice":
                tries += [{n: o} for o in p["options"] if o != now][:8]
        tries += [t for t in (lows, highs) if len(t) > 1]
        t0, tested, broken = time.perf_counter(), 0, []
        for t in tries:
            if time.perf_counter() - t0 > seconds:
                break
            tested += 1
            r = ModelRef(**{**ref.__dict__, "params": {**ref.params, **t}})
            try:
                new = [f.message for f in self._errors(r) if f.message not in have]
                if new:
                    broken.append({"params": t, "kind": "print", "problem": new[0]})
            except ModelError as e:
                broken.append({"params": t, "kind": "build", "problem": str(e).split("\n")[0]})

        def say(t: dict[str, Any]) -> str:
            return ("all at their smallest" if t == lows and len(t) > 1 else
                    "all at their largest" if t == highs and len(t) > 1 else
                    ", ".join(f"{k}={v}" for k, v in t.items()))

        head = (f"All {tested} parameter settings build and print." if not broken else
                f"{len(broken)} of {tested} parameter settings break the model:")
        lines = [head] + [f"- {say(b['params'])}: "
                          f"{'does not build' if b['kind'] == 'build' else 'will not print'}: "
                          f"{b['problem']}" for b in broken]
        if broken:
            lines.append("Tighten that parameter's min/max, or make the code cope (clamp a fillet "
                         "to the wall it's on, derive sizes from each other).")
        if tested < len(tries):
            lines.append(f"({len(tries) - tested} settings not tried: out of time.)")
        if not tries:
            lines = ["This model has no parameters with limits or options to try."]
        return {"tested": tested, "skipped": len(tries) - tested, "broken": broken,
                "summary": "\n".join(lines)}

    def _errors(self, ref: ModelRef) -> list:
        """What stops this from printing."""
        return [f for f in run_checks(self.printed(ref), ref.profile()).findings
                if f.severity == "error"]

    def check(self, ref: ModelRef) -> dict[str, Any]:
        rep = run_checks(self.printed(ref), ref.profile())
        scene = self._build(ref).scene
        rep.findings.extend(assembly_collisions(scene))
        rep.findings.extend(swing_collisions(scene))
        return {**rep.to_dict(), "summary": rep.summary()}

    def topology(self, ref: ModelRef, body: str | None = None, kind: str = "faces",
                 var: str = "part") -> dict[str, Any]:
        scene = self.scene(ref)
        b = scene.body(body) if body else scene.bodies[0]
        if not b.is_brep:
            return {"body": b.name, "error": "mesh bodies have no faces or edges to select"}
        items = describe_faces(b.shape, var) if kind == "faces" else describe_edges(b.shape, var)
        return {"body": b.name, kind: items}

    def selector(self, ref: ModelRef, body: str | None, kind: str, index: int,
                 var: str = "part") -> dict[str, Any]:
        """Selector code for one picked face or edge."""
        from .lib.selectors import edge_selector, face_selector

        scene = self.scene(ref)
        b = scene.body(body) if body else scene.bodies[0]
        if var == "part":  # use the variable the model actually holds this body in
            from .codeedit import body_vars

            src = ref.code if ref.code is not None else Path(ref.path).read_text()
            try:
                var = body_vars(src).get(b.name, "part")
            except SyntaxError:
                pass
        fn = face_selector if kind == "face" else edge_selector
        items = b.shape.faces() if kind == "face" else b.shape.edges()
        item = items[index]
        info: dict[str, Any] = {"body": b.name, "kind": kind, "index": index, "var": var,
                                "selector": fn(b.shape, index, var),
                                "type": item.geom_type.name.lower()}
        if kind == "face":
            info["area"] = round(item.area, 2)
            info["flat"] = item.geom_type.name == "PLANE"
            info["hole"] = item.geom_type.name == "CYLINDER"
        else:
            info["length"] = round(item.length, 2)
        return info

    def support_free(self, ref: ModelRef) -> dict[str, Any]:
        """Plan (and verify) making the model print without supports: best orientation,
        then teardrops / gussets / advice. Returns the patched code but writes nothing."""
        from .support import make_support_free

        src = ref.code if ref.code is not None else Path(ref.path).read_text()
        plan = make_support_free(self.scene(ref), ref.profile(), src)
        out = plan.to_dict()
        if plan.code:  # prove the patched model builds, and measure what's left
            patched = ModelRef(path=ref.path, code=plan.code, params=ref.params,
                               printer=ref.printer, material=ref.material,
                               nozzle=ref.nozzle, support_free=ref.support_free)
            b = self.build(patched)
            if not b["ok"]:
                out["code"] = None
                out["summary"] += ("\nThe patched model didn't build, so nothing was "
                                   f"changed: {b['summary']}")
            else:
                left = b["checks"]["supports"]
                out["after_area_mm2"] = left["area_mm2"]
                out["summary"] += ("\nResult: prints without supports." if not left["needed"]
                                   else f"\nResult: still needs support under "
                                        f"{left['area_mm2']:.0f} mm^2 (see advice above).")
        else:
            out["after_area_mm2"] = out["after_orientation_area_mm2"]
        return out

    def slice(self, ref: ModelRef) -> dict[str, Any]:
        """Slice every piece with a real slicer (OrcaSlicer): time, filament, supports."""
        from .slicer import slice_scene

        scene = self.printed(ref)
        rep = run_checks(scene, ref.profile())
        supports = {b.object_name for b in scene.bodies if b.name in rep.supports["bodies"]}
        return slice_scene(scene, ref.profile(), self._settings(scene, rep), supports).to_dict()

    def export(self, ref: ModelRef, out: str, fmt: str | None = None,
               force: bool = False, slice: bool = False,
               info: dict[str, str] | None = None) -> dict[str, Any]:
        """Export, running print checks first. Errors block the export unless force=True.
        slice=True also slices it with a real slicer when one is installed."""
        scene = self.printed(ref)
        prof = ref.profile()
        rep = run_checks(scene, prof)
        if rep.verdict == "errors" and not force:
            return {"ok": False, "exported": None, "checks": rep.to_dict(),
                    "summary": "Not exported: print checks found errors.\n" + rep.summary()}
        kw = {}
        fmt = (fmt or Path(out).suffix.lstrip(".")).lower()
        if fmt == "3mf":
            from .scene.render import moved_meshes, render_view
            import io

            buf = io.BytesIO()
            places = self._plate_places(scene, prof)     # the picture shows the plate
            render_view(scene, "iso", 512, meshes=moved_meshes(scene, places)).save(buf, "PNG")
            kw = {"thumbnail": buf.getvalue(), "title": Path(ref.path).stem, "info": info,
                  "settings": self._settings(scene, rep),
                  # (piece, height): the export puts each pause on that piece's plate
                  "pauses": [(scene.body(f.body).object_name, f.value) for f in rep.findings
                             if f.check == "captive_insert"],
                  # pieces that still need supports get them switched on in the slicer, so
                  # nothing prints in mid-air (Make support-free avoids needing them)
                  "supports": {b.object_name for b in scene.bodies
                               if b.name in rep.supports["bodies"]}}
        path = export(scene, Path(out).expanduser(), prof, fmt, **kw)
        result = {"ok": True, "exported": str(path), "format": fmt, "checks": rep.to_dict(),
                  "summary": f"Exported {path}.\n{rep.summary()}"}
        if slice:
            try:
                sl = self.slice(ref)
                result["slice"] = sl
                result["summary"] += "\n" + sl["summary"]
            except Exception as e:  # no slicer, no presets: the export still stands
                result["summary"] += f"\n(No slicer check: {e})"
        return result


def _play(a, b, rest: float) -> dict[str, float]:
    """How far piece b can slide each way (mm, 1 = at least 1 mm) before it runs into a."""
    out = {}
    for i, axis in enumerate("XYZ"):
        for sign in (1, -1):
            free = 0.0
            for d in (0.04, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.75, 1.0):
                v = [0.0, 0.0, 0.0]
                v[i] = sign * d
                if float((a ^ b.translate(v)).volume()) - rest > 0.02:
                    break
                free = d
            out[f"{'+' if sign > 0 else '-'}{axis}"] = free
    return out


def _orientations(scene: Scene) -> dict[str, list[float]]:
    from .scene.orient import group_orientations

    return {g: list(o) for g, o in group_orientations(scene).items()}


def _b64(a: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()


def _body_info(b) -> dict[str, Any]:
    from .scene import print_mesh

    tm = print_mesh(b, "preview")
    lo, hi = tm.bounds
    return {"name": b.name, "color": b.color, "filament": b.filament, "role": b.role,
            "group": b.object_name, "volume_mm3": round(float(tm.volume), 2),
            "size_mm": [round(float(x), 2) for x in hi - lo],
            "bbox_min": [round(float(x), 2) for x in lo],
            "bbox_max": [round(float(x), 2) for x in hi],
            "faces": len(b.shape.faces()) if b.is_brep else None}


def _summary(out: dict[str, Any]) -> str:
    lines = []
    for b in out["bodies"]:
        s = b["size_mm"]
        lines.append(f"- {b['name']} (filament {b['filament']}, {b['color']}): "
                     f"{s[0]} x {s[1]} x {s[2]} mm, {b['volume_mm3'] / 1000:.2f} cm^3")
    if out["warnings"]:
        lines += [f"warning: {w}" for w in out["warnings"]]
    if "print_settings" in out:
        lines.append("Print settings: " + out["print_settings"]["summary"])
    if "checks_summary" in out:
        lines.append(out["checks_summary"])
    return "Built OK in %.2fs.\n" % out["build_seconds"] + "\n".join(lines)


__all__ = ["Engine", "ModelRef", "FORMATS"]
