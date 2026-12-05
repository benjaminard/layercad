"""3MF export that opens in Bambu Studio and OrcaSlicer as a project.

Layout matches what Bambu Studio 2.x writes itself:
  3D/3dmodel.model              build items -> one wrapper object per slicer object,
                                whose <components> point at the part meshes
  3D/Objects/object_1.model     the part meshes
  Metadata/model_settings.config  object/part names, filament slot per part, part type,
                                the plate
  Metadata/plate_1.png          thumbnail (from our renderer)

A small Metadata/project_settings.config names the printer, process and one filament per
slot with the model's colours. Without it Bambu Studio loads "geometry only"; with only
preset *names* (no copied values) it fills everything else from its own system presets.
Other slicers read the standard 3MF parts: geometry, names and colours (materials ext.).
"""

from __future__ import annotations

import json
import math
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
import trimesh

from ..api import Body, Scene
from ..profiles import Profile
from ..scene import print_mesh

APP = {"bambu": "BambuStudio-02.09.01.70", "orca": "OrcaSlicer-2.3.0", "core": "LayerCAD"}
NS_3MF = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
NS_PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
NS_MAT = "http://schemas.microsoft.com/3dmanufacturing/material/2015/02"
NS_BBS = "http://schemas.bambulab.com/package/2021"
REL_3D = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
REL_THUMB = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"
ROLE_SUBTYPE = {
    "part": "normal_part", "modifier": "modifier_part",
    "support_blocker": "support_blocker", "support_enforcer": "support_enforcer",
}

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="png" ContentType="image/png"/>
 <Default Extension="gcode" ContentType="text/x.gcode"/>
 <Default Extension="config" ContentType="text/xml"/>
</Types>
"""


@dataclass
class _Part:
    body: Body
    mesh: trimesh.Trimesh  # already in object-local coordinates
    part_id: int


@dataclass
class _Object:
    name: str
    parts: list[_Part]
    wrapper_id: int
    offset: np.ndarray  # where the object sits (in Bambu's all-plates coordinates)
    plate: int = 1      # which plate it's on (1-based)
    origin: np.ndarray = field(default_factory=lambda: np.zeros(3))  # its point in the scene
    plate_origin: tuple[float, float] = (0.0, 0.0)  # lower-left corner of its plate
    turned: bool = False  # a quarter turn (counter-clockwise) to pack the plate tighter

    def place(self, pts: np.ndarray) -> np.ndarray:
        """Scene coordinates -> where this object puts them on the plates."""
        q = np.asarray(pts, float) - self.origin
        if self.turned:
            q = np.stack([-q[:, 1], q[:, 0], q[:, 2]], axis=1)
        return q + self.offset


def _uuid() -> str:
    return str(uuid.uuid4())


def _mesh_xml(tm: trimesh.Trimesh) -> str:
    v = np.asarray(tm.vertices, dtype=np.float64)
    f = np.asarray(tm.faces, dtype=np.int64)
    verts = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in v)
    tris = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in f)
    return f"<mesh><vertices>{verts}</vertices><triangles>{tris}</triangles></mesh>"


def _pack(sizes: list[tuple[float, float]], profile: Profile) -> list[dict]:
    """Shelf packing over as many plates as needed, in bed coordinates (origin front-left):
    deepest pieces first, rows from the back of the bed forward, a new plate when one is full.
    Pieces keep clear of the bed edges and of the printer's exclusion zones (the P1S/X1C purge
    corner). A piece that would start a new plate first tries the gaps left on earlier plates
    (under short pieces in a deep row, at the end of the last row). Something bigger than the
    bed gets a plate of its own (the build_volume check reports it).
    Returns [{"items": {index: centre}, ...}]."""
    bed_x, bed_y = profile.printer.build_volume[:2]
    margin, gap, clear = 5.0, 10.0, 6.0
    excl = [(x0 - clear, y0 - clear, x1 + clear, y1 + clear)
            for x0, y0, x1, y1 in profile.printer.bed_exclude]

    def free_x(x: float, y0: float, y1: float, w: float) -> float:
        for ex0, ey0, ex1, ey1 in excl:
            if y0 < ey1 and y1 > ey0 and x < ex1 and x + w > ex0:
                x = ex1
        return x

    def clear(pl: dict, x: float, y: float, w: float, d: float) -> bool:
        """Whether a w x d piece with its front-left corner at (x, y) is free on the plate."""
        if x < margin or y < margin or x + w > bed_x - margin or y + d > bed_y - margin:
            return False
        for ex0, ey0, ex1, ey1 in excl:
            if x < ex1 and x + w > ex0 and y < ey1 and y + d > ey0:
                return False
        return all(x >= r[2] + gap or x + w + gap <= r[0] or y >= r[3] + gap or y + d + gap <= r[1]
                   for r in pl["rects"])

    def gap_fill(pl: dict, w: float, d: float):
        """The back-most, then left-most free spot, tried at the corners of what's there."""
        xs = [margin] + [r[2] + gap for r in pl["rects"]] + [ex[2] for ex in excl]
        ys = [bed_y - margin - d] + [r[1] - gap - d for r in pl["rects"]] + [ex[1] - d for ex in excl]
        for y in sorted(set(ys), reverse=True):
            for x in sorted(set(xs)):
                if clear(pl, x, y, w, d):
                    return x, y
        return None

    order = sorted(range(len(sizes)), key=lambda i: (-sizes[i][1], -sizes[i][0]))
    plates: list[dict] = []    # {"x", "top", "row_h", "items": {i: (cx, cy)}, "rects": [...]}
    for i in order:
        w, d = sizes[i]
        for pl in plates:
            x = free_x(pl["x"], pl["top"] - d, pl["top"], w)
            if x + w <= bed_x - margin and pl["top"] - d >= margin:
                top = pl["top"]                                   # same row
            else:
                top = pl["top"] - pl["row_h"] - gap               # next row
                if top - d < margin:
                    continue
                x = free_x(margin, top - d, top, w)
                if x + w > bed_x - margin:
                    continue
                if not clear(pl, x, top - d, w, d):
                    continue
                pl["top"], pl["row_h"] = top, 0.0
            if not clear(pl, x, top - d, w, d):
                continue
            pl["items"][i] = (x + w / 2, top - d / 2)
            pl["rects"].append((x, top - d, x + w, top))
            pl["x"] = x + w + gap
            pl["row_h"] = max(pl["row_h"], d)
            break
        else:
            for pl in plates:
                if (spot := gap_fill(pl, w, d)) is not None:
                    x, y = spot
                    pl["items"][i] = (x + w / 2, y + d / 2)
                    pl["rects"].append((x, y, x + w, y + d))
                    break
            else:
                top = bed_y - margin
                x = free_x(margin, top - d, top, w)
                plates.append({"x": x + w + gap, "top": top, "row_h": d,
                               "items": {i: (x + w / 2, top - d / 2)},
                               "rects": [(x, top - d, x + w, top)]})
    return plates


