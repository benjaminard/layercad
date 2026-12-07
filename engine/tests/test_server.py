"""Engine server: token required, writes confined to the workspace, live file events."""
import shutil
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from layercad.server.app import create_app

EX = Path(__file__).parents[2] / "examples"


@pytest.fixture()
def client(tmp_path):
    shutil.copy(EX / "bracket.py", tmp_path / "bracket.py")
    app, hub = create_app(tmp_path, token="t0k")
    with TestClient(app, base_url="http://127.0.0.1") as c:
        yield c, hub, tmp_path


def rpc(ws, mid, method, **params):
    ws.send_json({"id": mid, "method": method, "params": params})
    while True:
        msg = ws.receive_json()
        if msg.get("id") == mid:
            return msg


def test_rejects_missing_token(client):
    c, _, _ = client
    with pytest.raises(Exception):
        with c.websocket_connect("ws://127.0.0.1/ws?token=wrong") as ws:
            ws.receive_json()


def test_build_render_and_confinement(client):
    c, hub, ws_dir = client
    with c.websocket_connect("ws://127.0.0.1/ws?token=t0k") as ws:
        assert rpc(ws, 1, "list_models")["result"] == ["bracket.py"]
        r = rpc(ws, 2, "build", model={"path": "bracket.py", "params": {"width": 40}})["result"]
        assert r["ok"] and r["bodies"][0]["size_mm"][1] == 40
        png = rpc(ws, 3, "render", model={"path": "bracket.py"})["result"]["png_base64"]
        assert len(png) > 1000
        bad = rpc(ws, 4, "write_model", path="/tmp/evil.py", code="x=1")
        assert "error" in bad and "inside" in bad["error"]["message"]
        w = rpc(ws, 5, "write_model", path="new.py",
                code="from layercad import *\ndef model():\n    return Box(10,10,10)\n")
        assert w["result"]["path"].endswith("new.py")
        assert (ws_dir / "new.py").exists()
        # models by name, exports default to exports/
        assert rpc(ws, 6, "build", model={"path": "new"})["result"]["ok"]
        ex = rpc(ws, 7, "export", model={"path": "new"})["result"]
        assert ex["exported"].endswith("exports/new.3mf")
        missing = rpc(ws, 8, "build", model={"path": "nope"})
        assert "no model 'nope'" in missing["error"]["message"]
    hub.worker.close()


def test_history_undo_and_outside_edits(client):
    import time

    c, hub, ws_dir = client
    v1 = "from layercad import *\n\ndef model():\n    return Box(10, 10, 10)\n"
    v2 = v1.replace("10, 10, 10", "20, 10, 10")
    with c.websocket_connect("ws://127.0.0.1/ws?token=t0k") as ws:
        rpc(ws, 1, "write_model", path="h.py", code=v1)
        rpc(ws, 2, "write_model", path="h.py", code=v2)
        vers = rpc(ws, 3, "history", path="h")["result"]["versions"]
        assert len(vers) == 1 and vers[0]["by"].startswith("you")
        assert rpc(ws, 4, "history_read", path="h", version=vers[0]["id"])["result"]["code"] == v1
        rpc(ws, 5, "restore", path="h", version=vers[0]["id"])
        assert (ws_dir / "h.py").read_text() == v1
        assert len(rpc(ws, 6, "history", path="h")["result"]["versions"]) == 2  # undoable
        # an edit made outside LayerCAD (e.g. by Claude Code) is versioned too
        rpc(ws, 7, "build", model={"path": "h"})
        (ws_dir / "h.py").write_text(v2)
        time.sleep(1.2)
        vers = rpc(ws, 8, "history", path="h")["result"]["versions"]
        assert len(vers) == 3 and "outside" in vers[0]["by"]
    hub.worker.close()


def test_import_file_creates_remix_model(client):
    import base64

    import trimesh

    c, hub, ws_dir = client
    data = trimesh.creation.box((20, 20, 5)).export(file_type="stl")
    with c.websocket_connect("ws://127.0.0.1/ws?token=t0k") as ws:
        r = rpc(ws, 1, "import_file", filename="My Part.stl",
                data_base64=base64.b64encode(data).decode())["result"]
        assert r["model"] == "my_part.py" and (ws_dir / "imports" / "my_part.stl").exists()
        b = rpc(ws, 2, "build", model={"path": "my_part"})["result"]
        assert b["ok"] and b["bodies"][0]["size_mm"] == [20.0, 20.0, 5.0]
        bad = rpc(ws, 3, "import_file", filename="x.exe", data_base64="AA==")
        assert "can't import" in bad["error"]["message"]
    hub.worker.close()


def test_app_snapshot_asks_the_open_app(client):
    """The AI can see what the app shows (picture + state) without screen control."""
    c, _, _ = client
    with c.websocket_connect("ws://127.0.0.1/ws?token=t0k&client=mcp") as ai:
        assert "isn't open" in rpc(ai, 1, "app_snapshot")["error"]["message"]
        with c.websocket_connect("ws://127.0.0.1/ws?token=t0k&client=app") as app:
            ai.send_json({"id": 2, "method": "app_snapshot", "params": {}})
            ev = app.receive_json()
            while ev.get("event") != "snapshot_request":
                ev = app.receive_json()
            rpc(app, 9, "snapshot_reply", id=ev["id"], png_base64="iVBOR", state={"model": "x.py"})
            while True:
                msg = ai.receive_json()
                if msg.get("id") == 2:
                    break
            assert msg["result"] == {"png_base64": "iVBOR", "state": {"model": "x.py"}}


