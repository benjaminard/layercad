"""Gears mesh, flexi links move but stay captive, lids fit: measured, not assumed."""
import math

import pytest

from layercad import (Body, Box, Part, Pos, Rot, Scene, SlotOverall, articulate, ball_joint,
                      enclosure, extrude, face, fit, gear, gear_distance, gear_pair, living_hinge,
                      living_hinge_length, on, planetary, port, rack, standoffs, top, vents)
from layercad.checks import _manifold, assembly_collisions, run_checks
from layercad.evalgeom import best_hold, holes, spacings
from layercad.profiles import make_profile, use_profile
from layercad.scene import print_mesh

P = make_profile()


def solid(s):
    return _manifold(print_mesh(Body(Part(s.wrapped)), "export"))


def overlap(a, b) -> float:
    return (solid(a) ^ solid(b)).volume()


def problems(scene) -> list[str]:
    return [f"{f.check}: {f.message}" for f in run_checks(scene, P).findings
            if f.severity != "info"]


@pytest.mark.parametrize("a,b,m", [(20, 40, 1.5), (12, 30, 1.0), (15, 16, 2.0)])
def test_gears_turn_together_with_a_constant_gap(a, b, m):
    A, B = gear_pair(a, b, m, 6, bore=4)
    d = gear_distance(a, b, m)
    for turn in (0, 2, 180 / a):
        A2 = Rot(0, 0, turn) * A
        B2 = Pos(d, 0, 0) * Rot(0, 0, -turn * a / b) * Pos(-d, 0, 0) * B
        assert A2.distance_to(B2) == pytest.approx(fit("sliding"), abs=0.03)
    assert spacings([h for g in (A, B) for h in holes(g)]) == [pytest.approx(d, abs=0.01)]


def test_herringbone_gears_mesh_and_cannot_slide_apart():
    A, B = gear_pair(16, 24, 1.5, 10, helix=25, at=90)
    assert A.is_valid and B.is_valid and A.distance_to(B) > 0.1
    assert overlap(Pos(0, 0, 2) * A, B) > 1


def test_rack_rolls_with_its_gear():
    r, g = rack(8, 1.5, 6), Pos(0, 15, 0) * Rot(0, 0, -90) * gear(20, 1.5, 6)
    assert r.distance_to(g) == pytest.approx(fit("sliding"), abs=0.03)
    rolled = Pos(math.radians(7) * 15, 15, 0) * Rot(0, 0, -97) * gear(20, 1.5, 6)
    assert r.distance_to(rolled) == pytest.approx(fit("sliding"), abs=0.03)


def test_planetary_set_prints_free_and_holds_together():
    sun, planets, ring = planetary(12, 12, 4, thickness=8)
    assert len(planets.solids()) == 4
    assert sun.distance_to(planets) > 0.8 * fit("print_in_place")
    assert planets.distance_to(ring) > 0.8 * fit("print_in_place")
    up = Pos(0, 0, 2)
    assert overlap(up * sun, planets) > 1 and overlap(up * planets, ring) > 1
    assert problems(Scene(Body(sun, name="s"), Body(planets, name="p"), Body(ring, name="r"))) == []


def test_gear_mistakes_are_explained():
    with pytest.raises(ValueError, match="evenly.*use \\[2, 3, 4\\]"):
        planetary(12, 12, 5)
    with pytest.raises(ValueError, match="fall out"):
        planetary(helix=0)
    with pytest.raises(ValueError, match="no material"):
        gear(10, 1, 5, bore=8)
    with pytest.warns(UserWarning, match="too fine"):
        gear(20, 0.5, 5)


@pytest.mark.parametrize("width,height,angle", [(24, 9, 30), (24, 9, 45), (14, 5, 30), (30, 16, 30)])
def test_flexi_links_bend_but_stay_captive(width, height, angle):
    bar = extrude(SlotOverall(100, width), height, dir=(0, 0, 1))
    chain = articulate(bar, at=[-20, 20], axis="X", angle=angle)
    links = sorted(chain.solids(), key=lambda s: s.center().X)
    assert len(links) == 3 and problems(Scene(Body(chain, name="chain"))) == []
    a, b = links[:2]

    def bent(deg):
        return Pos(-20, 0, 0) * Rot(0, 0, deg) * Pos(20, 0, 0) * a

    for deg in (0.48 * angle, -0.48 * angle):
        assert overlap(bent(deg), b) < 0.01
    assert overlap(bent(0.8 * angle), b) > 0.1            # it stops
    assert overlap(Pos(0, 0, 1) * a, b) > 0.5             # can't be lifted out,
    assert overlap(Pos(0, 0, -1) * a, b) > 0.5
    assert overlap(Pos(-2, 0, 0) * a, b) > 0.2            # or pulled out


def test_articulate_says_why_it_cannot():
    with pytest.raises(ValueError, match="too narrow"):
        articulate(Box(60, 6, 8), at=0, axis="X")
    with pytest.raises(ValueError, match="4 mm"):
        articulate(Box(60, 30, 2), at=0, axis="X")
    with pytest.raises(ValueError, match="nothing to cut"):
        articulate(Box(60, 30, 8), at=80, axis="X")


def test_ball_clicks_in_and_swivels():
    ball, cup = ball_joint(12)
    assert problems(Scene(Body(ball, name="b"))) == [] and problems(Scene(Body(cup, name="c"))) == []
    # the ball's centre, from its widest point, and the socket's, from the same construction
    cz = 0.6 * 6 + 2 + 6 * math.cos(math.asin(0.5))
    sc = 2 + (6 + fit("snug")) * 0.94

    def seated(lean=0.0, lift=0.0):
        return Pos(0, 0, sc + lift) * Rot(180 + lean, 0, 0) * Pos(0, 0, -cz) * ball

    assert overlap(seated(), cup) < 0.01
    assert overlap(seated(lean=29), cup) < 0.01
    assert overlap(seated(lift=1.5), cup) > 0.5           # the lip holds it


