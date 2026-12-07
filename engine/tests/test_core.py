"""Engine tests: examples build, checks flag known-bad shapes, exports keep their structure.
None of these need a slicer installed."""
import json
import zipfile
from pathlib import Path

import numpy as np
import pytest
from layercad import Align, Body, Box, Polygon, Pos, Scene, extrude
from layercad.backends import ModelError, evaluate
from layercad.checks import run_checks
from layercad.export import export
from layercad.profiles import make_profile
from layercad.scene import print_mesh

EX = Path(__file__).parents[2] / "examples"
P = make_profile()


@pytest.mark.parametrize("name", ["bracket", "coaster"])
def test_examples_build_watertight(name):
    r = evaluate(EX / f"{name}.py")
    for b in r.scene.bodies:
        tm = print_mesh(b)
        assert tm.is_watertight
        assert tm.volume == pytest.approx(b.shape.volume, rel=1e-2)


def test_params_override_and_errors():
    r = evaluate(EX / "bracket.py", overrides={"width": 50})
    assert r.values["width"] == 50
    with pytest.raises(ModelError, match="above the maximum"):
        evaluate(EX / "bracket.py", overrides={"width": 999})


def test_runtime_error_points_at_model_line(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from layercad import *\n\ndef model():\n    return Sphere(r=)\n")
    with pytest.raises(ModelError) as e:
        evaluate(f)
    assert e.value.kind == "syntax" and e.value.line == 4


def _checks(shape):
    return {(f.check, f.severity) for f in run_checks(Scene(Body(shape, name="t")), P).findings}


def test_check_flags_known_bad_shapes():
    assert ("build_volume", "error") in _checks(Box(300, 20, 10))
    assert ("wall_thickness", "warning") in _checks(Box(20, 20, 0.6) + Box(0.5, 20, 20))
    shelf = Pos(0, 0, 20) * Box(40, 40, 3) + Pos(18, 0, 10) * Box(4, 4, 20)
    assert ("overhang", "warning") in _checks(shelf)
    # Clockwise polygon extrudes downward -> the cut leaves a sealed cavity.
    tool = Pos(0, 0, 5) * extrude(Polygon((0, 0), (0, 5), (5, 5), (5, 0), align=None), 1)
    block = Box(20, 20, 5.5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    assert ("cavity", "warning") in _checks(block - tool)


def test_clean_examples_have_no_warnings():
    for name in ("bracket", "coaster", "hinge", "fit_test"):
        rep = run_checks(evaluate(EX / f"{name}.py").scene, P)
        assert rep.verdict == "ok", rep.summary()


def test_3mf_is_bambu_project(tmp_path, monkeypatch):
    """Without Bambu Studio's command line: preset names and a few material values only."""
    from layercad.export import bambu_presets

    monkeypatch.setattr(bambu_presets, "find_bambu_cli", lambda: None)
    scene = evaluate(EX / "coaster.py").scene
    f = export(scene, tmp_path / "c.3mf", P)
    z = zipfile.ZipFile(f)
    names = set(z.namelist())
    assert {"3D/3dmodel.model", "3D/Objects/object_1.model", "Metadata/model_settings.config",
            "Metadata/project_settings.config", "[Content_Types].xml"} <= names
    root = z.read("3D/3dmodel.model").decode()
    assert "BambuStudio-" in root and "<components>" in root
    ms = z.read("Metadata/model_settings.config").decode()
    assert 'key="name" value="star"' in ms and 'key="extruder" value="2"' in ms
    cfg = json.loads(z.read("Metadata/project_settings.config"))
    assert cfg["printer_settings_id"] == "Bambu Lab P1S 0.4 nozzle"
    assert cfg["filament_colour"] == ["#222222", "#F2B705"]
    assert not any(k.endswith("_gcode") for k in cfg)  # G-code makes Bambu warn


def test_3mf_passes_bambus_own_slicer(tmp_path):
    """MakerWorld slices every upload with Bambu Studio's engine, which crashed on a 3MF with
    only preset names ("Please refresh the page and try again"). With Bambu Studio installed
    the 3MF carries the complete settings it would save itself, and its engine slices every
    plate; multi-colour plates keep room for the prime tower (MakerWorld checks it with a
    bigger tower than the app)."""
    from layercad.engine import Engine, ModelRef
    from layercad.export.bambu_presets import bambu_check, find_bambu_cli, profiles_dir

    if find_bambu_cli() is None or profiles_dir() is None:
        pytest.skip("needs Bambu Studio")
    for name, printer in (("coaster", "bambu_a1_mini"), ("hinge", "bambu_p1s")):
        out = tmp_path / f"{name}.3mf"
        Engine().export(ModelRef.from_dict({"path": str(EX / f"{name}.py"), "printer": printer}),
                        str(out), "3mf", force=True, slice=False)
        z = zipfile.ZipFile(out)
        cfg = json.loads(z.read("Metadata/project_settings.config"))
        assert len(cfg) > 600 and "machine_start_gcode" in cfg
        assert "inherits_group" not in cfg and cfg["curr_bed_type"] == "Textured PEI Plate"
        root = z.read("3D/3dmodel.model").decode()
        assert f"BambuStudio-{cfg['version']}" in root and "Designed with LayerCAD" in root
        if name == "coaster":       # two colours
            assert cfg["filament_colour"] == ["#222222", "#F2B705"]
            assert cfg["flush_volumes_matrix"] == ["0", "280", "280", "0"]
            assert float(cfg["wipe_tower_x"][0]) > 90       # back right, clear of the coaster
        r = bambu_check(out)
        assert r["ok"], r["error"]
        assert all(p["time_s"] > 60 and p["weight_g"] > 1 for p in r["plates"])


def test_stl_and_step(tmp_path):
    scene = evaluate(EX / "coaster.py").scene
    assert export(scene, tmp_path / "c.stl", P).stat().st_size > 1000
    assert b"ISO-10303-21" in export(scene, tmp_path / "c.step", P).read_bytes()[:100]


def test_print_settings_flow_into_build_and_3mf(tmp_path):
    from layercad.engine import Engine, ModelRef

    m = tmp_path / "tower.py"
    m.write_text('from layercad import *\n\nprint_settings = PrintSettings("strong", infill=35)\n\n'
                 "def model():\n    return Box(10, 10, 60, align=(Align.CENTER, Align.CENTER, Align.MIN))\n")
    e = Engine()
    ref = ModelRef.from_dict({"path": str(m)})
    b = e.build(ref)
    assert "strong" in b["print_settings"]["summary"] and b["print_settings"]["brim"] == 5.0
    out = e.export(ref, str(tmp_path / "t.3mf"))
    cfg = json.loads(zipfile.ZipFile(out["exported"]).read("Metadata/project_settings.config"))
    assert cfg["wall_loops"] == "4" and cfg["sparse_infill_density"] == "35%"
    assert cfg["brim_type"] == "outer_only"
    with pytest.raises(ValueError):
        from layercad import PrintSettings
        PrintSettings("ultra")


def test_3mf_objects_are_packed_onto_the_plate(tmp_path):
    import re

    from layercad.engine import Engine, ModelRef

    out = Engine().export(ModelRef.from_dict({"path": str(EX / "big_sign.py")}),
                          str(tmp_path / "s.3mf"))
    model = zipfile.ZipFile(out["exported"]).read("3D/3dmodel.model").decode()
    xy = [tuple(map(float, m)) for m in re.findall(
        r'transform="1 0 0 0 1 0 0 0 1 ([\d.\-]+) ([\d.\-]+) [\d.\-]+" printable', model)]
    # two pieces joined by a dovetail (no separate pins any more)
    assert len(xy) == 2 and all(0 < x < 256 and 0 < y < 256 for x, y in xy)


def test_p3c_presets_resolve_to_names_bambu_studio_has(tmp_path):
    """The P3C names some presets differently (PCTG has ' 0.4 nozzle', no plain TPU 95A)."""
    import json
    import zipfile

    import pytest

    from layercad.export.bambu_presets import profiles_dir

    if profiles_dir() is None or not (profiles_dir() / "machine/Bambu Lab P3C.json").exists():
        pytest.skip("needs a Bambu Studio with P3C presets")
    from layercad.engine import Engine, ModelRef

    ex = Path(__file__).parents[2] / "examples" / "coaster.py"
    for mat, want in (("pctg", "Generic PCTG @BBL P3C 0.4 nozzle"),
                      ("tpu", "Bambu TPU 95A HF @BBL P3C")):
        out = tmp_path / f"{mat}.3mf"
        Engine().export(ModelRef.from_dict({"path": str(ex), "printer": "bambu_p3c",
                                            "material": mat}), str(out), "3mf", force=True)
        cfg = json.loads(zipfile.ZipFile(out).read("Metadata/project_settings.config"))
        assert cfg["printer_settings_id"] == "Bambu Lab P3C 0.4 nozzle"
        assert cfg["print_settings_id"] == "0.20mm Standard @BBL P3C"
        assert set(cfg["filament_settings_id"]) == {want}


def test_a_model_can_name_its_printer(tmp_path):
    from layercad.engine import ModelRef, model_printer

    assert model_printer('from layercad import *\nprinter = "bambu_p1p"\n') == "bambu_p1p"
    assert model_printer("x = 1\n") is None
    f = tmp_path / "m.py"
    f.write_text('from layercad import *\n\nprinter = "bambu_p3c"\n\n\ndef model():\n'
                 '    return Box(10, 10, 10)\n')
    assert ModelRef.from_dict({"path": str(f)}).printer == "bambu_p3c"
    assert ModelRef.from_dict({"path": str(f), "printer": "bambu_a1"}).printer == "bambu_a1"


def test_overlap_only_counts_within_one_printed_object():
    """Separate objects get their own spots on the plate, so only bodies of the same object
    can share volume (e.g. an assembly preview where the roof sits on the walls)."""
    from layercad import Body, Box, Scene
    from layercad.checks import run_checks
    from layercad.profiles import make_profile

    a, b = Box(20, 20, 10), Box(10, 10, 10)
    same = run_checks(Scene(Body(a, name="a"), Body(b, name="b")), make_profile(), only=["overlap"])
    apart = run_checks(Scene(Body(a, name="a", group="x"), Body(b, name="b", group="y")),
                       make_profile(), only=["overlap"])
    assert any(f.check == "overlap" for f in same.findings)
    assert not any(f.check == "overlap" for f in apart.findings)


def test_3mf_spreads_objects_over_plates_when_one_is_full(tmp_path):
    """Too many objects for one bed -> a multi-plate Bambu project, each plate inside its
    bed, nothing overlapping (lesson from the two-story garage)."""
    import re
    import zipfile

    from layercad import Body, Box, Scene
    from layercad.export import export_3mf
    from layercad.lib.remix import _read_3mf
    from layercad.profiles import make_profile

    big = [Body(Box(110, 110, 20), name=f"block {i}", group=f"block {i}") for i in range(6)]
    out = export_3mf(Scene(*big), tmp_path / "many.3mf", make_profile())
    ms = zipfile.ZipFile(out).read("Metadata/model_settings.config").decode()
    plates = re.findall(r'plater_id" value="(\d+)"', ms)
    assert plates == ["1", "2"]                       # 4 fit on a 256 mm bed, then 2 more
    boxes = [tm.bounds for _, tm in _read_3mf(out)]
    for k, (lo, hi) in enumerate(boxes):
        px = (lo[0] // (256 * 1.2)) * 256 * 1.2
        assert lo[0] - px >= 0 and hi[0] - px <= 256 and lo[1] >= 0 and hi[1] <= 256
        for lo2, hi2 in boxes[k + 1:]:
            assert (hi[:2] <= lo2[:2]).any() or (hi2[:2] <= lo[:2]).any()   # no overlap
        # nothing in (or within 5 mm of) the P1S purge corner, x 0-18, y 0-28
        assert lo[0] - px >= 23 or lo[1] >= 33


def test_assembly_collisions_between_separate_pieces(tmp_path):
    """Pieces that are printed apart but overlap where the model assembles them."""
    from layercad.engine import Engine, ModelRef

    f = tmp_path / "kit.py"
    f.write_text('''from layercad import *

params = Params(gap=Param(-2.0, min=-5, max=5))


def model(p):
    wall = Box(40, 4, 30, align=(Align.CENTER, Align.MIN, Align.MIN))
    shelf = Pos(0, 4 + p.gap, 10) * Box(30, 20, 3, align=(Align.CENTER, Align.MIN, Align.MIN))
    return Scene(Body(wall, name="wall", group="wall"), Body(shelf, name="shelf", group="shelf"))
''')
    e = Engine()
    hit = e.build(ModelRef.from_dict({"path": str(f)}))
    assert any(x["check"] == "assembly" for x in hit["checks"]["findings"])
    ok = e.build(ModelRef.from_dict({"path": str(f), "params": {"gap": 0.2}}))
    assert not any(x["check"] == "assembly" for x in ok["checks"]["findings"])


def test_a_nearly_touching_piece_is_called_loose_not_moving():
    from layercad import Body, Box, Pos, Scene
    from layercad.checks import run_checks
    from layercad.profiles import make_profile

    wall = Box(20, 4, 20)
    knob = Pos(0, -2.01 - 1, 0) * Box(2, 2, 2)   # 0.01 mm off the wall
    rep = run_checks(Scene(Body(wall + knob, name="wall")), make_profile(), only=["fused_gaps"])
    assert any("floats" in f.message for f in rep.findings)


def test_magnet_pause_goes_on_its_pieces_plate(tmp_path):
    """Multi-plate export: a captive magnet's pause is written for the plate its piece is on."""
    import re
    import zipfile

    from layercad.engine import Engine, ModelRef

    f = tmp_path / "kit.py"
    f.write_text('''from layercad import *


def model():
    pieces = [Body(Box(110, 110, 10, align=(Align.CENTER, Align.CENTER, Align.MIN)),
                   name=f"tile {i}", group=f"tile {i}") for i in range(4)]
    tag = Box(110, 110, 6, align=(Align.CENTER, Align.CENTER, Align.MIN))
    tag -= Pos(0, 0, 1) * magnet_pocket("8x2", captive=True)
    pieces.append(Body(tag, name="tag", group="tag"))
    return Scene(*pieces)
''')
    out = Engine().export(ModelRef.from_dict({"path": str(f)}), str(tmp_path / "kit.3mf"), "3mf")
    z = zipfile.ZipFile(out["exported"])
    pauses = z.read("Metadata/custom_gcode_per_layer.xml").decode()
    ms = z.read("Metadata/model_settings.config").decode()
    plate_of_tag = None
    for blk in re.findall(r"<plate>(.*?)</plate>", ms, re.S):
        pid = re.search(r'plater_id" value="(\d+)', blk).group(1)
        tag_id = re.search(r'<object id="(\d+)">\s*<metadata key="name" value="tag"', ms).group(1)
        if f'object_id" value="{tag_id}"' in blk:
            plate_of_tag = pid
    assert plate_of_tag == "2"
    assert re.search(r'<plate_info id="2"/>\s*<layer top_z=', pauses)


def test_slicer_check_reports_time_and_filament():
    """Slicer in the loop (needs OrcaSlicer and Bambu Studio's presets; skipped otherwise)."""
    import pytest

    from layercad.engine import Engine, ModelRef
    from layercad.export.bambu_presets import profiles_dir
    from layercad.slicer import find_slicer

    if find_slicer() is None or profiles_dir() is None:
        pytest.skip("needs OrcaSlicer and Bambu Studio's presets")
    ex = Path(__file__).parents[2] / "examples" / "bracket.py"
    r = Engine().slice(ModelRef.from_dict({"path": str(ex)}))
    p = r["pieces"][0]
    assert p["ok"] and 60 < p["time_s"] < 7200 and 1 < p["weight_g"] < 100
    assert r["support_g"] == 0 and "Slicer check" in r["summary"]


_SWING_MODEL = '''from layercad import *

params = Params(shelf_z=Param(10.5, min=0, max=60), open_to=Param(120, min=0, max=180))


def model(p):
    hinge = pin_hinge(length=40, d=8, leaf=15)
    frame, lid = sorted(hinge.solids(), key=lambda s: s.center().Y)   # leaf B (y > 0) moves
    shelf = Pos(20, 18, p.shelf_z) * Box(40, 14, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Scene(Body(Part(frame.wrapped), name="frame"),
                 Body(Part(lid.wrapped), name="lid", swing=hinge_swing(d=8, range=(0, p.open_to))),
                 Body(shelf, name="shelf", group="shelf"))
'''


def test_swing_check_finds_a_lid_hitting_a_shelf_at_30_degrees(tmp_path):
    """A hinged lid that runs into another piece as it opens (garage back doors vs ramp)."""
    from layercad.engine import Engine, ModelRef

    f = tmp_path / "lid.py"
    f.write_text(_SWING_MODEL)
    e = Engine()
    hit = e.build(ModelRef.from_dict({"path": str(f)}))
    sw = [x for x in hit["checks"]["findings"] if x["check"] == "swing"]
    assert len(sw) == 1 and sw[0]["body"] == "lid"
    assert "'shelf'" in sw[0]["message"] and "between 30 and" in sw[0]["message"]
    assert sw[0]["limit"] == 20 and "(0, 20)" in sw[0]["hint"]
    assert "swing" in e.check(ModelRef.from_dict({"path": str(f)}))["summary"]
    # clears: the shelf out of reach, or the lid only opening as far as it's free
    for params in ({"shelf_z": 40}, {"open_to": 20}):
        ok = e.build(ModelRef.from_dict({"path": str(f), "params": params}))
        assert not any(x["check"] == "swing" for x in ok["checks"]["findings"]), params


def test_swing_moves_and_mirrors_like_its_shape():
    from layercad import Plane, Pos, Rot, Swing, hinge_swing

    s = Pos(5, 0, 0) * Rot(0, 0, 90) * hinge_swing(d=8, range=(0, 100))
    assert s.origin == pytest.approx((5, 0, 4)) and s.direction == pytest.approx((0, 1, 0))
    m = s.mirror(Plane.YZ)          # mirrored door: same axis, opposite sense
    assert m.origin == pytest.approx((-5, 0, 4)) and m.range == (-100, 0)
    assert Swing((0, 0, 0), (0, 0, 2), range=(-35, 50)).angles() == [
        -35, -30, -20, -10, 10, 20, 30, 40, 50]
    with pytest.raises(ValueError):
        Swing((0, 0, 0), (0, 0, 0))


def test_inlaid_letters_close_together_are_not_loose_pieces(tmp_path):
    """Found on the key tag eval: 'GARAGE' at 8 mm has letters 0.04 mm apart."""
    from layercad.engine import Engine, ModelRef

    src = ("from layercad import *\n\ndef model():\n"
           "    tag = Box(62, 20, 3, align=(Align.CENTER, Align.CENTER, Align.MIN))\n"
           "    a = Pos(0, 0, 2.4) * Box(5, 8, 0.6, align=(Align.CENTER, Align.CENTER, Align.MIN))\n"
           "    name = a + Pos(5.04, 0, 0) * a\n"
           "{cut}"
           "    return Scene(Body(tag, name='tag'), Body(name, name='name', filament=2))\n")
    for cut, bad in (("    tag -= name\n", False), ("    name = Pos(0, 0, 5) * name\n", True)):
        f = tmp_path / "m.py"
        f.write_text(src.format(cut=cut))
        b = Engine().build(ModelRef.from_dict({"path": str(f)}))
        assert any(x["check"] == "fused_gaps" for x in b["checks"]["findings"]) is bad, b["summary"]


def test_section_views_show_the_inside():
    import numpy as np

    from layercad import Body, Box, Scene
    from layercad.scene.render import BG, render_view

    scene = Scene(Body(Box(40, 40, 40) - Box(20, 60, 20), name="tube", color="#FF0000"))
    solid = np.asarray(render_view(scene, "right", 200, dims=False))
    cut = np.asarray(render_view(scene, "section:y=5", 200, dims=False))
    assert tuple(solid[100, 100]) != BG                 # closed side
    assert tuple(cut[100, 100]) == BG                   # the cut shows the hole through it
    assert tuple(cut[40, 100]) != BG
    with pytest.raises(ValueError, match="section:x"):
        render_view(scene, "section:q", 100)
    with pytest.raises(ValueError, match="only reaches"):
        render_view(scene, "section:x=90", 100)


def test_holes_ignore_slot_ends_and_inside_corners():
    from layercad import Axis, Box, Cylinder, Pos, SlotOverall, extrude, fillet
    from layercad.evalgeom import holes

    part = Box(60, 40, 5) - extrude(SlotOverall(20, 4), 20, both=True) - Pos(20, 0, 0) * Cylinder(3, 20)
    assert [round(h.d, 2) for h in holes(part)] == [6.0]
    tray = Box(40, 40, 20) - Pos(0, 0, 3) * fillet(Box(30, 30, 20).edges().filter_by(Axis.Z), 4)
    assert holes(tray) == []


def test_printed_renders_lay_pieces_side_by_side(tmp_path):
    """An assembled kit used to be drawn with every piece on top of the others."""
    from layercad.engine import Engine, ModelRef

    f = tmp_path / "kit.py"
    f.write_text("from layercad import *\n\ndef model():\n    return Scene(\n"
                 "        Body(Box(30, 30, 5), name='a', group='a'),\n"
                 "        Body(Pos(0, 0, 5) * Box(30, 30, 5), name='b', group='b'))\n")
    e, r = Engine(), ModelRef.from_dict({"path": str(f)})
    s = e._plate_places(e.printed(r), r.profile())
    a, b = (s[k](np.zeros((1, 3)))[0] for k in "ab")
    assert abs(a[0] - b[0]) >= 30 or abs(a[1] - b[1]) >= 30
    assert e.render(r, layout="printed")[:4] == b"\x89PNG"


def _found(shape, name):
    from layercad import Body, Scene
    from layercad.checks import run_checks
    from layercad.profiles import make_profile

    return [f for f in run_checks(Scene(Body(shape, name="p")), make_profile()).findings
            if f.check == name]


def test_thin_pillars_are_flagged_and_braced_ones_are_not():
    from layercad import Align, Box, Cylinder, Pos

    m = (Align.CENTER, Align.CENTER, Align.MIN)
    base = Box(60, 40, 4, align=m)
    pin = base + Pos(10, 5, 4) * Cylinder(1.5, 50, align=m)
    f = _found(pin, "pillar")
    assert len(f) == 1 and f[0].severity == "warning" and "3.0 mm wide" in f[0].message
    assert "x 10, y 5" in f[0].message
    assert _found(base + Pos(10, 5, 4) * Cylinder(1.5, 20, align=m), "pillar") == []
    assert _found(base + Pos(10, 5, 4) * Cylinder(6, 80, align=m), "pillar") == []
    wall = base + Pos(0, 0, 4) * Box(50, 1.6, 50, align=m)     # a wall braces itself
    assert _found(wall, "pillar") == []
    twins = pin + Pos(-10, 5, 4) * Cylinder(1.5, 50, align=m)
    assert "2 like it" in _found(twins, "pillar")[0].message


def test_sealed_in_supports_are_flagged():
    from layercad import Align, Box, Pos

    m = (Align.CENTER, Align.CENTER, Align.MIN)
    room = Box(80, 80, 60, align=m) - Pos(0, 0, 4) * Box(60, 60, 50, align=m)
    peep = room - Pos(38, 28, 8) * Box(40, 3, 3)               # not even a window helps
    assert _found(peep, "trapped_support")
    garage = room - Pos(40, 0, 4) * Box(60, 50, 40, align=m)   # open door: reach in
    assert _found(garage, "overhang") and _found(garage, "trapped_support") == []


def test_tiny_feet_get_a_brim():
    from layercad import Align, Box, Pos

    m = (Align.CENTER, Align.CENTER, Align.MIN)
    stool = Pos(0, 0, 18) * Box(30, 20, 4, align=m)
    for x in (-13, 13):
        for y in (-8, 8):
            stool += Pos(x, y, 0) * Box(3, 3, 18, align=m)
    f = _found(stool, "bed_contact")
    assert f and "4 separate spots" in f[0].message


def test_gaps_between_colours_of_one_object_are_checked():
    from layercad import Body, Box, Cylinder, Scene
    from layercad.checks import run_checks
    from layercad.profiles import make_profile

    def gaps(r):
        ring = Box(40, 40, 10) - Cylinder(10 + r, 10)
        s = Scene(Body(ring, name="ring"), Body(Cylinder(10, 10), name="wheel", filament=2))
        return [f.severity for f in run_checks(s, make_profile()).findings if f.check == "fused_gaps"]

    assert gaps(0.1) == ["error"] and gaps(0.35) == []
    assert gaps(0.0) == []                      # an inlay: touching is joined


def test_turning_pieces_saves_a_plate():
    from layercad import Body, Box, Scene
    from layercad.export.threemf import _layout
    from layercad.profiles import make_profile

    def plates(sizes, **kw):
        bodies = [Body(Box(w, d, 5), name=f"p{i}", group=f"p{i}") for i, (w, d) in enumerate(sizes)]
        return _layout(Scene(*bodies), make_profile(**kw), "preview")

    same = plates([(60, 40), (60, 40)])
    assert not any(o.turned for o in same)              # no reason to turn anything
    mixed = plates([(230, 100), (100, 230)])            # side by side only if one turns
    assert {o.plate for o in mixed} == {1} and sum(o.turned for o in mixed) == 1
    for o in mixed:                                     # meshes, places and beds agree
        m = o.parts[0].mesh
        lo, hi = m.bounds[0] + o.offset, m.bounds[1] + o.offset
        assert lo[0] >= 4.9 and lo[1] >= 4.9 and hi[0] <= 251.1 and hi[1] <= 251.1
        w, d = (230, 100) if o.name == "p0" else (100, 230)
        got = np.ptp(o.place(np.array([[0, 0, 0], [w, d, 0]])), axis=0)
        assert got[:2] == pytest.approx(m.extents[:2])
    boxes = [(o.parts[0].mesh.bounds[:, :2] + o.offset[:2]) for o in mixed]
    assert (boxes[0][0] >= boxes[1][1]).any() or (boxes[1][0] >= boxes[0][1]).any()


def test_fits_between_assembled_pieces_are_measured(tmp_path):
    from layercad.engine import Engine, ModelRef

    f = tmp_path / "peg.py"
    f.write_text("from layercad import *\nparams = Params(gap=Param(0.2, min=-0.5, max=3))\n\n"
                 "def model(p):\n"
                 "    block = Box(30, 30, 20) - Cylinder(5 + p.gap, 30)\n"
                 "    return Scene(Body(block, name='block', group='block'),\n"
                 "                 Body(Cylinder(5, 30), name='peg', group='peg'))\n")

    def fits(gap):
        return Engine().fits(ModelRef.from_dict({"path": str(f), "params": {"gap": gap}}))

    r = fits(0.2)
    assert r["pairs"][0]["gap_mm"] == pytest.approx(0.2, abs=0.02) and "sliding" in r["summary"]
    assert "overlap" in fits(-0.2)["summary"]
    assert fits(2)["pairs"] == [] and "assembled positions" in fits(2)["summary"]


def test_split_to_fit_cuts_both_ways_when_one_way_is_not_enough():
    """A 220 mm round tray on an A1 mini (180 mm bed): quarters, each fitting the bed."""
    from layercad import Align, Cylinder, Pos, split_to_fit
    from layercad.profiles import _active, make_profile, use_profile

    tray = Cylinder(110, 15, align=(Align.CENTER, Align.CENTER, Align.MIN))
    tray -= Pos(0, 0, 3) * Cylinder(107, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
    token = use_profile(make_profile("bambu_a1_mini"))
    try:
        s = split_to_fit(tray)
    finally:
        _active.reset(token)
    assert len(s.pieces) == 4
    for p in s.pieces:
        bb = p.bounding_box()
        assert bb.size.X <= 170 and bb.size.Y <= 170
    assert abs(sum(p.volume for p in s.pieces) - tray.volume) / tray.volume < 0.01


def test_mesh_booleans_drop_paper_thin_slivers():
    """(a + b) - a leaves slivers along a's surface that would print as mid-air islands."""
    import trimesh

    from layercad import Align, Cylinder, Pos
    from layercad.lib.remix import MeshPart

    ring = trimesh.creation.annulus(20, 25, 10)
    ring.apply_translation((0, 0, 5))
    m = MeshPart(ring)
    cap = (m + Pos(0, 0, 2) * Cylinder(27, 12, align=(Align.CENTER, Align.CENTER, Align.MIN))) - m
    assert len(cap._mf.decompose()) == 1


def test_find_thread_measures_downloaded_threads():
    from layercad import Align, Cylinder, as_mesh, on, tap, threaded_rod, top

    rod = as_mesh(threaded_rod(d=20, pitch=2.5, length=15)).find_thread()
    assert rod.external and rod.pitch == pytest.approx(2.5, abs=0.05)
    assert 19.5 < rod.major_d <= 20.0 and rod.right_handed
    nut = Cylinder(20, 12, align=(Align.CENTER, Align.CENTER, Align.MIN))
    nut = as_mesh(tap(nut, on(top(nut)), d=20, pitch=2.5, depth=12)).find_thread()
    assert not nut.external and nut.pitch == pytest.approx(2.5, abs=0.05)


def test_thread_cutter_makes_a_lid_that_screws_on():
    """A cap cut by a downloaded jar's own thread fits with the sliding fit, no overlap."""
    from pathlib import Path

    from layercad import Align, Cylinder, Pos, as_mesh, remix
    from layercad.profiles import fit

    jar = remix(Path(__file__).parents[2] / "evals" / "fixtures" / "jar.stl")
    t = jar.find_thread()
    assert t.external and t.pitch == pytest.approx(3.0, abs=0.05)
    z0 = t.origin[2] + 0.4
    cap = Pos(0, 0, z0) * Cylinder(t.major_d / 2 + 2.4, t.length + 1 + 2.4,
                                   align=(Align.CENTER, Align.CENTER, Align.MIN))
    lid = as_mesh(cap) - jar.thread_cutter(t)
    assert (lid._mf ^ jar._mf).volume() < 0.05                   # nothing overlaps
    # screwed down, it can still rattle sideways by the sliding fit
    moved = lid.moved(Pos(fit("sliding") + 0.05, 0, 0))
    assert (moved._mf ^ jar._mf).volume() > 0.05


def test_list_faces_gives_the_radius_of_trimmed_cylinders():
    """The fold hook eval: list_faces crashed on a cylinder face built on a trimmed
    surface, where build123d's Face.radius is None."""
    from build123d import Face
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.Geom import Geom_CylindricalSurface, Geom_RectangularTrimmedSurface
    from OCP.gp import gp_Ax3

    from layercad.lib.selectors import describe_faces

    surf = Geom_RectangularTrimmedSurface(Geom_CylindricalSurface(gp_Ax3(), 4.0), 0, 3.0, 0, 10)
    f = Face(BRepBuilderAPI_MakeFace(surf, 1e-6).Face())
    assert f.radius is None and f.geom_type.name == "CYLINDER"
    d = describe_faces(f, "part")
    assert d[0]["radius"] == 4.0


def test_counterbore_that_goes_through_is_flagged():
    """NEMA 17 eval: a 5 mm foot with M5 socket counterbores (5.2 mm deep) had no shank
    left, so the screw heads would pull through."""
    from layercad import Align, Body, Box, Pos, Scene, hole
    from layercad.checks import run_checks
    from layercad.profiles import make_profile

    def foot(t):
        p = Box(40, 40, t, align=(Align.CENTER, Align.CENTER, Align.MIN))
        p -= Pos(0, 0, t) * hole(screw="M5", through=True, head="socket")
        rep = run_checks(Scene(Body(p, name="foot")), make_profile())
        return [f for f in rep.findings if f.check == "counterbore"]

    assert foot(5) and "M5" in foot(5)[0].message
    assert not foot(9)


def test_raised_details_on_another_colour_are_held_and_not_weak():
    """2026 ornament: letters standing on a medallion of another colour were called
    'moving parts', and 1 mm raised lettering was called weak."""
    m = (Align.CENTER, Align.CENTER, Align.MIN)
    plate = Box(60, 20, 3, align=m)
    raised = (Pos(-2.6, 0, 3) * Box(5, 5, 1, align=m) + Pos(2.6, 0, 3) * Box(5, 5, 1, align=m)
              + Pos(12, 0, 3) * Box(0.6, 10, 1, align=m))     # 0.2 mm apart, a 0.6 mm stroke

    def found(*bodies):
        return {(f.check, f.severity) for f in run_checks(Scene(*bodies), P).findings
                if f.body == "raised"}

    on_plate = found(Body(plate, name="plate"), Body(raised, name="raised", filament=2))
    assert not any(c == "fused_gaps" for c, _ in on_plate)
    assert ("wall_thickness", "warning") not in on_plate
    assert ("wall_thickness", "info") in on_plate
    # the same pieces alone on the bed really are separate parts that may stick
    alone = found(Body(Pos(0, 0, -3) * raised, name="raised"))
    assert ("fused_gaps", "warning") in alone
