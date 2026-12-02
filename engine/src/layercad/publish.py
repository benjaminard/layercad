"""Everything needed to post a model on MakerWorld or Printables, in one folder.

    exports/hook-publish/
      hook.3mf           colours, plates and print settings, opens as a project
      stl/*.stl          one file per piece, lying as it prints
      cover.png          the assembled model     plate.png  as it prints     inside.png  cut open
      description.md     what it is, sizes, print time, filament, adjustable parameters

Nothing is uploaded: the user checks it and posts it. Pictures are drawings of the model, so a
photo of the real print should replace the cover.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image

from .scene.render import moved_meshes, render_view

if TYPE_CHECKING:
    from .engine import Engine, ModelRef


def _picture(scene, view: str, path: Path, places=None, size: int = 1200) -> None:
    """A clean 4:3 picture: drawn at twice the size and scaled down, so edges are smooth."""
    big = render_view(scene, view, size * 2, meshes=moved_meshes(scene, places), places=places,
                      dims=False)
    big.paste(big.getpixel((big.width - 1, big.height - 1)), (0, 0, 400, 24))     # the view's name
    im = big.resize((size, size), Image.LANCZOS)
    cut = (size - size * 3 // 4) // 2
    im.crop((0, cut, size, size - cut)).save(path, "PNG", optimize=True)


def _title(stem: str) -> str:
    return stem.replace("_", " ").replace("-", " ").strip().capitalize()


def _about(src: str) -> str:
    """The model file's own docstring is the description."""
    try:
        return " ".join((ast.get_docstring(ast.parse(src)) or "").split())
    except SyntaxError:
        return ""


def _time(s: float) -> str:
    m = round(s / 60)
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def make_package(engine: "Engine", ref: "ModelRef", out: Path) -> dict[str, Any]:
    stem = Path(ref.path).stem
    src = ref.code if ref.code is not None else Path(ref.path).read_text()
    b = engine.build(ref)
    if not b["ok"]:
        return {"ok": False, "summary": b["summary"]}
    out.mkdir(parents=True, exist_ok=True)
    r = engine.export(ref, str(out / f"{stem}.3mf"), "3mf")
    if not r["ok"]:
        return {"ok": False, "summary": r["summary"]}
    printed, scene, prof = engine.printed(ref), engine.scene(ref), ref.profile()

    from .api import Scene
    from .export import export

    groups: dict[str, list] = {}
    for body in printed.bodies:
        if body.role == "part":
            groups.setdefault(body.object_name, []).append(body)
    (out / "stl").mkdir(exist_ok=True)
    for old in (out / "stl").glob("*.stl"):
        old.unlink()
    for g, bodies in groups.items():
        name = re.sub(r"[^\w-]+", "_", stem if len(groups) == 1 else g)
        export(Scene(*bodies), out / "stl" / f"{name}.stl", prof, "stl")
    _picture(scene, "iso", out / "cover.png")
    _picture(printed, "iso", out / "plate.png", engine._plate_places(printed, prof))
    inside = any(len(g) > 1 for g in groups.values()) or len(groups) > 1
    if inside:
        _picture(scene, "section:y", out / "inside.png")

    lines = [f"# {_title(stem)}", "", _about(src) or "(Say what it's for and why you made it.)", "",
             "## Printing", ""]
    sup = b["checks"]["supports"]["needed"]
    lines.append(f"- {'Needs supports (switched on in the 3MF).' if sup else 'No supports needed.'}")
    lines.append(f"- Material: {prof.material.name}. Settings: {b['print_settings']['summary']}.")
    try:
        s = engine.slice(ref)
        lines.append(f"- About {_time(s['time_s'])} and {s['weight_g']:.0f} g on a "
                     f"{prof.printer.name} with a {prof.nozzle:g} mm nozzle.")
    except Exception:       # no slicer installed
        pass
    colours = sorted({x["filament"] for x in b["bodies"]})
    if len(colours) > 1:
        lines.append(f"- {len(colours)} colours.")
    for f in b["checks"]["findings"]:
        if f["check"] == "captive_insert":
            lines.append(f"- {f['message'][0].upper()}{f['message'][1:]}.")
    lines += ["", "## Parts", ""]
    for x in b["bodies"]:
        lines.append(f"- {x['name']}: {' x '.join(f'{v:.0f}' for v in x['size_mm'])} mm")
    if b["params"]:
        lines += ["", "## Adjustable", ""]
        for p in b["params"]:
            rng = f" ({p['min']:g} to {p['max']:g})" if p["kind"] == "number" and \
                p["min"] is not None and p["max"] is not None else ""
            lines.append(f"- {p['label']}: {b['values'][p['name']]}{rng}"
                         + (f": {p['help']}" if p["help"] else ""))
    lines += ["", "Designed with LayerCAD.", ""]
    if "remix(" in src or "remix_parts(" in src:
        lines += ["**Before posting: this is built on someone else's model. Credit them, link the "
                  "original, and check that its license allows remixes.**", ""]
    (out / "description.md").write_text("\n".join(lines))
    files = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())
    return {"ok": True, "folder": str(out), "files": files,
            "summary": f"Ready to post, in {out}:\n" + "\n".join(f"- {f}" for f in files)
            + "\nRead description.md first, and use a photo of the real print as the cover if you "
              "can. Nothing was uploaded."
            + ("\nIt's a remix: credit the original and check its license first."
               if "remix(" in src or "remix_parts(" in src else "")}
