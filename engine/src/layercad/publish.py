"""Everything needed to post a model on MakerWorld or Printables, in one folder.

    exports/hook-publish/
      listing.md         the MakerWorld form, field by field, in its order, ready to paste
      listing.json       the same listing (title, tags, ...), reused when the package is remade
      hook.3mf           the print profile: complete Bambu Studio settings, title and credit
                         filled in, checked with Bambu Studio's own slicer (MakerWorld's)
      hook.step          raw model file (MakerWorld asks for STEP); stl/*.stl one per piece
      cover.png          4:3 cover   cover_3x4.png  3:4 app cover
      plate.png          as it prints              inside.png    cut open
      photos/            the user's photos of the real print (MakerWorld requires 3 or more)
      description.md     the same description in Markdown, for Printables

Nothing is uploaded: MakerWorld has no upload API, so the user checks it and posts it.
The AI writes the listing (`listing`: title, description, tags, category, license,
profile_title, profile_description); anything it leaves out is filled from the model.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image

from .export.threemf import CREDIT
from .scene.render import moved_meshes, render_view

if TYPE_CHECKING:
    from .engine import Engine, ModelRef

# MakerWorld's form limits
NAME_MAX, PROFILE_NAME_MAX, TAGS_MAX = 50, 60, 50
PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif"}
LISTING_KEYS = ("title", "description", "tags", "category", "license", "profile_title",
                "profile_description")


def _picture(scene, view: str, path: Path, places=None, size: int = 1200,
             aspect: tuple[int, int] = (4, 3)) -> None:
    """A clean picture (4:3 or 3:4): drawn at twice the size and scaled down, so edges are
    smooth."""
    big = render_view(scene, view, size * 2, meshes=moved_meshes(scene, places), places=places,
                      dims=False)
    big.paste(big.getpixel((big.width - 1, big.height - 1)), (0, 0, 400, 24))     # the view's name
    im = big.resize((size, size), Image.LANCZOS)
    w, h = aspect
    if w >= h:
        cut = (size - size * h // w) // 2
        im = im.crop((0, cut, size, size - cut))
    else:
        cut = (size - size * w // h) // 2
        im = im.crop((cut, 0, size - cut, size))
    im.save(path, "PNG", optimize=True)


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


def _listing(out: Path, given: dict | None) -> dict[str, Any]:
    """What the AI wrote now, else what it wrote last time (listing.json)."""
    old: dict = {}
    if (out / "listing.json").exists():
        try:
            old = json.loads((out / "listing.json").read_text())
        except ValueError:
            pass
    new = {k: v for k, v in (given or {}).items() if k in LISTING_KEYS and v}
    return {**{k: v for k, v in old.items() if k in LISTING_KEYS}, **new}


def make_package(engine: "Engine", ref: "ModelRef", out: Path,
                 listing: dict | None = None) -> dict[str, Any]:
    stem = Path(ref.path).stem
    src = ref.code if ref.code is not None else Path(ref.path).read_text()
    b = engine.build(ref)
    if not b["ok"]:
        return {"ok": False, "summary": b["summary"]}
    out.mkdir(parents=True, exist_ok=True)
    prof = ref.profile()
    lst = _listing(out, listing)
    remix = "remix(" in src or "remix_parts(" in src
    sup = b["checks"]["supports"]["needed"]
    ps = b["print_settings"]
    title = lst.get("title") or _title(stem)
    about = lst.get("description") or _about(src) or "(Say what it's for and why you made it.)"
    profile_title = lst.get("profile_title") or (
        f"{prof.layer_height:g}mm layer, {ps['walls']} walls, {ps['infill']}% infill"
        + ("" if sup else ", no supports"))
    colours = sorted({x["filament"] for x in b["bodies"]})

    # --- the 3MF, with the listing in its project information --------------------------
    info = {"Title": title, "Description": f"{about}\n\n{CREDIT}.",
            "ProfileTitle": profile_title, "License": lst.get("license", ""),
            "ProfileDescription": lst.get("profile_description", "")}
    r = engine.export(ref, str(out / f"{stem}.3mf"), "3mf", info=info)
    if not r["ok"]:
        return {"ok": False, "summary": r["summary"]}
    from .export.bambu_presets import bambu_check

    check = bambu_check(out / f"{stem}.3mf")

    printed, scene = engine.printed(ref), engine.scene(ref)
    from .api import Scene
    from .export import export

    # --- raw model files --------------------------------------------------------------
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
    step = out / f"{stem}.step"
    try:
        export(scene, step, prof, "step")
    except (ValueError, RuntimeError):         # mesh-only models (remixes, OpenSCAD)
        step.unlink(missing_ok=True)

    # --- pictures -----------------------------------------------------------------------
    _picture(scene, "iso", out / "cover.png")
    _picture(scene, "iso", out / "cover_3x4.png", aspect=(3, 4))
    _picture(printed, "iso", out / "plate.png", engine._plate_places(printed, prof))
    inside = any(len(g) > 1 for g in groups.values()) or len(groups) > 1
    if inside:
        _picture(scene, "section:y", out / "inside.png")
    (out / "photos").mkdir(exist_ok=True)
    photos = sorted(p.name for p in (out / "photos").iterdir() if p.suffix.lower() in PHOTO_EXTS)

    # --- facts for the description ------------------------------------------------------
    printing = ["Needs supports (switched on in the 3MF)." if sup else "No supports needed.",
                f"{prof.material.name}, {ps['summary']}."]
    if check["ok"]:
        t = sum(p["time_s"] for p in check["plates"])
        g = sum(p["weight_g"] for p in check["plates"])
        plates = f" on {len(check['plates'])} plates" if len(check["plates"]) > 1 else ""
        printing.append(f"About {_time(t)} and {g:.0f} g{plates} on a {prof.printer.name} "
                        f"with a {prof.nozzle:g} mm nozzle.")
    else:
        try:
            s = engine.slice(ref)
            printing.append(f"About {_time(s['time_s'])} and {s['weight_g']:.0f} g on a "
                            f"{prof.printer.name} with a {prof.nozzle:g} mm nozzle.")
        except Exception:       # no slicer installed
            pass
    if len(colours) > 1:
        printing.append(f"{len(colours)} colours.")
    inserts = [f["message"] for f in b["checks"]["findings"] if f["check"] == "captive_insert"]
    printing += [f"{m[0].upper()}{m[1:]}." for m in inserts]
    parts = [f"{x['name'].capitalize()}: {' × '.join(f'{v:.0f}' for v in x['size_mm'])} mm"
             for x in b["bodies"] if x["role"] == "part"]
    adjustable = []
    for p in b["params"]:
        rng = f" ({p['min']:g} to {p['max']:g})" if p["kind"] == "number" and \
            p["min"] is not None and p["max"] is not None else ""
        adjustable.append(f"{p['label']}: {b['values'][p['name']]}{rng}"
                          + (f": {p['help']}" if p["help"] else ""))

    # description.md: Markdown, for Printables
    md = [f"# {title}", "", about, "", "## Printing", "", *[f"- {x}" for x in printing],
          "", "## Parts", "", *[f"- {x}" for x in parts]]
    if adjustable:
        md += ["", "## Adjustable", "", *[f"- {x}" for x in adjustable]]
    md += ["", f"{CREDIT}.", ""]
    if remix:
        md += ["**Before posting: this is built on someone else's model. Credit them, link the "
               "original, and check that its license allows remixes.**", ""]
    (out / "description.md").write_text("\n".join(md))

    # plain text for MakerWorld's editor (it doesn't read Markdown)
    plain = [about, "", "Printing", *[f"• {x}" for x in printing], "", "Parts",
             *[f"• {x}" for x in parts]]
    if adjustable:
        plain += ["", "Adjustable", *[f"• {x}" for x in adjustable]]
    plain += ["", f"{CREDIT}."]
    profile_desc = lst.get("profile_description") or "\n".join(
        [f"• {prof.layer_height:g} mm layers, {ps['walls']} walls, {ps['infill']}% "
         f"{ps['pattern']} infill", *[f"• {x}" for x in printing[:1] + printing[2:]]])

    notes = []
    if len(title) > NAME_MAX:
        notes.append(f"The model name is {len(title)} characters; MakerWorld allows {NAME_MAX}.")
    if len(profile_title) > PROFILE_NAME_MAX:
        notes.append(f"The print profile name is {len(profile_title)} characters; MakerWorld "
                     f"allows {PROFILE_NAME_MAX}.")
    if check["ok"] is False:
        notes.append(f"Bambu Studio's slicer (the one MakerWorld runs on uploads) failed on the "
                     f"3MF: {check['error']} MakerWorld will reject it until that's fixed.")
    elif check["ok"] is None:
        notes.append("Couldn't check the 3MF: Bambu Studio isn't installed. Before uploading, "
                     "open it in Bambu Studio and save it (File > Save Project).")
    if len(photos) < 3:
        notes.append(f"MakerWorld requires at least 3 photos of the real print; photos/ has "
                     f"{len(photos)}.")
    if remix:
        notes.append("It's a remix: post it as a remix of the original, credit and link it, and "
                     "check that its license allows remixes.")

    # --- listing.md: the MakerWorld form, in its order -----------------------------------
    raw = ([step.name] if step.exists() else []) + [f"stl/{p.name}" for p in
                                                    sorted((out / "stl").glob("*.stl"))]
    tags = lst.get("tags") or []
    L = [f"# Posting {title} on MakerWorld", ""]
    if notes:
        L += ["**Before you post:**", "", *[f"- {n}" for n in notes], ""]
    L += ["## 1. Upload", "",
          f"- **Bambu Studio File (Print Profile):** `{stem}.3mf`"
          + (" (checked: Bambu Studio's slicer, which MakerWorld uses, sliced every plate)"
             if check["ok"] else ""),
          f"- **Raw Model Files:** {', '.join(f'`{x}`' for x in raw)}. Tick *Open Source* on "
          "the ones people may download.",
          "- **Laser & Cut / CyberBrick:** No.", "",
          "## 2. Model information", "",
          f"**Model Name** ({len(title)}/{NAME_MAX}):", "```text", title, "```", "",
          "**Category:** " + (lst.get("category") or "type a keyword for what it is and pick "
                              "the closest suggestion."), "",
          "**Tags** (press Enter after each): " + (", ".join(f"`{t}`" for t in tags[:TAGS_MAX])
                                                   if tags else "add 5 to 10 words people "
                                                   "would search for."), "",
          "**License:** " + (lst.get("license") or "your choice. CC BY-NC-SA (remixes allowed, "
                             "shared the same way, no selling) is a common default; "
                             "'derivatives on MakerWorld only' keeps remixes there."), "",
          "**Description** (paste as is; make *Printing* and *Parts* headings):", "```text",
          *plain, "```", "",
          "**Bill of Materials:** " + ("add " + "; ".join(inserts) if inserts else
                                       "nothing needed beyond the printed parts (leave it off)."),
          "", "## 3. Pictures", "",
          "- **Web/App cover 4:3:** your best photo of the print (or `cover.png`).",
          "- **App cover 3:4:** a portrait photo (or `cover_3x4.png`).",
          "- **Real life photos (3 or more, required):** "
          + (", ".join(f"`photos/{p}`" for p in photos) if photos else
             "put photos of the printed model in `photos/`: front, side, and in use."),
          "- **Model pictures:** `plate.png` (as it prints)"
          + (", `inside.png` (cut open)" if inside else "") + ".", "",
          "## 4. Print profile", "",
          f"**Print Profile Name** ({len(profile_title)}/{PROFILE_NAME_MAX}):", "```text",
          profile_title, "```", "",
          "**Print Profile Pictures:** at least one photo of the real print.", "",
          "**Print Profile Description:**", "```text", profile_desc, "```", "",
          "**Printer Compatibility:** leave every printer MakerWorld ticks.", "",
          "---", f"{CREDIT}: its credit is in the description and in the 3MF's project "
          "information.", ""]
    (out / "listing.md").write_text("\n".join(L))
    (out / "listing.json").write_text(json.dumps(
        {"title": title, "description": lst.get("description", ""), "tags": tags,
         "category": lst.get("category", ""), "license": lst.get("license", ""),
         "profile_title": lst.get("profile_title", ""),
         "profile_description": lst.get("profile_description", "")}, indent=2))

    files = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())
    head = ("Ready to post" if check["ok"] and len(photos) >= 3 and not remix
            else "Nearly ready to post")
    return {"ok": True, "folder": str(out), "files": files, "bambu_check": check,
            "notes": notes,
            "summary": f"{head}, in {out}:\n" + "\n".join(f"- {f}" for f in files)
            + "\nlisting.md walks through MakerWorld's form field by field, ready to paste."
            + "".join(f"\n- {n}" for n in notes)
            + "\nNothing was uploaded (MakerWorld has no upload API): the user posts it."}