def test_open_in_slicer_exports_and_opens_the_printers_slicer(client, monkeypatch):
    from layercad import opener

    c, hub, ws_dir = client
    opened = []
    monkeypatch.setattr(opener.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(opener, "_mac_app", lambda s: Path(f"/Applications/{s}.app"))
    monkeypatch.setattr(opener, "subprocess",  # only the opener's: Bambu jobs run here too
                        SimpleNamespace(Popen=lambda cmd, **kw: opened.append(cmd)))
    with c.websocket_connect("ws://127.0.0.1/ws?token=t0k&client=app") as ws:
        r = rpc(ws, 1, "open_in_slicer", model={"path": "bracket.py"})["result"]
        assert r["ok"] and r["opened_in"] == "Bambu Studio"
        assert Path(r["exported"]) == (ws_dir / "exports/bracket.3mf").resolve()
        assert opened == [["open", "-a", "/Applications/bambu.app", r["exported"]]]
        # something that can't print isn't sent unless asked
        bad = ("from layercad import *\n\ndef model():\n"
               "    return Scene(Body(Box(20, 20, 0.1), name='foil'))\n")
        (ws_dir / "foil.py").write_text(bad)
        r = rpc(ws, 2, "open_in_slicer", model={"path": "foil.py"})["result"]
        assert not r["ok"] and len(opened) == 1
        r = rpc(ws, 3, "open_in_slicer", model={"path": "foil.py"}, force=True)["result"]
        assert r["ok"] and len(opened) == 2
    monkeypatch.setattr(opener, "_mac_app", lambda s: None)
    with pytest.raises(RuntimeError, match="isn't in your Applications"):
        opener.open_in_slicer("x.3mf", "orca")


def test_write_model_suggests_the_checks_that_apply():
    from layercad.mcp.server import _next_steps

    one = {"ok": True, "bodies": [{"group": "a"}], "params": [], "has_loads": False}
    assert "measure_fits" not in _next_steps(one, "a vase") and "section:x" in _next_steps(one, "")
    kit = {**one, "bodies": [{"group": "box"}, {"group": "lid"}], "params": [1], "has_loads": True}
    s = _next_steps(kit, "")
    assert "measure_fits" in s and "strength_check" in s and "test_parameters" in s
    assert "fixed=" in _next_steps(one, '"""A wall hook"""')
    assert _next_steps({"ok": False}, "") == ""


def test_publish_package_has_everything_and_credits_remixes(tmp_path):
    from layercad.engine import Engine, ModelRef

    f = tmp_path / "project_box.py"
    shutil.copy(EX / "project_box.py", f)
    r = Engine().publish(ModelRef.from_dict({"path": str(f)}), str(tmp_path / "out"))
    assert r["ok"] and {"project_box.3mf", "cover.png", "plate.png", "inside.png", "description.md",
                        "stl/box.stl", "stl/lid.stl"} <= set(r["files"])
    text = (tmp_path / "out/description.md").read_text()
    assert "No supports needed" in text and "Raspberry Pi" in text and "Credit" not in text
    assert {"project_box.step", "cover_3x4.png", "listing.md", "listing.json"} <= set(r["files"])
    from PIL import Image

    assert Image.open(tmp_path / "out/cover_3x4.png").size == (900, 1200)
    assert "Designed with LayerCAD" in text
    # the AI's listing goes into listing.md and the 3MF, and is kept for the next run
    long = "A " + "very " * 12 + "long name"
    Engine().publish(ModelRef.from_dict({"path": str(f)}), str(tmp_path / "out"),
                     {"title": long, "tags": ["raspberry pi", "case"], "category": "Electronics"})
    Engine().publish(ModelRef.from_dict({"path": str(f)}), str(tmp_path / "out"))
    form = (tmp_path / "out/listing.md").read_text()
    assert long in form and "`raspberry pi`" in form and "Electronics" in form
    assert "MakerWorld allows 50" in form and "3 photos" in form
    root = zipfile.ZipFile(tmp_path / "out/project_box.3mf").read("3D/3dmodel.model").decode()
    assert f'name="Title">{long}<' in root and "Designed with LayerCAD" in root
    f.write_text(f.read_text() + "\n# remix('x.stl') would need credit\n")
    Engine().publish(ModelRef.from_dict({"path": str(f)}), str(tmp_path / "out"))
    assert "Credit them" in (tmp_path / "out/description.md").read_text()
    assert "post it as a remix" in (tmp_path / "out/listing.md").read_text()


def test_only_answers_to_local_host_names(client):
    """DNS rebinding: a website pointing its own name at 127.0.0.1 must not get the token."""
    c, _, _ = client
    assert c.get("/", headers={"Host": "attacker.example:8765"}).status_code == 403
    assert c.get("/health", headers={"Host": "attacker.example"}).status_code == 403
    for host in ("127.0.0.1:8765", "localhost:5173", "[::1]:8765"):
        assert c.get("/health", headers={"Host": host}).status_code == 200, host
    with pytest.raises(Exception):
        with c.websocket_connect("ws://attacker.example/ws?token=t0k") as ws:
            ws.receive_json()


def test_websockets_only_from_local_pages(client):
    c, _, _ = client
    with pytest.raises(Exception):
        with c.websocket_connect("ws://127.0.0.1/ws?token=t0k",
                                 headers={"Origin": "http://attacker.example"}) as ws:
            ws.receive_json()
    for origin in ("http://127.0.0.1:8765", "http://localhost:5173"):
        with c.websocket_connect("ws://127.0.0.1/ws?token=t0k",
                                 headers={"Origin": origin}) as ws:
            assert rpc(ws, 1, "info")["result"]["workspace"]
