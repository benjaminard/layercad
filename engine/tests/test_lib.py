"""Threads, joints and fits: printed parts must actually go together."""
from pathlib import Path

import pytest
from layercad import (Align, Body, Box, Pos, Scene, fit, hole, on, peg, pin_hinge,
                         Cylinder, Rot, snap_hook, tap, thread_socket, thread_stud,
                         threaded_rod, top)
from layercad.checks import run_checks
from layercad.profiles import make_profile

P = make_profile()


def test_bolt_threads_into_nut_without_overlap():
    rod = threaded_rod("M8", 12)
    nut = Box(14, 14, 8, align=(Align.CENTER, Align.CENTER, Align.MIN))
    nut = Pos(0, 0, 2) * tap(nut, on(top(nut)), "M8", depth=8)
    assert rod.is_valid and nut.is_valid
    overlap = (rod & nut).volume
    assert overlap < 1.0, f"printed bolt and nut overlap by {overlap:.2f} mm^3"
    assert rod.distance_to(nut) == pytest.approx(0, abs=0.5)  # but they're close


def _stacked_joint(z=45.0, **socket_kw):
    """A stud on a lower part and a socket in the part stacked on it, both at joint z."""
    stud = thread_stud(z, d=16, pitch=3, length=10)
    upper = Pos(0, 0, z) * Cylinder(14, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return stud, thread_socket(upper, z, d=16, pitch=3, depth=11, **socket_kw)


def test_stud_and_socket_at_the_same_joint_mesh():
    # MV7 prism stand: stacked twisted parts need phase-matched threads.
    stud, upper = _stacked_joint()
    assert stud.is_valid and upper.is_valid and len(upper.solids()) == 1  # no floating tooth
    overlap = (stud & upper).volume
    assert overlap < 1e-3, f"stud and socket overlap by {overlap:.3f} mm^3"
    assert stud.distance_to(upper) < 0.3  # meshed, not just a loose hole
    # seat=0 centres the thread: it stays clear turned either way, so it's in the middle
    # of the gap rather than on one flank
    _, centred = _stacked_joint(seat=0)
    for turn in (-10, 10):
        overlap = (stud & Rot(0, 0, turn) * centred).volume
        assert overlap < 1e-3, f"centred socket turned {turn} deg overlaps by {overlap:.3f}"


def test_socket_thread_not_turned_half_a_turn_collides(monkeypatch):
    # Known-bad: an internal IsoThread built at the same z as the external one is half a
    # turn out of phase; without thread_socket's 180 deg turn the teeth collide.
    from layercad.lib import threads

    monkeypatch.setattr(threads, "_MESH_TURN", 0.0)
    stud, upper = _stacked_joint()
    assert (stud & upper).volume > 50
    with pytest.raises(ValueError, match="seat"):
        thread_socket(upper, 45, d=16, pitch=3, seat=2)


def test_custom_coarse_thread_and_bad_size():
    assert threaded_rod(d=40, pitch=3, length=8).is_valid
    with pytest.raises(ValueError, match="unknown thread"):
        threaded_rod("M7", 10)


def test_hinge_prints_free_and_tight_gap_is_flagged():
    h = pin_hinge(length=40, d=8)
    assert len(h.solids()) == 2
    found = {(f.check, f.severity) for f in run_checks(Scene(Body(h, name="h")), P).findings}
    assert not any(c == "fused_gaps" for c, _ in found)
    tight = run_checks(Scene(Body(pin_hinge(gap=0.1), name="h")), P).findings
    assert ("fused_gaps", "error") in {(f.check, f.severity) for f in tight}


def test_fitted_hole_is_bigger_than_its_peg():
    snug = hole(d=5, depth=6, fit="snug").bounding_box().size.X
    loose = hole(d=5, depth=6, fit="loose").bounding_box().size.X
    assert 5 < snug < loose
    assert snug == pytest.approx(5 + 2 * fit("snug") + P.material.hole_shrink_mm, abs=1e-6)
    assert peg(d=5, h=6).is_valid and snap_hook().is_valid


def test_text_tools_and_logo(tmp_path):
    from layercad import engrave, inlay, logo, text
    from layercad.backends import evaluate

    plate = Box(60, 20, 3, align=(Align.CENTER, Align.CENTER, Align.MIN))
    raised = plate + on(top(plate)) * text("HI", size=8, height=0.8)
    assert raised.bounding_box().size.Z == pytest.approx(3.8, abs=0.01)
    cut = plate - on(top(plate)) * engrave("HI", size=8, depth=0.6)
    assert cut.volume < plate.volume and cut.bounding_box().size.Z == pytest.approx(3)
    name = on(top(plate)) * inlay("HI", size=8, depth=0.6)
    assert (plate - name).volume + name.volume == pytest.approx(plate.volume, rel=1e-4)
    svg = Path(__file__).parent / "star.svg"
    lg = logo(svg, width=30)
    bb = lg.bounding_box()
    assert bb.size.X == pytest.approx(30, abs=0.01) and bb.size.Z == pytest.approx(0.8)
    assert abs(bb.center().X) < 0.01 and abs(bb.center().Y) < 0.01
    # tiny text is reported as a build warning, with the model line
    m = tmp_path / "tiny.py"
    m.write_text("from layercad import *\n\ndef model():\n"
                 "    p = Box(20, 10, 2)\n    p -= on(top(p)) * engrave('x', size=2)\n"
                 "    return p\n")
    r = evaluate(m)
    assert any("thinner than one" in w and "line 5" in w for w in r.warnings), r.warnings


def test_captive_magnets_pause_and_open_pockets(tmp_path):
    import zipfile

    from layercad import magnet_pocket
    from layercad.engine import Engine, ModelRef

    # open pocket: wider than the magnet, a bit deeper than it
    tool = magnet_pocket("6x3")
    bb = tool.bounding_box()
    assert 6 < bb.size.X < 6.6 and 3.1 <= bb.size.Z < 3.3
    m = tmp_path / "tag.py"
    m.write_text("from layercad import *\n\ndef model():\n"
                 "    t = Box(60, 20, 4.4, align=(Align.CENTER, Align.CENTER, Align.MIN))\n"
                 "    for x in (-20, 20):\n"
                 "        t -= Pos(x, 0, 0.6) * magnet_pocket('8x2', captive=True)\n"
                 "    return t\n")
    e = Engine()
    ref = ModelRef.from_dict({"path": str(m)})
    rep = e.check(ref)
    caps = [f for f in rep["findings"] if f["check"] == "captive_insert"]
    assert len(caps) == 1 and caps[0]["message"].startswith("2 sealed pockets")
    assert caps[0]["value"] == pytest.approx(3.0)  # pocket top 2.8 -> pause before 3.0
    assert not any(f["check"] == "cavity" for f in rep["findings"])  # not a "mistake"
    out = e.export(ref, str(tmp_path / "tag.3mf"))
    xml = zipfile.ZipFile(out["exported"]).read("Metadata/custom_gcode_per_layer.xml").decode()
    assert 'top_z="3" type="1"' in xml and "M400 U1" in xml


def test_remix_mesh_and_step(tmp_path):
    import trimesh as tm_

    from layercad import Axis, MeshPart, fillet, hole, remix, text
    from layercad.export import export_step_file, export_stl

    b = Box(40, 30, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
    export_stl(Scene(Body(b, name="b")), tmp_path / "b.stl")
    export_step_file(Scene(Body(b, name="b")), tmp_path / "b.step")
    m = remix(tmp_path / "b.stl")
    assert isinstance(m, MeshPart) and m.size.Z == pytest.approx(10, abs=1e-3)
    cut = m - m.at("+Z", at=(10, 0)) * hole(d=5, through=True)
    assert cut.volume == pytest.approx(m.volume - 3.14159 * (2.5 + 0.075) ** 2 * 10, rel=0.02)
    assert (m + m.at("+Z") * text("HI", size=8, height=1)).size.Z == pytest.approx(11, abs=0.01)
    assert m.resized(z=20).size.X == pytest.approx(80, abs=0.01)
    assert m.cut_below(4).size.Z == pytest.approx(6, abs=0.01)
    s = remix(tmp_path / "b.step")  # STEP stays an editable solid
    s = fillet(s.edges().group_by(Axis.Z)[-1], 1)
    assert s.is_valid
    open_mesh = tm_.Trimesh(vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0]], faces=[[0, 1, 2]])
    open_mesh.export(tmp_path / "bad.stl")
    with pytest.raises(ValueError, match="closed solid"):
        remix(tmp_path / "bad.stl")


