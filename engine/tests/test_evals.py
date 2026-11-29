"""Every eval task is achievable: its reference solution scores 100%."""
from pathlib import Path

import pytest

from layercad.evals import load_task, score

EVALS = Path(__file__).parents[2] / "evals"
TASKS = sorted((EVALS / "tasks").glob("*.toml"))


@pytest.mark.parametrize("task", TASKS, ids=[t.stem for t in TASKS])
def test_reference_solution_scores_100(task):
    sol = EVALS / "solutions" / f"{task.stem}.py"
    assert sol.exists(), f"add a reference solution: {sol}"
    r = score(load_task(task), sol)
    assert not r.failed, r.summary()


def test_scorer_catches_a_bad_model(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("from layercad import *\n\ndef model():\n"
                   "    return Pos(0, 0, 20) * Box(40, 40, 3) + Pos(18, 0, 10) * Box(4, 4, 20)\n")
    r = score(load_task(EVALS / "tasks" / "towel_hook.toml"), bad)
    failed = " | ".join(r.failed)
    assert r.score < 80
    assert "supports" in failed and "hole" in failed and "params" in failed
