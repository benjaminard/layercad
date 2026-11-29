"""Support-free printing: the verdict, orientation, fixes, code patching, end to end."""
import ast

import pytest
from layercad import Align, Body, Box, Pos, Scene, face, hole, on, teardrop
from layercad.checks import run_checks
from layercad.codeedit import (body_vars, insert_before_return, set_body_orientation,
                               set_print_orientation)
from layercad.engine import Engine, ModelRef
from layercad.profiles import make_profile
from layercad.scene.orient import as_printed, euler_for_up, matrix
from layercad.support.orient import best_orientation

P = make_profile()
BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)


def supports(shape, profile=P, orientation=None):
    sc = Scene(Body(shape, name="x"), print_orientation=orientation)
    return run_checks(as_printed(sc), profile).supports


def t_shelf():  # a plate on a thin post: needs support upright, none upside down
    return Pos(0, 0, 20) * Box(40, 40, 3) + Pos(18, 0, 10) * Box(4, 4, 20)


# --- the verdict --------------------------------------------------------------------------

def test_verdict_and_strict_mode():
    sup = supports(t_shelf())
    assert sup["needed"] and sup["area_mm2"] > 1000
    strict = run_checks(Scene(Body(t_shelf(), name="x")), make_profile(support_free=True))
    assert any(f.check == "overhang" and f.severity == "error" for f in strict.findings)
    assert not supports(Box(20, 20, 20))["needed"]


def test_cantilever_is_not_a_bridge_but_a_real_bridge_is():
    wall = Box(40, 5, 50, align=(Align.CENTER, Align.MIN, Align.MIN))
    ledge = Pos(0, 0, 30) * Box(40, 25, 4, align=(Align.CENTER, Align.MIN, Align.MIN))
    assert supports(wall + ledge)["needed"]
    side = Box(40, 5, 30, align=(Align.CENTER, Align.MIN, Align.MIN))
    roof = Pos(0, 0, 30) * Box(40, 25, 3, align=(Align.CENTER, Align.MIN, Align.MIN))
    assert not supports(side + Pos(0, 20, 0) * side + roof)["needed"]


def test_sideways_hole_is_not_mistaken_for_a_flat_ceiling():
    blk = Box(40, 40, 40, align=BOTTOM)
    blk -= on(face(blk, "-Y", "largest")) * hole(d=18, through=True)
    assert supports(blk)["needed"]


# --- orientation --------------------------------------------------------------------------

@pytest.mark.parametrize("up", [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, -1),
                                (0.3, 0.5, 0.8)])
def test_euler_for_up_points_up(up):
    import numpy as np

    u = np.array(up, float) / np.linalg.norm(up)
    assert (matrix(euler_for_up(u)) @ u)[2] == pytest.approx(1, abs=1e-3)


def test_printed_scene_rotates_and_sits_on_bed():
    sc = as_printed(Scene(Body(Box(10, 20, 30), name="b"), print_orientation=(90, 0, 0)))
    bb = sc.bodies[0].shape.bounding_box()
    assert bb.size.Z == pytest.approx(20) and bb.min.Z == pytest.approx(0, abs=1e-6)


def test_best_orientation_flips_the_t_shelf_and_keeps_good_parts():
    r = best_orientation(Scene(Body(t_shelf(), name="x")), P, "model", (0, 0, 0))
    assert r.improved and r.after_area == 0
    ok = best_orientation(Scene(Body(Box(20, 20, 10), name="x")), P, "model", (0, 0, 0))
    assert not ok.improved


def test_orientation_never_balances_on_a_corner():
    cube = Box(40, 40, 40, align=BOTTOM)
    cube -= on(face(cube, "-Y", "largest")) * hole(d=18, through=True)
    cube -= on(face(cube, "+X", "largest")) * hole(d=16, depth=12)
    r = best_orientation(Scene(Body(cube, name="x")), P, "model", (0, 0, 0))
    assert all(abs(a) % 90 < 1e-6 for a in r.rotation), r.rotation


# --- fixes --------------------------------------------------------------------------------

def test_teardrops_remove_the_need_for_support():
    blk = Box(30, 20, 20, align=BOTTOM)
    side = face(blk, "-Y", "largest")
    plain = blk - on(side) * hole(d=10, through=True)
    assert supports(plain)["needed"]
    assert not supports(blk - on(side) * hole(d=10, through=True, teardrop=True))["needed"]
    cyl = next(f for f in plain.faces() if f.geom_type.name == "CYLINDER")
    assert not supports(plain - teardrop(cyl))["needed"]
    with pytest.raises(ValueError, match="vertical"):
        teardrop(next(f for f in (blk - Pos(0, 0, 20) * hole(d=6, through=True)).faces()
                      if f.geom_type.name == "CYLINDER"))


# --- code patching ------------------------------------------------------------------------

CODE = '''from layercad import *

params = Params(size=Param(30))


def model(p):
    jar = Box(10, 10, 10)
    lid = Box(5, 5, 5)
    return Scene(Body(jar, name="jar", group="a"), Body(lid, name="lid", group="b"))
'''


def test_code_edits_keep_valid_python():
    assert body_vars(CODE) == {"jar": "jar", "lid": "lid"}
    c = set_print_orientation(CODE, (90, 0, 0))
    c = set_print_orientation(c, (180, 0, 0))  # replaces, doesn't duplicate
    assert c.count("print_orientation =") == 1 and "(180, 0, 0)" in c
    c = insert_before_return(c, ["jar -= Box(1, 1, 1)"])
    assert "    jar -= Box(1, 1, 1)\n    return" in c
    c = set_body_orientation(c, {"b": (0, 90, 0)}, {"jar": "a", "lid": "b"})
    assert 'group="b", orientation=(0, 90, 0))' in c
    ast.parse(c)


