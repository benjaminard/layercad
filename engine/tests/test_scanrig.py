"""The scan rig prints on any Bambu printer with no AMS and no supports, and fits together."""
import itertools

import numpy as np

import pytest

from layercad.api import Scene
from layercad.lib.scanrig import BLACK, RIG, WHITE, scan_rig, scan_rig_bodies


@pytest.fixture(scope="module")
def parts():
    return scan_rig()


def test_markers_are_unique_and_printable():
    ids = [m.id for m in RIG.markers]
    assert len(ids) == len(set(ids)) == 36
    assert {m.surface for m in RIG.markers} == {"floor", "back", "left"}


def test_every_piece_is_one_valid_solid_in_two_colours(parts):
    assert {p.color for p in parts} == {WHITE, BLACK}
    bad = [p.name for p in parts if not p.shape.is_valid or len(p.shape.solids()) != 1]
    assert not bad


def test_assembled_pieces_do_not_overlap(parts):
    bbs = [(p, p.shape.bounding_box()) for p in parts]
    hits = []
    for (a, ba), (b, bb) in itertools.combinations(bbs, 2):
        if (ba.max.X < bb.min.X or bb.max.X < ba.min.X or ba.max.Y < bb.min.Y
                or bb.max.Y < ba.min.Y or ba.max.Z < bb.min.Z or bb.max.Z < ba.min.Z):
            continue
        if (v := (a.shape & b.shape).volume) > 0.5:
            hits.append((a.name, b.name, round(v, 1)))
    assert not hits


@pytest.fixture(scope="module")
def printed():
    from layercad.scene.orient import as_printed

    return as_printed(Scene(*scan_rig_bodies(), one_color_per_plate=True))


def test_prints_without_supports(printed):
    from layercad.checks import run_checks
    from layercad.profiles import make_profile

    rep = run_checks(printed, make_profile())
    assert rep.verdict == "ok", rep.summary()


@pytest.mark.parametrize("printer", ["bambu_a1_mini", "bambu_p1s"])
def test_one_colour_per_plate_on_every_bambu_bed(printed, printer):
    """Single-colour plates, nothing off the bed or overlapping, and no plate wasted."""
    from layercad.export.threemf import _layout
    from layercad.profiles import make_profile

    prof = make_profile(printer)
    bx, by = prof.printer.build_volume[:2]
    colours: dict[int, set] = {}
    boxes: dict[int, list] = {}
    for o in _layout(printed, prof, "preview"):
        lo = o.offset[:2] + np.min([pt.mesh.bounds[0][:2] for pt in o.parts], axis=0)
        hi = o.offset[:2] + np.max([pt.mesh.bounds[1][:2] for pt in o.parts], axis=0)
        for blo, bhi, name in boxes.setdefault(o.plate, []):      # pieces never touch
            assert (lo >= bhi).any() or (hi <= blo).any(), (o.name, name)
        boxes[o.plate].append((lo, hi, o.name))
        colours.setdefault(o.plate, set()).update(pt.body.filament for pt in o.parts)
        ox, oy = o.offset[0] - o.plate_origin[0], o.offset[1] - o.plate_origin[1]
        for pt in o.parts:
            lo, hi = pt.mesh.bounds
            assert -0.01 <= lo[0] + ox and hi[0] + ox <= bx + 0.01, o.name
            assert -0.01 <= lo[1] + oy and hi[1] + oy <= by + 0.01, o.name
    assert all(len(f) == 1 for f in colours.values())
    assert len(colours) <= {"bambu_a1_mini": 30, "bambu_p1s": 12}[printer]
    # white plates first, then black
    order = [next(iter(colours[k])) for k in sorted(colours)]
    assert order == sorted(order)


def test_example_model_builds():
    from pathlib import Path

    from layercad.backends import evaluate

    r = evaluate(Path(__file__).parents[2] / "examples" / "scan_rig.py",
                 overrides={"clamp_width": 70})
    assert len(r.scene.bodies) == 111 and r.scene.one_color_per_plate
