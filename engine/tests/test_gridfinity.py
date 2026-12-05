"""Gridfinity to the spec (gridfinity-rebuilt-openscad): bins seat in baseplates, stack,
hold magnets, and drawer layouts fill the drawer with pieces that fit the printer."""
import pytest
from build123d import Pos

from layercad.lib.gridfinity import (BASE_H, LIP_H, LIP_TOP_FLAT, PITCH, PLATE_H,
                                      gridfinity_baseplate, gridfinity_bin, gridfinity_drawer)


def _overlap(a, b) -> float:
    try:
        return (a & b).volume
    except Exception:
        return 0.0


@pytest.fixture(scope="module")
def plain():
    return gridfinity_bin(1, 1, 3)


def test_sizes_follow_the_spec(plain):
    bb = plain.bounding_box()
    assert (bb.size.X, bb.size.Y) == pytest.approx((41.5, 41.5), abs=0.01)
    assert bb.size.Z == pytest.approx(3 * 7 + LIP_H - LIP_TOP_FLAT, abs=0.01)
    big = gridfinity_bin(3, 2, 6).bounding_box()
    assert (big.size.X, big.size.Y) == pytest.approx((3 * 42 - 0.5, 2 * 42 - 0.5), abs=0.01)
    plate = gridfinity_baseplate(3, 2).bounding_box()
    assert (plate.size.X, plate.size.Y, plate.size.Z) == pytest.approx((126, 84, PLATE_H), abs=0.01)


def test_a_bin_seats_in_the_baseplate_and_is_held_in_place(plain):
    plate = gridfinity_baseplate(1, 1)
    foot = gridfinity_bin(1, 1, 3, solid=True, lip=False)
    assert _overlap(plate, foot) < 0.05                          # drops in
    assert _overlap(plate, Pos(0, 0, -0.2) * foot) > 1           # rests on the chamfer
    assert _overlap(plate, Pos(0.6, 0, 0) * foot) > 1            # can't slide sideways


def test_magnet_plate_lifts_the_bin_by_its_floor():
    plate = gridfinity_baseplate(1, 1, magnets="press")
    foot = gridfinity_bin(1, 1, 3, solid=True, lip=False)
    floor = plate.bounding_box().size.Z - PLATE_H
    assert _overlap(plate, Pos(0, 0, floor) * foot) < 0.05
    assert _overlap(plate, Pos(0, 0, floor - 0.2) * foot) > 1


def test_bins_stack_on_the_lip():
    lower = gridfinity_bin(1, 1, 3)
    upper = gridfinity_bin(1, 1, 3, solid=True, lip=False)
    z = 3 * 7 - 0.35                       # the foot's chamfer meets the lip's inner tip
    assert _overlap(lower, Pos(0, 0, z) * upper) < 0.05
    assert _overlap(lower, Pos(0, 0, z - 0.3) * upper) > 0.5
    assert _overlap(lower, Pos(0.8, 0, z) * upper) > 0.5        # located sideways


def test_options_make_valid_single_solids():
    b = gridfinity_bin(2, 1, 6, magnets="press", screws=True, dividers=1, dividers_y=1,
                       label="left", scoop=True)
    assert b.is_valid and len(b.solids()) == 1
    assert b.volume > gridfinity_bin(2, 1, 6).volume              # tab, scoop, dividers added
    assert gridfinity_bin(1, 1, 3, magnets=True).volume < gridfinity_bin(1, 1, 3).volume


def test_drawer_fills_the_drawer_with_pieces_that_fit_the_bed():
    d = gridfinity_drawer(380, 505)
    assert d.cells == (9, 11)
    # whole cells plus border = the drawer minus 1 mm clearance all round
    assert 9 * PITCH + d.border[0] + d.border[1] == pytest.approx(378)
    assert 11 * PITCH + d.border[2] + d.border[3] == pytest.approx(503)
    for p in d.pieces:
        bb = p.bounding_box()
        assert bb.size.X <= 246 and bb.size.Y <= 246
    total = sum(p.bounding_box().size.X * p.bounding_box().size.Y for p in d.pieces)
    assert total == pytest.approx(378 * 503, rel=0.002)
    sizes = [p.bounding_box().size.Y for p in d.pieces]
    assert max(sizes) - min(sizes) < 45                          # even, no thin strip
    with pytest.raises(ValueError, match="smaller than one"):
        gridfinity_drawer(40, 300)


def test_bins_print_without_supports():
    from layercad.api import Body, Scene
    from layercad.checks import run_checks
    from layercad.profiles import make_profile

    for part in (gridfinity_bin(2, 1, 6, label="left", scoop=True, dividers=1),
                 gridfinity_baseplate(2, 2, magnets="press")):
        rep = run_checks(Scene(Body(part, name="p")), make_profile())
        assert not rep.supports["needed"], rep.summary()
        assert rep.verdict != "errors", rep.summary()