def _best_packing(sizes: list[tuple[float, float]], profile: Profile) -> tuple[list[dict], set[int]]:
    """(plates, pieces given a quarter turn). Pieces stay as modelled unless turning some of
    them saves a whole plate, or is the only way a long one fits the bed."""
    bed_x, bed_y = profile.printer.build_volume[:2]

    def fits(w: float, d: float) -> bool:
        return w <= bed_x - 10 and d <= bed_y - 10

    must = {i for i, (w, d) in enumerate(sizes) if not fits(w, d) and fits(d, w)}
    tries = [must]
    if len(sizes) > 1:
        tries += [{i for i, (w, d) in enumerate(sizes) if i in must or (w > d + 1 and fits(d, w))},
                  {i for i, (w, d) in enumerate(sizes) if i in must or (d > w + 1 and fits(d, w))}]
        tries += [must ^ {i} for i in range(len(sizes)) if i not in must and len(sizes) <= 24
                  and fits(sizes[i][1], sizes[i][0])]
    best = None
    for t in tries:
        plates = _pack([(d, w) if i in t else (w, d) for i, (w, d) in enumerate(sizes)], profile)
        if best is None or len(plates) < len(best[0]):
            best = (plates, t)
    return best


def _layout(scene: Scene, profile: Profile, quality: str) -> list[_Object]:
    """Group bodies into slicer objects, put each object's origin at its footprint
    centre and bottom, and lay objects out in a row on the plate."""
    groups: dict[str, list[Body]] = {}
    for b in scene.bodies:
        groups.setdefault(b.object_name, []).append(b)
    meshes = {b.name: print_mesh(b, quality) for b in scene.bodies}
    bed_x, bed_y = profile.printer.build_volume[:2]
    objects: list[_Object] = []
    next_id = 1
    placed = []
    origins: dict[str, np.ndarray] = {}
    for name, bodies in groups.items():
        lo = np.min([meshes[b.name].bounds[0] for b in bodies], axis=0)
        hi = np.max([meshes[b.name].bounds[1] for b in bodies], axis=0)
        origin = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
        parts = []
        for b in bodies:
            tm = meshes[b.name].copy()
            tm.apply_translation(-origin)
            parts.append(_Part(body=b, mesh=tm, part_id=next_id))
            next_id += 1
        size = hi - lo
        placed.append((name, parts, size))
        origins[name] = origin
    # Wrapper ids come after all part ids, as Bambu Studio numbers them.
    sizes = [(p[2][0], p[2][1]) for p in placed]
    if getattr(scene, "one_color_per_plate", False):
        # each filament's objects packed on plates of their own, one colour after another
        by_fil: dict[int, list[int]] = {}
        for i, (_, parts, _) in enumerate(placed):
            by_fil.setdefault(min(pt.body.filament for pt in parts), []).append(i)
        plates, turned = [], set()
        for fil in sorted(by_fil):
            idx = by_fil[fil]
            sub, sub_turned = _best_packing([sizes[i] for i in idx], profile)
            plates += [{**pl, "items": {idx[i]: c for i, c in pl["items"].items()}} for pl in sub]
            turned |= {idx[i] for i in sub_turned}
    else:
        plates, turned = _best_packing(sizes, profile)
    for i in turned:
        for part in placed[i][1]:
            part.mesh.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, (0, 0, 1)))

    # Bambu Studio puts plate k (0-based) in a grid: cols = ceil-ish sqrt(n), and each
    # plate 1.2 bed-widths from the last (PartPlate.cpp, LOGICAL_PART_PLATE_GAP = 1/5).
    n = len(plates)
    root = math.sqrt(n)
    cols = int(round(root)) + (1 if root > round(root) else 0)
    for k, pl in enumerate(plates):
        px, py = (k % cols) * bed_x * 1.2, -(k // cols) * bed_y * 1.2
        for i, (cx, cy) in pl["items"].items():
            name, parts, size = placed[i]
            objects.append(_Object(name=name, parts=parts, wrapper_id=0,
                                   offset=np.array([px + cx, py + cy, 0.0]),
                                   plate=k + 1, origin=origins[name], plate_origin=(px, py),
                                   turned=i in turned))
    # keep the model's own order, then number the wrappers
    rank = {name: j for j, (name, _, _) in enumerate(placed)}
    objects.sort(key=lambda o: rank[o.name])
    for o in objects:
        o.wrapper_id = next_id
        next_id += 1
    return objects


def export_3mf(scene: Scene, path: str | Path, profile: Profile, *,
               dialect: str = "bambu", quality: str = "export",
               thumbnail: bytes | None = None, title: str = "",
               pauses: list[float | tuple[str, float]] | None = None,
               settings: dict | None = None,
               supports: set[str] | None = None) -> Path:
    if dialect not in APP:
        raise ValueError(f"dialect must be one of {list(APP)}")
    path = Path(path)
    objects = _layout(scene, profile, quality)
    slicer = dialect in ("bambu", "orca")

    # --- the part meshes, in a separate model file (production extension) ------------
    color_ids: dict[str, int] = {}
    res_parts = []
    cg_id = max(o.wrapper_id for o in objects) + 1
    colors = []
    for o in objects:
        for p in o.parts:
            if p.body.color not in color_ids:
                color_ids[p.body.color] = len(colors)
                colors.append(p.body.color)
    colorgroup = (f'<m:colorgroup id="{cg_id}">'
                  + "".join(f'<m:color color="{c}FF"/>' for c in colors) + "</m:colorgroup>")
    for o in objects:
        for p in o.parts:
            res_parts.append(
                f'<object id="{p.part_id}" p:UUID="{_uuid()}" type="model" '
                f'name={quoteattr(p.body.name)} pid="{cg_id}" '
                f'pindex="{color_ids[p.body.color]}">{_mesh_xml(p.mesh)}</object>')
    objects_model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<model unit="millimeter" xml:lang="en-US" xmlns="{NS_3MF}" xmlns:p="{NS_PROD}" '
        f'xmlns:m="{NS_MAT}" xmlns:BambuStudio="{NS_BBS}" requiredextensions="p">\n'
        ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
        f' <resources>{colorgroup}{"".join(res_parts)}</resources>\n <build/>\n</model>\n')

    # --- the root model: wrapper objects + build items --------------------------------
    wrappers, items = [], []
    for o in objects:
        comps = "".join(
            f'<component p:path="/3D/Objects/object_1.model" objectid="{p.part_id}" '
            f'p:UUID="{_uuid()}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>' for p in o.parts)
        wrappers.append(f'<object id="{o.wrapper_id}" p:UUID="{_uuid()}" type="model" '
                        f'name={quoteattr(o.name)}><components>{comps}</components></object>')
        x, y, z = o.offset
        items.append(f'<item objectid="{o.wrapper_id}" p:UUID="{_uuid()}" '
                     f'transform="1 0 0 0 1 0 0 0 1 {x:.4f} {y:.4f} {z:.4f}" printable="1"/>')
    today = date.today().isoformat()
    meta = [("Application", APP[dialect]), ("BambuStudio:3mfVersion", "1"),
            ("CreationDate", today), ("ModificationDate", today), ("Title", title),
            ("Designer", ""), ("Description", "Made with LayerCAD")]
    meta_xml = "".join(f' <metadata name="{k}">{_esc(v)}</metadata>\n' for k, v in meta
                       if slicer or not k.startswith("BambuStudio"))
    root_model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<model unit="millimeter" xml:lang="en-US" xmlns="{NS_3MF}" xmlns:p="{NS_PROD}" '
        f'xmlns:BambuStudio="{NS_BBS}" requiredextensions="p">\n{meta_xml}'
        f' <resources>{"".join(wrappers)}</resources>\n'
        f' <build p:UUID="{_uuid()}">{"".join(items)}</build>\n</model>\n')

    files: dict[str, str | bytes] = {
        "[Content_Types].xml": CONTENT_TYPES,
        "3D/3dmodel.model": root_model,
        "3D/Objects/object_1.model": objects_model,
        "3D/_rels/3dmodel.model.rels": _rels([("/3D/Objects/object_1.model", REL_3D)]),
    }
    top_rels = [("/3D/3dmodel.model", REL_3D)]
    if thumbnail:
        files["Metadata/plate_1.png"] = thumbnail
        top_rels.append(("/Metadata/plate_1.png", REL_THUMB))
    files["_rels/.rels"] = _rels(top_rels)
    if slicer:
        files["Metadata/project_settings.config"] = _project_settings(scene, profile, APP[dialect],
                                                                      settings)
        files["Metadata/model_settings.config"] = _model_settings(objects, bool(thumbnail), supports or set())
        if pauses:
            # a pause belongs to the plate its piece is on (plain heights: plate 1)
            plate_of = {o.name: o.plate for o in objects}
            by_plate: dict[int, set[float]] = {}
            for p in pauses:
                piece, z = p if isinstance(p, tuple) else (None, p)
                by_plate.setdefault(plate_of.get(piece, 1), set()).add(z)
            files["Metadata/custom_gcode_per_layer.xml"] = _pauses_xml(
                {k: sorted(v) for k, v in by_plate.items()}, multi=len(scene.filaments) > 1)
        version = APP[dialect].split("-", 1)[1]
        files["Metadata/slice_info.config"] = (
            '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n  <header>\n'
            '    <header_item key="X-BBL-Client-Type" value="slicer"/>\n'
            f'    <header_item key="X-BBL-Client-Version" value="{version}"/>\n'
            '  </header>\n</config>\n')

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


