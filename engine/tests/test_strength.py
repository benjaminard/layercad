"""The stress simulation agrees with beam theory, and knows printed parts aren't solid."""
import numpy as np
import pytest

from layercad import Align, Body, Box, Load, Pos, face
from layercad.engine import Engine, ModelRef
from layercad.profiles import make_profile
from layercad.strength import analyse

P = make_profile(material="pla")
UP = np.array([0.0, 0.0, 1.0])
SOLID = {"walls": 50, "infill": 100}


def beam(length, b, h, kg, settings=SOLID, up=UP, **kw):
    """A cantilever: (result, theory's tip movement, theory's safety factor along the layers)."""
    p = Box(length, b, h, align=(Align.MIN, Align.CENTER, Align.CENTER))
    r = analyse(Body(p, name="beam", fixed=face(p, "-X"), loads=[Load(face(p, "+X"), kg=kg)]),
                P, settings, up, **kw)
    f, i = kg * 9.81, b * h ** 3 / 12
    return (r, f * length ** 3 / (3 * P.material.modulus_mpa * i),
            P.material.strength_mpa / (f * length * h / 2 / i))


@pytest.mark.parametrize("size,kg", [((80, 10, 10), 2), ((120, 20, 4), 1), ((200, 8, 8), 1)])
def test_matches_beam_theory(size, kg):
    r, moves, factor = beam(*size, kg)
    assert r.moves_mm == pytest.approx(moves, rel=0.05)
    assert r.factor == pytest.approx(factor, rel=0.1)
    assert r.at[0] < 0.1 * size[0]                      # it breaks at the wall
    assert not r.across_layers


def test_coarse_blocks_do_not_lock_up():
    r, moves, _ = beam(120, 20, 4, 1, limit=3000)       # only a few blocks through the thickness
    assert r.moves_mm == pytest.approx(moves, rel=0.08)


def test_layers_pulled_apart_are_weaker():
    r, _, factor = beam(80, 10, 10, 2, up=np.array([1.0, 0, 0]))
    assert r.across_layers
    ratio = P.material.strength_z_mpa / P.material.strength_mpa
    assert r.factor == pytest.approx(factor * ratio, rel=0.1)


def test_infill_is_weaker_than_solid():
    """Two walls and 15% infill behave like the hollow box they mostly are."""
    r, moves, _ = beam(80, 10, 10, 2, {"walls": 2, "infill": 15})
    t = 2 * P.line_width
    hollow = moves * 1e4 / (1e4 - (10 - 2 * t) ** 4)
    assert r.moves_mm == pytest.approx(hollow, rel=0.1)


def test_mistakes_are_explained():
    p = Box(40, 10, 10)
    load = [Load(face(p, "+X"), kg=1)]
    with pytest.raises(ValueError, match="how 'b' is held"):
        analyse(Body(p, name="b", loads=load), P, SOLID, UP)
    with pytest.raises(ValueError, match="isn't on 'b' any more"):
        analyse(Body(Pos(0, 50, 0) * p, name="b", fixed=face(p, "-X"), loads=load), P, SOLID, UP)
    two = p + Pos(60, 0, 0) * p
    with pytest.raises(ValueError, match="isn't connected"):
        analyse(Body(two, name="b", fixed=face(two, "-X", "outermost"),
                     loads=[Load(face(two, "+X", "outermost"), kg=1)]), P, SOLID, UP)
    with pytest.raises(ValueError, match="stretches"):
        analyse(Body(p, name="b", fixed=face(p, "-X"), loads=load), make_profile(material="tpu"),
                SOLID, UP)
    with pytest.raises(ValueError, match="kg= or newtons="):
        Load(face(p, "+X"))


def test_hook_example_through_the_engine():
    from pathlib import Path

    hook = Path(__file__).parents[2] / "examples/load_hook.py"
    e = Engine()

    def run(**params):
        return e.strength(ModelRef.from_dict({"path": str(hook), "params": params}), picture=True)

    r = run()["bodies"][0]
    assert r["verdict"] == "strong" and 20 < r["breaks_kg"] < 60 and r["png_base64"]
    assert r["at"][1] < 20                              # the inside corner, not the tip
    thin = run(thickness=4)["bodies"][0]
    assert thin["breaks_kg"] < 0.5 * r["breaks_kg"]
    weak = run(thickness=4, kg=8)["bodies"][0]          # too weak: it says what would help
    assert weak["factor"] < 2 and any("walls" in o["what"] for o in weak["options"])
    assert "Without changing the shape" in weak["summary"]
    with pytest.raises(ValueError, match="doesn't say what it has to hold"):
        e.strength(ModelRef.from_dict({"path": str(hook.parent / "bracket.py")}))