def test_living_hinge_length_follows_the_material():
    h = living_hinge(40, angle=90)
    assert h.is_valid and problems(Scene(Body(h, name="h"))) == []
    pla = living_hinge_length(90)
    use_profile(make_profile(material="tpu"))
    try:
        assert living_hinge_length(90) < pla / 3
    finally:
        use_profile(P)


@pytest.mark.parametrize("kw", [{"lid": "snap"}, {"lid": "screws"},
                                {"lid": "screws", "inserts": True}])
def test_enclosure_fits_its_contents_and_its_lid(kw):
    case = enclosure(87, 58, 22, **kw)
    case.box += case.floor * standoffs("raspberry_pi_4")
    case.box -= on(face(case.box, "+Y")) * port(40, 9)
    case.lid -= on(top(case.lid)) * vents(50, 30)
    scene = Scene(*case.bodies())
    assert len(case.box.solids()) == len(case.lid.solids()) == 1
    assert assembly_collisions(scene) == []
    assert best_hold([print_mesh(scene.bodies[0], "preview")], [87, 58, 17]) == 5
    assert {58, 49} <= {round(d) for d in spacings(holes(case.box))}
    if kw["lid"] == "snap":         # the ridge is caught under the box wall's groove
        assert overlap(Pos(0, 0, 0.8) * case.lid, case.box) > 1


def test_enclosure_mistakes_are_explained():
    with pytest.raises(ValueError, match="snap.*screws"):
        enclosure(50, 40, 20, lid="glue")
    with pytest.raises(ValueError, match="no mounting holes"):
        standoffs("aa_battery")


def test_keyhole_takes_the_head_then_holds_it():
    from layercad import Align, Cylinder, keyhole

    plate = Box(40, 12, 60) - on(face(Box(40, 12, 60), "-Y")) * keyhole("M4", slot=10)
    assert plate.is_valid and problems(Scene(Body(plate, name="p"))) == []
    # an M4 screw sticking out of the wall, its head inside the plate
    screw = Cylinder(2, 20, align=(Align.CENTER, Align.CENTER, Align.MIN)) + \
        Cylinder(3.5, 4, align=(Align.CENTER, Align.CENTER, Align.MIN))

    def at(up, back=0.0):
        return Pos(0, -6 + 2 + 4.1 + 2.0 + back, up) * Rot(90, 0, 0) * screw

    assert overlap(at(0), plate) < 0.01 and overlap(at(0, back=-9), plate) < 0.01    # in and out
    assert overlap(at(10), plate) < 0.01                                             # slid up
    assert overlap(at(10, back=-4), plate) > 2                                       # held there


def test_french_cleat_hooks_and_lifts_off():
    from layercad import french_cleat

    wall, hung = french_cleat(100)
    assert wall.distance_to(hung) == pytest.approx(fit("loose"), abs=0.02)
    assert overlap(wall, Pos(0, 3, 0) * hung) > 100        # can't be pulled off the wall
    assert overlap(wall, Pos(0, 0, 20) * hung) < 0.01      # lifts off
    assert len(holes(wall)) == 2


def test_honeycomb_leaves_whole_walls_and_stays_inside():
    from layercad import honeycomb, knurl

    tool = honeycomb(80, 50, cell=8, wall=1.6)
    cells = tool.solids()
    assert min(a.distance_to(b) for i, a in enumerate(cells[:6]) for b in cells[i + 1:]) == \
        pytest.approx(1.6, abs=0.01)
    size = tool.bounding_box().size
    assert size.X <= 80 and size.Y <= 50
    wall = Box(90, 4, 60) - on(face(Box(90, 4, 60), "-Y")) * tool
    assert problems(Scene(Body(wall, name="w"))) == []      # corner up: no supports
    grip = knurl(30, 12)
    assert grip.is_valid and problems(Scene(Body(grip, name="g"))) == []


# Settings that broke these when they were tried with a few hundred random ones.
@pytest.mark.parametrize("kw", [
    dict(length=43.1, width=110.1, height=34.9, wall=2.1, lid="screws", radius=12, screw="M3"),
    dict(length=135.9, width=64.7, height=39.4, wall=1.6, lid="screws", radius=11.2, screw="M4"),
    dict(length=146.3, width=41.1, height=15.5, wall=2.0, lid="snap", radius=11.3),
    dict(length=40, width=30, height=20, lid="snap", radius=0.2)])
def test_enclosures_with_any_corner_radius(kw):
    from layercad.scene.orient import as_printed

    case = enclosure(**kw)
    scene = Scene(*case.bodies())
    assert problems(as_printed(scene)) == [] and assembly_collisions(scene) == []
    inside = [kw["length"], kw["width"], kw["height"] - (5 if kw["lid"] == "snap" else 0)]
    assert best_hold([print_mesh(scene.bodies[0], "preview")], inside) == 5


def test_big_keyholes_and_small_planets_print_clean():
    from layercad import keyhole

    block = Box(50, 20, 60) - on(face(Box(50, 20, 60), "-Y")) * keyhole("M6")
    assert problems(Scene(Body(block, name="b"))) == []
    sun, planets, ring = planetary(14, 8, 4, 1.7, 8)
    assert problems(Scene(Body(sun, name="s"), Body(planets, name="p"), Body(ring, name="r"))) == []