def _project_settings(scene: Scene, profile: Profile, app: str,
                      settings: dict | None = None) -> str:
    """Preset names only. Slot N gets the colour of the first body printing with it."""
    n_slots = max(b.filament for b in scene.bodies)
    colours = []
    for slot in range(1, n_slots + 1):
        c = next((b.color for b in scene.bodies if b.filament == slot), "#E8E8E8")
        colours.append(c)
    pr, mat = profile.printer, profile.material
    nozzle = f"{profile.nozzle:g}"
    from .bambu_presets import preset_names

    printer_id, process, filament = preset_names(profile)
    cfg = {
        "version": app.split("-", 1)[1], "from": "project", "name": "project_settings",
        "printer_model": pr.slicer_printer,
        "printer_settings_id": printer_id,
        "print_settings_id": process,
        "nozzle_diameter": [nozzle],
        "layer_height": f"{profile.layer_height:g}",
        "filament_settings_id": [filament] * n_slots,
        "filament_type": [mat.slicer_type or mat.name] * n_slots,
        "filament_colour": colours,
    }
    # With Bambu Studio installed, copy the filament preset's full values into every slot;
    # otherwise only slot 1 is matched to the preset and later slots load half-empty.
    from .bambu_presets import filament_arrays

    full = filament_arrays(cfg["filament_settings_id"][0], n_slots)
    if full:
        cfg = {**full, **cfg}
    if settings:  # walls, infill, shells, brim, ironing from the model's print intent
        from ..api.printsettings import bambu_keys

        cfg.update(bambu_keys(settings))
    return json.dumps(cfg, indent=4)


