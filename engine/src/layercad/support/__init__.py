"""Make a model print without supports.

    plan = make_support_free(scene, profile, code)

1. Orientation: for every object, find the way to lay it on the bed that needs the least
   support (support/orient.py). This never changes the design.
2. Fixes: for what's left, suggest code per face (support/fixes.py): teardrops for
   sideways holes, 45 deg gussets under ledges, advice for the rest.
3. Patch: write the new orientation and the fix lines into the model's code
   (codeedit.py). The caller rebuilds the patched code to confirm the result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..api import Scene
from ..checks import run_checks
from ..codeedit import (body_vars, insert_before_return, set_body_orientation,
                        set_print_orientation, set_print_orientations)
from ..profiles import Profile
from ..scene.orient import as_printed, group_orientations, matrix
from .fixes import Fix, suggest, try_fix
from .orient import OrientResult, _with_orientation, best_orientation


@dataclass
class Plan:
    before_area: float
    after_orient_area: float
    orientations: list[OrientResult]
    fixes: list[Fix] = field(default_factory=list)
    code: str | None = None  # patched source (None if nothing to change)

    @property
    def advice(self) -> list[Fix]:
        return [f for f in self.fixes if not f.code]

    def to_dict(self) -> dict[str, Any]:
        return {
            "before_area_mm2": round(self.before_area, 1),
            "after_orientation_area_mm2": round(self.after_orient_area, 1),
            "orientations": [{"group": o.group, "rotation": list(o.rotation),
                              "before_mm2": round(o.before_area, 1),
                              "after_mm2": round(o.after_area, 1), "improved": o.improved,
                              "for_strength": bool(getattr(o, "for_strength", False))}
                             for o in self.orientations],
            "fixes": [f.to_dict() for f in self.fixes],
            "code": self.code,
            "summary": self.summary(),
        }

    def summary(self) -> str:
        lines = []
        if self.before_area <= 0.5 and not any(o.improved for o in self.orientations):
            return "Already prints without supports. Nothing to change."
        if self.before_area > 0.5:
            lines.append(f"Needs support under {self.before_area:.0f} mm^2 now.")
        for o in self.orientations:
            lines.append("- orientation: " + o.describe())
        coded = [f for f in self.fixes if f.code]
        for f in coded:
            lines.append(f"- fix {f.body} face {f.face} ({f.kind}): {f.description}")
            lines.append(f"    {f.code}")
        for f in self.advice:
            lines.append(f"- {f.body} face {f.face}: {f.description}")
        if self.after_orient_area <= 0.5 and self.before_area > 0.5:
            lines.append("Re-orienting alone makes it support-free.")
        elif not coded and self.after_orient_area > 0.5:
            lines.append("No automatic geometry fix found for the remaining overhangs.")
        return "\n".join(lines)


def make_support_free(scene: Scene, profile: Profile, code: str | None) -> Plan:
    current = group_orientations(scene)
    first = run_checks(as_printed(scene), profile, only=["overhang", "island"])
    before = first.supports["area_mm2"]
    obj = {b.name: b.object_name for b in scene.bodies}
    needy = {obj[b] for b in first.supports["bodies"] if b in obj}
    plan = Plan(before_area=before, after_orient_area=before, orientations=[])
    load = getattr(scene.print_settings, "load", None) if scene.print_settings else None
    if before <= 0.5 and load is None:
        return plan

    # 1. orientation, object by object
    trial = scene
    for g in current:
        if load is None and g not in needy:
            continue  # already prints without supports: leave it as designed (and save time)
        res = best_orientation(trial, profile, g, current[g])
        plan.orientations.append(res)
        if res.improved:
            trial = _with_orientation(trial, g, res.rotation)
    new_orients = group_orientations(trial)
    rep = run_checks(as_printed(trial), profile, only=["overhang", "island"])
    plan.after_orient_area = rep.supports["area_mm2"]

    # 2. fixes for what's left, worked out in model coordinates
    vars_ = body_vars(code) if code else {}
    for f in rep.findings:
        if f.severity not in ("warning", "error"):
            continue
        body = scene.body(f.body)
        if not body.is_brep:
            plan.fixes.append(Fix(f.body, -1, "manual", "mesh models can't be edited "
                                  "automatically; allow supports or reorient"))
            continue
        rot = new_orients[body.object_name]
        up = matrix(rot).T @ np.array([0.0, 0.0, 1.0])  # print-up in model coordinates
        heights = [np.dot((v.X, v.Y, v.Z), up) for v in body.shape.vertices()]
        bed = min(heights) if heights else 0.0
        var = vars_.get(f.body, "part")
        for face_idx in f.faces:
            fix = suggest(body.shape, face_idx, f.body, var, up, bed)
            if fix.code and not try_fix(body.shape, var, fix.code):
                fix = Fix(f.body, face_idx, "manual",
                          f"{fix.description} (the automatic {fix.kind} failed on this shape)")
            if fix.code and any(x.code == fix.code for x in plan.fixes):
                continue
            plan.fixes.append(fix)

    # 3. patch the code
    if code:
        new = code
        changed = {o.group: o.rotation for o in plan.orientations if o.improved}
        if changed:
            groups = set(group_orientations(scene))
            if len(groups) == 1:
                new = set_print_orientation(new, next(iter(changed.values())))
            else:
                try:
                    patched = set_body_orientation(new, changed,
                                                   {b.name: b.object_name for b in scene.bodies})
                except ValueError:
                    patched = new
                # Body(...) calls built in a loop can't be edited in place: fall back to
                # the module-level table, which works for any code
                new = patched if patched != new else set_print_orientations(new, changed)
        lines = [f.code for f in plan.fixes if f.code]
        if lines:
            new = insert_before_return(new, lines)
        plan.code = new if new != code else None
    return plan
