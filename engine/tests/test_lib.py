"""Threads, joints and fits: printed parts must actually go together."""
import pytest
from printwright import (Align, Body, Box, Pos, Scene, fit, hole, on, peg, pin_hinge,
                         snap_hook, tap, threaded_rod, top)
from printwright.checks import run_checks
from printwright.profiles import make_profile

P = make_profile()


def test_bolt_threads_into_nut_without_overlap():
    rod = threaded_rod("M8", 12)
    nut = Box(14, 14, 8, align=(Align.CENTER, Align.CENTER, Align.MIN))
    nut = Pos(0, 0, 2) * tap(nut, on(top(nut)), "M8", depth=8)
    assert rod.is_valid and nut.is_valid
    overlap = (rod & nut).volume
    assert overlap < 1.0, f"printed bolt and nut overlap by {overlap:.2f} mm^3"
    assert rod.distance_to(nut) == pytest.approx(0, abs=0.5)  # but they're close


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
