"""Split parts join with sliding dovetails: locked sideways, free to slide in from the top,
printable without supports, and never bigger than the bed."""
import pytest
from build123d import Align, Box, Pos

from layercad.checks import run_checks
from layercad.api import Body, Scene
from layercad.lib.split import split, split_to_fit
from layercad.profiles import make_profile

BOTTOM = (Align.MIN, Align.CENTER, Align.MIN)


def _overlap(a, b, dx=0.0, dy=0.0, dz=0.0) -> float:
    try:
        return (Pos(dx, dy, dz) * b & a).volume
    except Exception:
        return 0.0


def test_dovetail_locks_sideways_and_slides_vertically():
    bar = Box(300, 60, 20, align=BOTTOM)
    s = split(bar, "X", 150)
    a, b = s.pieces
    assert not s.pins and a.is_valid and b.is_valid
    assert len(a.solids()) == 1 and len(b.solids()) == 1
    assert _overlap(a, b) < 0.01                  # fits as modelled (snug clearance)
    assert _overlap(a, b, dx=1) > 10              # can't pull apart
    assert _overlap(a, b, dy=1) > 10              # lines itself up
    assert _overlap(a, b, dz=5) < 0.01            # slides in from the top
    assert bar.volume - (a.volume + b.volume) < 0.01 * bar.volume   # only the clearance lost


def test_dovetail_pieces_print_without_supports():
    a, b = split(Box(300, 60, 20, align=BOTTOM), "X", 150).pieces
    rep = run_checks(Scene(Body(a, name="a", group="a"), Body(b, name="b", group="b")),
                     make_profile())
    assert not rep.supports["needed"]
    assert rep.verdict != "errors"


def test_cuts_across_z_and_narrow_faces_use_pins():
    tower = Box(40, 40, 300, align=BOTTOM)
    assert split(tower, "Z", 150).pins                            # across Z: pins
    rod = Box(300, 10, 10, align=BOTTOM)
    assert split(rod, "X", 150).pins                              # too narrow: pins
    with pytest.raises(ValueError, match="vertical cut"):
        split(tower, "Z", 150, joint="dovetail")


def test_split_to_fit_leaves_room_for_the_tongue():
    long = Box(480, 60, 15, align=BOTTOM)
    s = split_to_fit(long)                         # P1S: 256 mm bed, 10 mm margin
    for p in s.pieces:
        assert p.bounding_box().size.X <= 246
