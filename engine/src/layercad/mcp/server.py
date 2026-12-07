"""MCP server: lets Claude (Claude Code, the Claude app) design printable parts with LayerCAD.

If the LayerCAD app is running, tools go through it, so the app's preview follows along
live. Otherwise the engine runs headless inside this process, on the user's models folder
(~/LayerCAD by default; LAYERCAD_WORKSPACE overrides).

Models are referred to by name ("hook" means hook.py in the models folder).
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import json
import os
import sys
from importlib import resources
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from ..server.app import Hub, read_state

INSTRUCTIONS = """LayerCAD designs 3D-printable parts as Python (build123d) code.
Read the guide first (get_api_docs, or the layercad://guide resource).
Loop: write_model -> render_views (look at it, cut it open) -> fix -> check_print -> export_model.
Before calling it done, prove it: measure_fits (pieces that go together), strength_check (carries
weight), test_parameters (has sliders). write_model says which apply.
Refer to models by name ("hook"). Units are mm, Z is up, the bed is XY.
When the user wants to see or print the result: open_in_app / open_in_slicer.
Never open LayerCAD's http://127.0.0.1 address in a browser: open_in_app shows the user the
app, and app_snapshot shows you what it displays."""


class _Remote:
    """Talks to a running LayerCAD app over its WebSocket API."""

    def __init__(self, state: dict[str, Any], client: str = "mcp"):
        self.state = state
        self.url = f"ws://127.0.0.1:{state['port']}/ws?token={state['token']}&client={client}"
        self.ws = None
        self.ids = itertools.count(1)
        self.lock = asyncio.Lock()

    async def call(self, method: str, params: dict[str, Any]) -> Any:
        import websockets

        async with self.lock:
            if self.ws is None:
                self.ws = await websockets.connect(self.url, max_size=64 * 1024 * 1024)
            mid = next(self.ids)
            await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
            while True:  # skip broadcast events until our reply arrives
                msg = json.loads(await self.ws.recv())
                if msg.get("id") == mid:
                    if "error" in msg:
                        raise RuntimeError(msg["error"]["message"])
                    return msg["result"]


class _Local:
    def __init__(self, workspace: Path):
        self.hub = Hub(workspace, token="local")

    async def call(self, method: str, params: dict[str, Any]) -> Any:
        return await self.hub.handle(method, params, "mcp")


_client: Any = None


async def _engine(fresh: bool = False) -> Any:
    """Prefer the running app (so it follows along); otherwise run headless. Re-checks
    when the app starts or stops between calls."""
    global _client
    state = read_state()
    if isinstance(_client, _Remote) and (not state or state["token"] != _client.state["token"]):
        _client = None
    if (_client is None or isinstance(_client, _Local) or fresh) and state:
        try:
            r = _Remote(state)
            await r.call("info", {})
            _client = r
        except Exception:
            pass
    if _client is None:
        from ..config import workspace

        env = os.environ.get("LAYERCAD_WORKSPACE")
        _client = _Local(Path(env).expanduser() if env else workspace())
    return _client


async def _call(method: str, params: dict[str, Any]) -> Any:
    """Call the engine; turn its errors into messages the AI can read and act on."""
    global _client
    e = await _engine()
    try:
        try:
            return await e.call(method, params)
        except (ConnectionError, OSError) as err:  # the app was closed mid-session
            if isinstance(err, FileNotFoundError):
                raise
            _client = None
            return await (await _engine()).call(method, params)
    except Exception as err:
        msg = str(err)
        # the AI needs the message, not the engine's own traceback
        msg = msg.split("\nTraceback (most recent call last):")[0].rstrip()
        for prefix in ("FileNotFoundError: ", "ValueError: ", "PermissionError: "):
            msg = msg.removeprefix(prefix)
        raise ToolError(msg) from None


def _model(name: str, params: dict | None, printer: str | None, material: str | None,
           support_free: bool | None = None) -> dict:
    m: dict[str, Any] = {"path": name, "params": params or {}}
    if support_free is not None:
        m["support_free"] = support_free
    if printer:
        m["printer"] = printer
    if material:
        m["material"] = material
    return {"model": m}


mcp = MCPServer("layercad", instructions=INSTRUCTIONS)


def _guide() -> str:
    return (resources.files("layercad") / "docs" / "llms.txt").read_text()


@mcp.resource("layercad://guide", name="LayerCAD modeling guide", mime_type="text/plain",
              description="How to write LayerCAD models: API, selectors, hardware, threads, "
                          "joints, colours and printability rules.")
def guide_resource() -> str:
    return _guide()


DESIGN_BRIEF = """You're designing a 3D-printable part with LayerCAD. The request:

{request}

Before modeling, make sure you know (ask the user only for what's missing and matters):
1. What it does and what it touches: what it attaches to, holds or fits around, and the
   real measurements of those things (ask them to measure with calipers if it must fit).
2. Key sizes and limits: overall size, wall/plate thickness, screw sizes, clearances.
3. Forces: what loads it, from which direction (so layers aren't pulled apart).
4. Printer and material (default: their profile; list_printers_and_materials), and
   colours if it's multi-colour.
5. What they'll want to tweak later: make those Params.

Then: get_api_docs once; write_model; render_views and actually look, inside too (section:x);
check_print; if supports are needed run make_support_free; fix every error and warning you can.
Prove it: measure_fits if pieces go together, strength_check if it carries weight (declare the load
they told you), test_parameters for the sliders. Then show it (open_in_app) and offer open_in_slicer. Finish with the part's size, what it
fits, the parameters they can change, and anything that needs their judgement."""


@mcp.prompt(name="design_part", title="Design a printable part",
            description="Turns a plain-language request into a printable LayerCAD model, "
                        "asking for missing requirements first.")
def design_part(request: str) -> str:
    return DESIGN_BRIEF.format(request=request)


@mcp.tool()
def get_api_docs() -> str:
    """The LayerCAD modeling guide: API, selectors, hardware holes, fits, threads, joints,
    multi-colour, printability rules. Read this before writing a model."""
    return _guide()


@mcp.tool()
async def list_models() -> str:
    """List the user's models (in their LayerCAD models folder) and their default printer."""
    info = await _call("info", {})
    models = await _call("list_models", {})
    return (f"Models folder: {info['workspace']}\n"
            f"Default printer: {info['printer']}, material: {info['material']}\n"
            + ("\n".join(models) or "(no models yet)"))


@mcp.tool()
async def list_printers_and_materials() -> str:
    """Printers and materials LayerCAD knows (ids to pass as printer= / material=)."""
    p = await _call("profiles", {})
    printers = "\n".join(f"  {k}: {v['name']} ({' x '.join(str(int(x)) for x in v['build_volume'])} mm)"
                         for k, v in p["printers"].items())
    mats = "\n".join(f"  {k}: {v['name']}" for k, v in p["materials"].items())
    return f"Printers:\n{printers}\nMaterials:\n{mats}"


@mcp.tool()
async def read_model(name: str) -> str:
    """Read a model's code, e.g. read_model("hook")."""
    return (await _call("read_model", {"path": name}))["code"]


@mcp.tool()
async def write_model(name: str, code: str, params: dict | None = None) -> str:
    """Create or replace a model ("hook" -> hook.py in the models folder), build it and run
    print checks. Returns build errors with line numbers, part sizes and check findings."""
    w = await _call("write_model", {"path": name, "code": code})
    r = await _call("build", _model(w["path"], params, None, None))
    return f"Saved {w['path']}.\n" + r["summary"] + _next_steps(r, code)


CARRIES = ("hook", "bracket", "shelf", "mount", "hang", "holder", "clamp", "handle", "stand")


def _next_steps(r: dict, code: str) -> str:
    """Which tools would prove this particular model right."""
    if not r["ok"]:
        return ""
    steps = ['render_views (try views=["iso", "front", "section:x", "section:y"])']
    if len({b["group"] for b in r["bodies"]}) > 1:
        steps.append("measure_fits: its pieces have to go together")
    if r.get("has_loads"):
        steps.append("strength_check: it declares a load")
    elif any(w in code.lower() for w in CARRIES):
        steps.append("if it carries weight, declare fixed= and loads=[Load(...)] on its Body and run "
                     "strength_check")
    if r["params"]:
        steps.append("test_parameters, when the shape is right")
    return "\nNext: " + "; ".join(steps) + "."


@mcp.tool()
async def build_model(name: str, params: dict | None = None, printer: str | None = None,
                      material: str | None = None) -> str:
    """Build a model (optionally with parameter overrides, e.g. {"width": 60}) and report
    sizes, parameters, warnings and print checks."""
    r = await _call("build", _model(name, params, printer, material))
    if not r["ok"]:
        return r["summary"]
    ps = ", ".join(f"{p['name']}={r['values'][p['name']]}" for p in r["params"]) or "none"
    return r["summary"] + f"\nParameters: {ps}"


@mcp.tool()
async def render_views(name: str, params: dict | None = None,
                       views: list[str] | None = None, layout: str = "designed") -> list:
    """Render the model from several angles (default iso, front, right, top) so you can see
    it. Faces with print problems are orange; flat-on views show overall sizes and hole
    diameters. Other views: back, left, bottom, iso_back.
    Cuts show the inside (wall thickness, pockets, clearances between parts):
    "section:x" (through the middle), "section:y=12.5", "section:z=4".
    layout "designed" (default) shows the model as built, assemblies assembled;
    "printed" shows the pieces as they will lie on the bed."""
    m = _model(name, params, None, None)
    b = await _call("build", {**m, "checks": False})
    if not b["ok"]:
        return [b["summary"]]
    r = await _call("render", {**m, "views": views, "layout": layout})
    return [Image(data=base64.b64decode(r["png_base64"]), format="png"), b["summary"]]


@mcp.tool()
async def app_snapshot(view: str | None = None) -> list:
    """What the LayerCAD app shows right now: a picture of its 3D view and its state (model,
    parameters, printer, view mode, build result and print checks, any message on screen).
    Use it to check the app itself, e.g. after open_in_app, without needing screen control.
    view="assembled" or "plate" switches the app's view first (plate = exactly what the
    3MF export holds, one bed per plate). For pictures of a model use render_views."""
    r = await _call("app_snapshot", {"view": view} if view else {})
    out: list = []
    if r.get("png_base64"):
        out.append(Image(data=base64.b64decode(r["png_base64"]), format="png"))
    out.append("App state:\n" + json.dumps(r.get("state", {}), indent=1))
    return out


@mcp.tool()
async def list_faces(name: str, body: str | None = None, params: dict | None = None) -> str:
    """A body's faces with type, area, centre, normal and a ready-to-use selector
    (assumes the shape variable is named `part`)."""
    r = await _call("topology", {**_model(name, params, None, None), "body": body,
                                 "kind": "faces"})
    if "error" in r:
        return r["error"]
    return f"Faces of '{r['body']}':\n" + "\n".join(
        f"[{f['index']}] {f['type']} area={f['area']} center={f['center']}"
        + (f" normal={f['normal']}" if "normal" in f else "") + f"  ->  {f['selector']}"
        for f in r["faces"])


@mcp.tool()
async def list_edges(name: str, body: str | None = None, params: dict | None = None) -> str:
    """A body's edges with type, length, centre and a selector, for fillet() / chamfer()."""
    r = await _call("topology", {**_model(name, params, None, None), "body": body,
                                 "kind": "edges"})
    if "error" in r:
        return r["error"]
    return f"Edges of '{r['body']}':\n" + "\n".join(
        f"[{x['index']}] {x['type']} length={x['length']} center={x['center']}  ->  "
        f"{x['selector']}" for x in r["edges"])


@mcp.tool()
async def check_print(name: str, params: dict | None = None, printer: str | None = None,
                      material: str | None = None, support_free: bool | None = None) -> str:
    """Run print checks (overhangs, wall thickness, cavities, bed contact, build volume,
    overlapping colours, print-in-place gaps) for a printer and material. Says whether
    supports are needed. support_free=true makes any overhang needing support an error."""
    return (await _call("check", _model(name, params, printer, material,
                                        support_free)))["summary"]


@mcp.tool()
async def make_support_free(name: str, apply: bool = True, params: dict | None = None,
                            printer: str | None = None, material: str | None = None) -> str:
    """Make a model print without supports: finds the best way to lay it on the bed
    (sets print_orientation, design unchanged), then adds teardrops to sideways holes and
    45 deg gussets under ledges, and verifies the result. apply=true saves the changes to
    the model file; apply=false only reports the plan. Some overhangs can't be fixed
    automatically; they're listed with advice."""
    r = await _call("support_free", {**_model(name, params, printer, material),
                                     "apply": apply})
    head = "Applied and saved." if r.get("applied") else (
        "Plan only (not saved)." if r.get("code") else "")
    return (head + "\n" + r["summary"]).strip()


@mcp.tool()
async def export_model(name: str, format: str = "3mf", out: str | None = None,
                       params: dict | None = None, printer: str | None = None,
                       material: str | None = None, force: bool = False,
                       slice: bool = True) -> str:
    """Export to 3mf (opens in Bambu Studio / OrcaSlicer as a project with colours on their
    filament slots, spread over as many plates as needed), stl or step. Saved in the models
    folder's exports/ unless `out` is given. Print checks run first; errors block the
    export unless force=true. With a slicer installed it also reports real print time,
    filament and support material (slice=false skips that)."""
    r = await _call("export", {**_model(name, params, printer, material), "format": format,
                               "out": out, "force": force, "slice": slice})
    return r["summary"]


@mcp.tool()
async def trace_photo(file_path: str, paper: str = "letter", height: float = 20.0,
                      name: str | None = None) -> list:
    """Make a Gridfinity bin with pockets shaped to real objects, from a photo of them lying
    on a sheet of paper (taken from above; the paper's known size gives the scale and
    undoes the camera angle). paper: letter, a4, legal, a5, a3, tabloid. height: how tall
    the objects are, mm (a photo can't show it; per-object heights can be set in the model
    afterwards). Returns the check image with each traced outline and its size: LOOK at it
    and confirm every object traced cleanly before building or exporting."""
    p = Path(file_path).expanduser()
    if not p.is_file():
        raise ToolError(f"no file at {p}")
    r = await _call("import_file", {"filename": p.name, "name": name, "paper": paper,
                                    "height": height,
                                    "data_base64": base64.b64encode(p.read_bytes()).decode()})
    out: list = []
    st = read_state()
    ws = Path(st["workspace"]) if st else None
    img = (ws / r["trace_image"]) if ws else None
    if img is None or not img.exists():
        from ..config import workspace

        img = workspace() / r["trace_image"]
    if img.exists():
        out.append(Image(data=img.read_bytes(), format="png"))
    b = await _call("build", _model(r["model"], None, None, None))
    out.append(f"{r['summary']}\nModel: {r['model']} (set heights there)\n{b['summary']}")
    return out


@mcp.tool()
async def scan_photos(file_paths: list[str], name: str | None = None,
                      height: float | None = None) -> list:
    """Make a Gridfinity bin with pockets shaped to a real object, from 2-3 photos taken
    in the LayerCAD scan rig (the printed stage with markers and phone docks: the
    scan_rig model, docs/scan-rig.md): from above, from the front and from the side.
    Measures each object's true outline AND height; nothing to measure by hand. One photo
    from above also works, with `height` given. Returns the check image (the outline and
    height on each photo): LOOK at it and confirm before building or exporting."""
    paths = [Path(f).expanduser() for f in file_paths]
    for p in paths:
        if not p.is_file():
            raise ToolError(f"no file at {p}")
    if not paths:
        raise ToolError("give the rig photos: top, front and side")
    enc = [{"filename": p.name, "data_base64": base64.b64encode(p.read_bytes()).decode()}
           for p in paths]
    r = await _call("import_file", {**enc[0], "name": name, "height": height,
                                    "more": enc[1:]})
    if not r.get("scan"):
        raise ToolError("that photo doesn't show the scan rig's markers; for objects on paper "
                        "use trace_photo")
    out: list = []
    st = read_state()
    ws = Path(st["workspace"]) if st else None
    img = (ws / r["trace_image"]) if ws else None
    if img is None or not img.exists():
        from ..config import workspace

        img = workspace() / r["trace_image"]
    if img.exists():
        out.append(Image(data=img.read_bytes(), format="png"))
    b = await _call("build", _model(r["model"], None, None, None))
    out.append(f"{r['summary']}\nModel: {r['model']}\n{b['summary']}")
    return out


@mcp.tool()
async def calibrate_fits(press: float | None = None, sliding: float | None = None,
                         loose: float | None = None, printer: str | None = None,
                         material: str | None = None) -> str:
    """The user's printer's real fits. With no readings: shows the current fits (measured
    or default) and how to measure them with the fit gauge model. With the three gauge
    readings (the numbers printed by the holes, hundredths of a mm): press = first hole the
    peg goes into at all, sliding = first it slides into smoothly by hand, loose = first
    where it wobbles. Saved per printer + material + nozzle; every model then uses them.
    Suggest this when fits matter (lids, pegs, print-in-place) and fits aren't measured."""
    p = {"printer": printer, "material": material}
    if any(v is not None for v in (press, sliding, loose)):
        if any(v is None for v in (press, sliding, loose)):
            raise ToolError("give all three readings: press, sliding and loose")
        r = await _call("calibrate", {**p, "press": press, "sliding": sliding, "loose": loose})
        head = f"Saved measured fits for {r['printer']}, {r['material']}, {r['nozzle']:g} mm:"
    else:
        r = await _call("calibration", p)
        head = (f"Fits for {r['printer']}, {r['material']}, {r['nozzle']:g} mm: "
                + (f"measured {r['measured']}." if r["measured"] else "defaults, not measured."))
    lines = [head] + [f"  {k}: {v:.2f} mm gap per side" for k, v in r["fits"].items()]
    if not r["measured"]:
        lines.append(f"To measure: print the '{r['gauge_model']}' model (open_in_app / "
                     "export_model), try the peg in each hole, then call calibrate_fits with "
                     "the three hole numbers.")
    return "\n".join(lines)


@mcp.tool()
async def slice_check(name: str, params: dict | None = None, printer: str | None = None,
                      material: str | None = None) -> str:
    """Slice the model with a real slicer (OrcaSlicer) and report print time, filament
    weight and cost, and support material per piece. The final quality gate: run it
    before telling the user a design is ready to print."""
    r = await _call("slice", _model(name, params, printer, material))
    return r["summary"]


@mcp.tool()
async def import_model(file_path: str, name: str | None = None) -> str:
    """Import an STL, 3MF, OBJ or STEP file to remix: copies it into the models folder and
    creates a model that loads it with remix(). STEP gives an editable solid (fillets,
    selectors); meshes can be cut, added to, scaled and placed with part.at(side). The user
    downloads files from MakerWorld/Printables themselves and gives you the path."""
    p = Path(file_path).expanduser()
    if not p.is_file():
        raise ToolError(f"no file at {p}")
    r = await _call("import_file", {"filename": p.name, "name": name,
                                    "data_base64": base64.b64encode(p.read_bytes()).decode()})
    b = await _call("build", _model(r["model"], None, None, None))
    return (f"Imported {p.name} as model '{Path(r['model']).stem}' ({r['model']}).\n"
            + b["summary"] + "\nEdit it with read_model / write_model.")


@mcp.tool()
async def strength_check(name: str, params: dict | None = None) -> list:
    """Will it hold? Simulates the part as printed (walls, infill, weaker layer bonds) under the
    loads the model declares, and returns roughly how many kg break it, where, whether the
    layers would pull apart, and a stress picture. The model says what holds it and what pulls:
    Body(hook, name="hook", fixed=[faces around the screw holes], loads=[Load(face(hook, "+Z",
    "smallest"), kg=5)]). Use it for hooks, brackets, shelves, clamps: anything that carries
    weight. Ask the user how much it has to hold. It's an estimate: aim for 3x or more."""
    r = await _call("strength", {**_model(name, params, None, None), "picture": True})
    return [Image(data=base64.b64decode(b["png_base64"]), format="png") for b in r["bodies"]] + \
        [r["summary"]]


@mcp.tool()
async def publish_package(name: str, params: dict | None = None, title: str | None = None,
                          description: str | None = None, tags: list[str] | None = None,
                          category: str | None = None, license: str | None = None,
                          profile_title: str | None = None,
                          profile_description: str | None = None) -> str:
    """Make a folder with everything needed to post a model on MakerWorld (or Printables), and
    listing.md: MakerWorld's form field by field, ready to paste. Inside: the 3MF (complete
    Bambu Studio settings, checked with Bambu Studio's own slicer, which MakerWorld runs on
    every upload), STEP and STLs, 4:3 and 3:4 covers, plate and cutaway pictures, and a
    photos/ folder for the user's photos of the real print (MakerWorld requires 3 or more).
    Write the listing yourself: title (50 characters at most; for a part that fits a product,
    say "for <product>", never as if it were official), description (what it is, why it's
    good, how it goes together; plain sentences), 5 to 10 search tags, a category keyword,
    profile_title (60 at most: what's special about these print settings). Leave license to
    the user unless they chose one. Anything left out is kept from the last run or taken from
    the model. LayerCAD is credited automatically. Nothing is uploaded: MakerWorld has no
    upload API; the user posts it."""
    listing = {"title": title, "description": description, "tags": tags, "category": category,
               "license": license, "profile_title": profile_title,
               "profile_description": profile_description}
    return (await _call("publish", {**_model(name, params, None, None),
                                    "listing": {k: v for k, v in listing.items() if v}}))["summary"]


@mcp.tool()
async def measure_fits(name: str, params: dict | None = None) -> str:
    """The smallest gap between every two pieces where the model puts them, and what fit that is
    (press, snug, sliding, loose). Use it on anything with a lid, pegs, or parts that go together:
    it measures the real geometry instead of trusting the code. Pieces must be modelled in their
    assembled positions. To see where, look at a cut: render_views(views=["section:x"])."""
    return (await _call("fits", _model(name, params, None, None)))["summary"]


@mcp.tool()
async def test_parameters(name: str) -> str:
    """Try every parameter at its minimum, maximum and each option, and report the settings
    where the model stops building or printing. Run it before finishing any model with
    params: the user will move those sliders."""
    return (await _call("sweep", _model(name, None, None, None)))["summary"]


@mcp.tool()
def lookup_size(query: str) -> str:
    """Real-world sizes to design around: batteries, USB plugs, cards, bearings, boards
    (Raspberry Pi, Arduino, NEMA17), IKEA (KALLAX, SKADIS), Gridfinity, LEGO, balls...
    e.g. lookup_size("battery"). In a model: size("aa_battery").d. Says how sure each
    number is; for tight fits ask the user to measure."""
    from ..reference import find

    hits = find(query)
    if not hits:
        return (f"No built-in size matches '{query}'. Ask the user to measure it "
                "(calipers), and offer to save it to ~/.layercad/sizes.toml.")
    lines = []
    for h in hits[:15]:
        vals = ", ".join(f"{k}={v}" for k, v in h.items()
                         if k not in ("key", "name", "note", "confidence"))
        lines.append(f"{h['key']}: {h['name']} - {vals} [{h['confidence']}]"
                     + (f"\n    {h['note']}" if h.get("note") else ""))
    return "\n".join(lines)


@mcp.tool()
async def list_history(name: str) -> str:
    """Earlier versions of a model, newest first (each saved just before a change by the
    user, Claude, or Make support-free). Use with restore_version to undo."""
    r = await _call("history", {"path": name})
    if not r["versions"]:
        return f"No earlier versions of {name} yet."
    return f"Earlier versions of {name} (newest first):\n" + "\n".join(
        f"  {v['id']}  {v['time']}  before a change by {v['by']}"
        + (f" ({v['note']})" if v.get("note") else "") for v in r["versions"][:30])


@mcp.tool()
async def restore_version(name: str, version: str | None = None) -> str:
    """Undo: put back an earlier version of a model (default: the most recent one, i.e.
    undo the last change). The current version is saved first, so this can be undone too."""
    if version is None:
        h = await _call("history", {"path": name})
        if not h["versions"]:
            return f"Nothing to undo for {name}."
        version = h["versions"][0]["id"]
    r = await _call("restore", {"path": name, "version": version})
    b = await _call("build", _model(name, None, None, None))
    return f"Restored {name} to {r['restored']}.\n" + b["summary"]


@mcp.tool()
async def open_in_app(name: str) -> str:
    """Show a model in the LayerCAD app (starts it if it isn't running). Use when the user wants to see, tweak or click around a model."""
    from ..cli import app_url, launch, running_server, show

    st = running_server()
    if st:
        await _engine(fresh=True)
        await _call("focus", _model(name, None, None, None))
        await asyncio.to_thread(show, st, None)
        return f"Opened {name} in LayerCAD."
    st = await asyncio.to_thread(launch, name)
    if st:
        await _engine(fresh=True)
        await _call("focus", _model(name, None, None, None))
        return f"Started LayerCAD and opened {name}."
    return "Started LayerCAD; it's taking a while to come up. It will open on its own."


@mcp.tool()
async def open_in_slicer(name: str, slicer: str | None = None, params: dict | None = None,
                         force: bool = False) -> str:
    """Export a 3MF (print checks first) and open it in the slicer: "bambu" (Bambu Studio),
    "orca" (OrcaSlicer), "prusa" (PrusaSlicer); by default the printer's own slicer."""
    r = await _call("open_in_slicer", {**_model(name, params, None, None), "slicer": slicer,
                                       "force": force})
    if not r["ok"]:
        return r["summary"]
    return f"Opened {r['exported']} in {r['opened_in']}.\n{r['summary']}"


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
