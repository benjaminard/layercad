"""Every eval task is achievable: its reference solution scores 100%."""
from pathlib import Path

import pytest

from layercad.evals import load_task, score

EVALS = Path(__file__).parents[2] / "evals"
TASKS = sorted((EVALS / "tasks").glob("*.toml"))


@pytest.mark.parametrize("task", TASKS, ids=[t.stem for t in TASKS])
def test_reference_solution_scores_100(task, tmp_path):
    sol = EVALS / "solutions" / f"{task.stem}.py"
    assert sol.exists(), f"add a reference solution: {sol}"
    t = load_task(task)
    if t.get("files"):            # like the agent: the model sits beside imports/<files>
        import shutil

        (tmp_path / "imports").mkdir()
        for name in t["files"]:
            shutil.copy(EVALS / "fixtures" / name, tmp_path / "imports" / name)
        sol = Path(shutil.copy(sol, tmp_path / sol.name))
    r = score(t, sol)
    assert not r.failed, r.summary()


def test_scorer_catches_a_bad_model(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("from layercad import *\n\ndef model():\n"
                   "    return Pos(0, 0, 20) * Box(40, 40, 3) + Pos(18, 0, 10) * Box(4, 4, 20)\n")
    r = score(load_task(EVALS / "tasks" / "towel_hook.toml"), bad)
    failed = " | ".join(r.failed)
    assert r.score < 80
    assert "supports" in failed and "hole" in failed and "params" in failed


def _mesh(shape):
    from layercad import Body
    from layercad.scene import print_mesh

    return [print_mesh(Body(shape), "preview")]


def test_holds_measures_what_fits_inside():
    from layercad import Box, Cylinder, Pos
    from layercad.evalgeom import best_hold

    tray = Box(44, 34, 24) - Pos(0, 0, 2) * Box(40, 30, 20.01)
    tray = tray - Pos(0, 0, 7) * Box(40, 30, 20)
    assert best_hold(_mesh(tray), [40, 30, 20]) == 5        # floor and four walls
    assert best_hold(_mesh(tray), [30, 20, 40]) == 5        # whichever way round
    assert best_hold(_mesh(tray), [42, 30, 20]) == -1
    assert best_hold(_mesh(Box(44, 34, 24)), [10, 10, 10]) == -1     # a solid block
    ell = Box(50, 50, 50) - Pos(5, 0, 5) * Box(50, 60, 50)
    assert 0 <= best_hold(_mesh(ell), [30, 30, 30]) < 5     # open on most sides
    cup = Cylinder(15, 40) - Pos(0, 0, 3) * Cylinder(10, 40)
    assert best_hold(_mesh(cup), [20, 36], round_=True) == 5
    assert best_hold(_mesh(cup), [21, 36], round_=True) == -1
    assert best_hold(_mesh(cup), [20, 20, 30]) == -1        # a square block doesn't


def test_hole_spacing_and_lean():
    from layercad import Box, Cylinder, Pos, Rot
    from layercad.evalgeom import face_angles, holes, spacings

    plate = Box(80, 80, 4)
    for x, y in ((-29, -24.5), (29, -24.5), (-29, 24.5), (29, 24.5)):
        plate -= Pos(x, y, 0) * Cylinder(1.4, 10)
    ds = spacings(holes(Rot(20, 30, 0) * plate))
    assert len(holes(plate)) == 4
    assert [round(d, 1) for d in ds] == [49, 49, 58, 58, 75.9, 75.9]
    lean = Box(80, 60, 5) + Rot(65, 0, 0) * Box(80, 60, 5)
    assert 65.0 in face_angles(lean, 1000)


def test_mesh_holes_finds_round_holes_in_an_stl():
    """Remixed STLs have no B-rep faces: holes are found by slicing the mesh."""
    from layercad import Body, Box, Cylinder, Pos, Rot
    from layercad.evalgeom import mesh_holes, spacings
    from layercad.scene import print_mesh

    part = Box(60, 40, 10) - Pos(-15, 0, 0) * Cylinder(2.2, 20) - Pos(15, 0, 0) * Cylinder(2.2, 20)
    part -= Pos(0, 0, 0) * Rot(0, 90, 0) * Cylinder(1.7, 80)        # one along X
    part -= Pos(0, 12, 0) * Box(10, 6, 20)                          # a square hole: not round
    found = mesh_holes(print_mesh(Body(part), "export"))
    assert sorted(round(h.d, 1) for h in found) == [3.4, 4.4, 4.4]
    assert [round(d, 1) for d in spacings(found)] == [30.0]


def test_scoring_in_the_sandbox_matches(tmp_path):
    """`layercad eval` and evals/run_agent.py score the AI's model in a sandboxed process."""
    import shutil

    from layercad.evals import score_sandboxed

    sol = Path(shutil.copy(EVALS / "solutions" / "battery_bin.py", tmp_path / "battery_bin.py"))
    r = score_sandboxed(load_task(EVALS / "tasks" / "battery_bin.toml"), sol)
    assert r.score == 100 and not r.failed, r.summary()