def test_loosen_thread_on_an_imported_mesh():
    """A downloaded thread that's too tight: the post gets thinner and the hole wider by
    half the sliding fit each, only over the thread; everything else stays put."""
    import numpy as np
    import trimesh as tm_

    from layercad import MeshPart
    from layercad.profiles import fit

    def radius_at(m, z):
        v = m.mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1]).vertices
        return np.hypot(v[:, 0], v[:, 1])

    def cyl(r, z0, z1):
        c = tm_.creation.cylinder(radius=r, height=z1 - z0, sections=64)
        return MeshPart(c.apply_translation((0, 0, (z0 + z1) / 2)), "cyl")

    post = cyl(6, -10, 0) + cyl(5, 0, 10)  # a shoulder with a "thread" on top
    by = fit("sliding") / 2
    thin = post.loosen_thread((0, 0, 0), (0, 0, 1), length=10, d=10, external=True)
    assert radius_at(thin, 5).max() == pytest.approx(5 - by, abs=1e-3)
    assert radius_at(thin, -5).max() == pytest.approx(6, abs=1e-3)  # the shoulder stays
    block = MeshPart(tm_.creation.box((30, 30, 10)), "block") - MeshPart(
        tm_.creation.cylinder(radius=5, height=12, sections=64), "hole")
    wide = block.loosen_thread((0, 0, -5), (0, 0, 1), length=10, d=10, external=False)
    assert wide.size.X == pytest.approx(30, abs=1e-6)  # the box outside didn't move
    assert radius_at(wide, 0).min() - radius_at(block, 0).min() == pytest.approx(by, abs=0.005)
    assert wide.volume < block.volume
    tube = MeshPart(tm_.creation.annulus(r_min=5, r_max=5.3, height=10, sections=64), "tube")
    with pytest.raises(ValueError, match="cut into it"):  # the wall is too close to widen
        tube.loosen_thread((0, 0, -5), (0, 0, 1), length=10, d=10, external=False)