# --- end to end ---------------------------------------------------------------------------

def test_make_support_free_end_to_end(tmp_path):
    f = tmp_path / "block.py"
    f.write_text('''from layercad import *

def model():
    cube = Box(40, 40, 40, align=(Align.CENTER, Align.CENTER, Align.MIN))
    cube -= on(face(cube, "-Y", "largest")) * hole(d=18, through=True)
    cube -= on(face(cube, "+X", "largest")) * hole(d=16, depth=12)
    return Scene(Body(cube, name="cube"))
''')
    e = Engine()
    res = e.support_free(ModelRef.from_dict({"path": str(f)}))
    assert res["before_area_mm2"] > 500 and res["after_area_mm2"] == 0
    assert "print_orientation" in res["code"] and "teardrop(" in res["code"]
    assert "cube -= teardrop(" in res["code"]  # uses the model's own variable name
    f.write_text(res["code"])
    after = e.build(ModelRef.from_dict({"path": str(f), "support_free": True}))
    assert after["ok"] and not after["checks"]["supports"]["needed"]
    assert after["checks"]["verdict"] != "errors"


def test_support_free_leaves_good_models_alone(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text("from layercad import *\n\ndef model():\n    return Box(20, 20, 10)\n")
    res = Engine().support_free(ModelRef.from_dict({"path": str(f)}))
    assert res["code"] is None and "Already prints without supports" in res["summary"]


def test_load_direction_warns_and_orients_for_strength(tmp_path):
    f = tmp_path / "hook.py"
    f.write_text('''from layercad import *

print_settings = PrintSettings("strong", load=(0, 0, -1))


def model():
    plate = Box(20, 5, 70, align=(Align.CENTER, Align.MIN, Align.MIN))
    arm = Box(20, 18, 5, align=(Align.CENTER, Align.MIN, Align.MIN))
    lip = Pos(0, 13, 0) * Box(20, 5, 14, align=(Align.CENTER, Align.MIN, Align.MIN))
    return Scene(Body(plate + arm + lip, name="hook"))
''')
    e = Engine()
    b = e.build(ModelRef.from_dict({"path": str(f)}))
    assert any(x["check"] == "layer_strength" for x in b["checks"]["findings"])
    res = e.support_free(ModelRef.from_dict({"path": str(f)}))
    assert res["code"] and "print_orientation" in res["code"]
    f.write_text(res["code"])
    after = e.build(ModelRef.from_dict({"path": str(f)}))
    assert not any(x["check"] == "layer_strength" for x in after["checks"]["findings"])
    assert not after["checks"]["supports"]["needed"]


def test_islands_are_found_and_fixed_by_orientation(tmp_path):
    """A tab hanging under a lip starts in mid-air (the garage ramp's hook): the islands
    check finds it, it counts as needing supports, and make_support_free lays the part so
    nothing floats, writing print_orientations even when bodies are built in a loop."""
    import zipfile

    f = tmp_path / "hook.py"
    f.write_text('''from layercad import *


def model():
    block = Box(40, 30, 30, align=(Align.CENTER, Align.MIN, Align.MIN))
    lip = Pos(0, -6, 26) * Box(40, 6, 4, align=(Align.CENTER, Align.MIN, Align.MIN))
    tab = Pos(0, -4, 24) * Box(30, 1.5, 2.01, align=(Align.CENTER, Align.MIN, Align.MIN))
    pieces = {"hook": block + lip + tab}
    return Scene(*[Body(s, name=n, group=n) for n, s in pieces.items()])
''')
    e = Engine()
    b = e.build(ModelRef.from_dict({"path": str(f)}))
    assert any(x["check"] == "island" for x in b["checks"]["findings"])
    assert b["checks"]["supports"]["needed"]
    out = e.export(ModelRef.from_dict({"path": str(f)}), str(tmp_path / "hook.3mf"), "3mf")
    ms = zipfile.ZipFile(out["exported"]).read("Metadata/model_settings.config").decode()
    assert 'key="enable_support" value="1"' in ms     # the slicer gets supports for it
    res = e.support_free(ModelRef.from_dict({"path": str(f)}))
    assert "print_orientation" in res["code"]   # one piece: the model-wide setting
    f.write_text(res["code"])
    after = e.build(ModelRef.from_dict({"path": str(f)}))
    assert not after["checks"]["supports"]["needed"]
    out = e.export(ModelRef.from_dict({"path": str(f)}), str(tmp_path / "hook2.3mf"), "3mf")
    ms = zipfile.ZipFile(out["exported"]).read("Metadata/model_settings.config").decode()
    assert "enable_support" not in ms


def test_print_orientations_table_patches_pieces_built_in_a_loop():
    from layercad.codeedit import set_print_orientations

    code = "from layercad import *\n\n\ndef model():\n    return Box(1, 1, 1)\n"
    c = set_print_orientations(code, {"ramp": (0, -90, 0)})
    c = set_print_orientations(c, {"roof": (180, 0, 0)})          # merges, doesn't duplicate
    assert c.count("print_orientations =") == 1
    assert "'ramp': (0, -90, 0)" in c and "'roof': (180, 0, 0)" in c
    ast.parse(c)
