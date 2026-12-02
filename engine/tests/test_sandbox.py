"""Model code can shape things and read files, nothing else; sliders must not break models."""
import pytest

from layercad.backends import ModelError, evaluate
from layercad.engine import Engine, ModelRef


def run(tmp_path, body):
    f = tmp_path / "m.py"
    f.write_text("from layercad import *\n\ndef model():\n" +
                 "".join(f"    {line}\n" for line in body.splitlines()) + "    return Box(9, 9, 9)\n")
    return evaluate(f)


@pytest.mark.parametrize("body,why", [
    ("import urllib.request\nurllib.request.urlopen('http://127.0.0.1:9')", "network"),
    ("import socket\nsocket.create_connection(('127.0.0.1', 9))", "network"),
    ("import subprocess\nsubprocess.run(['true'])", "other programs"),
    ("import os\nos.system('true')", "other programs"),
    ("import pathlib\npathlib.Path.home().joinpath('layercad-x.txt').write_text('x')", "write files"),
    ("import os\nos.remove(os.path.expanduser('~/layercad-x.txt'))", "change files"),
    ("import shutil, os\nshutil.rmtree(os.path.expanduser('~/layercad-none'))", "change files"),
])
def test_models_cannot_reach_out(tmp_path, body, why):
    with pytest.raises(ModelError, match=why):
        run(tmp_path, body)


def test_models_can_read_files_and_the_rules_end_with_the_model(tmp_path, monkeypatch):
    (tmp_path / "data.txt").write_text("7")
    run(tmp_path, "import pathlib\nassert (pathlib.Path(__file__).parent / 'data.txt').read_text() == '7'")
    import subprocess
    assert subprocess.run(["true"]).returncode == 0


def test_sweep_finds_the_settings_that_break(tmp_path):
    f = tmp_path / "m.py"
    f.write_text("from layercad import *\n"
                 "params = Params(r=Param(2, min=1, max=9), wall=Param(2, min=0.2, max=4),\n"
                 "                kind=Param('a', options=['a', 'b']))\n\n"
                 "def model(p):\n"
                 "    b = Box(12, 12, 10) if p.kind == 'a' else Box(14, 12, 10)\n"
                 "    b = fillet(b.edges().filter_by(Axis.Z), p.r)\n"
                 "    return b + Pos(0, 0, 9.9) * Box(p.wall, 8, 10)\n")
    r = Engine().sweep(ModelRef.from_dict({"path": str(f)}))
    got = {tuple(b["params"].items()): b["kind"] for b in r["broken"]}
    assert got[(("r", 9),)] == "build" and got[(("wall", 0.2),)] == "print"
    assert (("r", 1),) not in got and (("kind", "b"),) not in got
    assert "r=9: does not build" in r["summary"]
