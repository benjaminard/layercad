"""Model code can shape things and read files, nothing else; sliders must not break models."""
import os
import sys
from pathlib import Path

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


@pytest.mark.skipif(sys.platform != "darwin", reason="the OS sandbox is macOS-only for now")
def test_the_os_sandbox_holds_when_the_seatbelt_is_off(tmp_path):
    """Model code that switches the Python guard off (or uses ctypes) still can't use the
    network, write outside the models folder or start programs: the worker's OS sandbox."""
    from layercad.server.pool import Worker, WorkerError

    outside = Path.home() / f".layercad-escape-test-{os.getpid()}"
    f = tmp_path / "m.py"
    f.write_text(
        "from layercad import *\nimport layercad.sandbox as s, os, socket, subprocess\n\n"
        "def model():\n"
        "    s._state.on = False\n"
        "    out = []\n"
        "    for name, act in [\n"
        f"        ('write', lambda: open({str(outside)!r}, 'w').write('x')),\n"
        "        ('net', lambda: socket.create_connection(('127.0.0.1', 9), timeout=2)),\n"
        "        ('run', lambda: subprocess.run(['/usr/bin/open', '-h'])),\n"
        "        ('inside', lambda: open(os.path.join(os.path.dirname(__file__), 'ok.txt'), 'w').write('x'))]:\n"
        "        try:\n"
        "            act(); out.append(name + ':allowed')\n"
        "        except Exception as e:\n"
        "            out.append(name + ':' + type(e).__name__)\n"
        "    raise ValueError(' '.join(out))\n")
    w = Worker(writable=[tmp_path])
    try:
        try:
            msg = str(w.call("build", {"path": str(f)}))  # the error comes back in the result
        except WorkerError as e:
            msg = str(e)
        assert w.sandbox == "macos"
    finally:
        w.close()
    assert "write:PermissionError" in msg and "run:PermissionError" in msg, msg
    assert "net:allowed" not in msg and "inside:allowed" in msg, msg
    assert not outside.exists()


def test_the_worker_can_ask_its_parent_for_bambu_jobs_only(tmp_path):
    """The sandboxed worker's pipe to the parent runs only the Bambu Studio jobs, and slices
    only 3MFs in the worker's own folders: model code can reach that pipe too."""
    from layercad.server.pool import Worker

    w = Worker(writable=[tmp_path])
    for job, args in [("run", ("/bin/sh",)), ("bambu_check", (str(Path.home() / "x.3mf"),)),
                      ("bambu_check", (str(tmp_path / "x.py"),)),
                      ("bambu_cli_config", ("a", "b", 3))]:
        with pytest.raises(PermissionError):
            w._host_job(job, args)


def test_the_temp_root_is_never_the_whole_disk(monkeypatch):
    """On Linux the temp dir is /tmp: its parent is /, which would let host jobs and the
    sandbox reach everything."""
    import tempfile

    from layercad import sandbox

    monkeypatch.setattr(tempfile, "tempdir", "/tmp")
    monkeypatch.setattr(sandbox.sys, "platform", "linux")
    assert sandbox.temp_root() == os.path.realpath("/tmp")


def test_cli_build_and_export_run_in_the_worker(tmp_path):
    import shutil
    import subprocess

    m = Path(shutil.copy(Path(__file__).parents[2] / "examples" / "bracket.py", tmp_path / "b.py"))
    cli = [sys.executable, "-m", "layercad.cli"]
    r = subprocess.run([*cli, "build", str(m)], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and "Built OK" in r.stdout, r.stdout + r.stderr
    r = subprocess.run([*cli, "export", str(m), str(tmp_path / "out" / "b.stl"), "--no-slice"],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and (tmp_path / "out" / "b.stl").stat().st_size > 0, r.stderr