def _pauses_xml(by_plate: dict[int, list[float]], multi: bool) -> str:
    """Pause-at-layer entries in Bambu Studio's format, one <plate> block per plate (type 1
    = PausePrint; the G-code is the Bambu printers' machine_pause_gcode)."""
    mode = "MultiAsSingle" if multi else "SingleExtruder"
    blocks = []
    for k in sorted(by_plate):
        layers = "".join(f'<layer top_z="{z:g}" type="1" extruder="1" color="" extra="" '
                         'gcode="M400 U1"/>\n' for z in by_plate[k])
        blocks.append(f'<plate>\n<plate_info id="{k}"/>\n{layers}<mode value="{mode}"/>\n</plate>\n')
    return ('<?xml version="1.0" encoding="utf-8"?>\n<custom_gcodes_per_layer>\n'
            + "".join(blocks) + '</custom_gcodes_per_layer>\n')


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _rels(targets: list[tuple[str, str]]) -> str:
    body = "".join(f' <Relationship Target="{t}" Id="rel-{i + 1}" Type="{ty}"/>\n'
                   for i, (t, ty) in enumerate(targets))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships '
            'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            f"{body}</Relationships>\n")


def _model_settings(objects: list[_Object], thumb: bool, supports: set[str] = frozenset()) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<config>\n']
    for o in objects:
        first = min(p.body.filament for p in o.parts if p.body.role == "part") \
            if any(p.body.role == "part" for p in o.parts) else 1
        faces = sum(len(p.mesh.faces) for p in o.parts)
        out.append(f'  <object id="{o.wrapper_id}">\n'
                   f'    <metadata key="name" value={quoteattr(o.name)}/>\n'
                   f'    <metadata key="extruder" value="{first}"/>\n'
                   f'    <metadata face_count="{faces}"/>\n')
        if o.name in supports:  # per-object override: supports on, tree style, for this piece
            out.append('    <metadata key="enable_support" value="1"/>\n'
                       '    <metadata key="support_type" value="tree(auto)"/>\n')
        for p in o.parts:
            n = len(p.mesh.faces)
            out.append(
                f'    <part id="{p.part_id}" subtype="{ROLE_SUBTYPE[p.body.role]}">\n'
                f'      <metadata key="name" value={quoteattr(p.body.name)}/>\n'
                '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
                f'      <metadata key="extruder" value="{p.body.filament}"/>\n'
                f'      <mesh_stat face_count="{n}" edges_fixed="0" degenerate_facets="0" '
                'facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n'
                '    </part>\n')
        out.append("  </object>\n")
    for k in sorted({o.plate for o in objects}):
        out.append('  <plate>\n'
                   f'    <metadata key="plater_id" value="{k}"/>\n'
                   '    <metadata key="plater_name" value=""/>\n'
                   '    <metadata key="locked" value="false"/>\n'
                   '    <metadata key="filament_map_mode" value="Auto For Flush"/>\n')
        if thumb and k == 1:
            out.append('    <metadata key="thumbnail_file" value="Metadata/plate_1.png"/>\n')
        for i, o in enumerate(objects):
            if o.plate != k:
                continue
            out.append('    <model_instance>\n'
                       f'      <metadata key="object_id" value="{o.wrapper_id}"/>\n'
                       '      <metadata key="instance_id" value="0"/>\n'
                       f'      <metadata key="identify_id" value="{100 + i}"/>\n'
                       '    </model_instance>\n')
        if k != max(o.plate for o in objects):
            out.append("  </plate>\n")
    out.append("  </plate>\n  <assemble>\n")
    for o in objects:
        x, y, z = o.offset
        out.append(f'   <assemble_item object_id="{o.wrapper_id}" instance_id="0" '
                   f'transform="1 0 0 0 1 0 0 0 1 {x:.4f} {y:.4f} {z:.4f}" offset="0 0 0" />\n')
    out.append("  </assemble>\n</config>\n")
    return "".join(out)