def test_remix_parts_of_a_multi_object_3mf(tmp_path):
    """MakerWorld-style 3MFs hold several named objects: each comes back on its own, in
    place, under its slicer name (this needs trimesh's 3MF reader: networkx + lxml)."""
    from layercad import remix_parts
    from layercad.export import export_3mf

    a = Box(20, 20, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
    c = Pos(0, 0, 0) * Box(10, 10, 30, align=(Align.CENTER, Align.CENTER, Align.MIN))
    export_3mf(Scene(Body(a, name="base", group="base"), Body(c, name="post", group="post")),
               tmp_path / "two.3mf", make_profile())
    parts = remix_parts(tmp_path / "two.3mf")
    assert set(parts) == {"base", "post"}
    assert parts["post"].size.Z == pytest.approx(30, abs=1e-3)
    assert parts["base"].volume == pytest.approx(4000, rel=1e-3)


def test_skadis_constants_exported():
    # a model needs the board/slot sizes to draw its own tabs (backpack hook)
    import layercad
    ns = {}
    exec("from layercad import *", ns)
    for name in ("SKADIS_BOARD", "SKADIS_SLOT", "SKADIS_PITCH", "SKADIS_ROW"):
        assert name in ns, name
    assert layercad.SKADIS_SLOT == (5.0, 15.0)


def test_gridfinity_skadis_and_sizes():
    from layercad import (find_size, gridfinity_baseplate, gridfinity_bin, size,
                          skadis_mount)
    from layercad.checks import run_checks
    from layercad.profiles import make_profile

    P = make_profile()
    b = gridfinity_bin(2, 1, 6, magnets=True, dividers=1)
    bb = b.bounding_box()
    assert (bb.size.X, bb.size.Y) == pytest.approx((83.5, 41.5), abs=0.01)
    assert bb.size.Z == pytest.approx(6 * 7 + 4.0, abs=0.01)  # units + lip (knife edge cut to 0.4 flat)
    for part in (b, gridfinity_bin(3, 2, 4), gridfinity_baseplate(3, 3)):
        assert part.is_valid
        assert not run_checks(Scene(Body(part, name="g")), P).supports["needed"]
    # a 1x1 bin's foot fits a baseplate pocket with clearance all round
    foot = gridfinity_bin(1, 1, 3, lip=False, solid=True)
    plate = gridfinity_baseplate(1, 1)
    assert (foot & plate).volume < 1.0
    assert skadis_mount(40, 50).is_valid
    assert size("aa_battery").d == 14.5 and find_size("ikea")
    with pytest.raises(KeyError, match="did you mean"):
        size("aa")


def test_split_to_fit_with_pins():
    from build123d import SlotOverall, extrude

    from layercad import split_part, split_to_fit

    sign = extrude(SlotOverall(400, 60), 8, dir=(0, 0, 1))
    s = split_to_fit(sign, joint="pins")      # dovetails are the default (test_dovetails.py)
    assert len(s.pieces) == 2 and len(s.pins) == 2
    assert all(p.bounding_box().size.X <= 246 for p in s.pieces)  # P1S 256 - 10 margin
    # holes on both sides of the cut, each a bit bigger than its pin
    hole_vol = sign.volume - sum(p.volume for p in s.pieces)
    assert hole_vol > sum(p.volume for p in s.pins)
    small = Box(50, 50, 50)
    assert len(split_to_fit(small).pieces) == 1
    tall = Box(40, 40, 500, align=(Align.CENTER, Align.CENTER, Align.MIN))
    t = split_part(tall, "Z", at=[160, 320])
    assert len(t.pieces) == 3 and len(t.pins) == 4
    with pytest.raises(ValueError, match="doesn't go through"):
        split_part(tall, "Z", at=[900])


def test_rollup_door_and_track():
    """The roll-up door from the garage: fits its track, and warns when it would bend too far."""
    import math
    import warnings

    from layercad import Vector, rollup_door, rollup_strain, rollup_track, rollup_width

    assert rollup_strain(0.5, 3.0, 1.2, 20) == pytest.approx(0.0208, abs=1e-3)
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        door = rollup_door(rollup_width(25), 43)
        assert not w
        rollup_door(50, 40, web=1.0, radius=10)
        assert any("bends" in str(x.message) for x in w)
    bb = door.bounding_box()
    assert bb.size.X == pytest.approx(52.8) and bb.size.Y == pytest.approx(43)
    walls = Box(58, 100, 66, align=(Align.CENTER, Align.MIN, Align.MIN)) - Pos(0, 4, 2) * Box(
        50, 92, 70, align=(Align.CENTER, Align.MIN, Align.MIN))
    walls -= rollup_track(door_y=8.5, floor_z=2, bend_z=42, run_end_y=96, inner_half=25, open_top=66)
    for s in range(1, 100, 4):  # the groove is open all along the door's path
        if s <= 40:
            y, z = 8.5, 2 + s
        elif s - 40 <= math.pi * 10:
            a = math.pi - (s - 40) / 20
            y, z = 28.5 + 20 * math.cos(a), 42 + 20 * math.sin(a)
        else:
            y, z = 28.5 + (s - 40 - math.pi * 10), 62
        assert not walls.is_inside(Vector(25.9, y, z)), (s, y, z)
