"""Engine server: token required, writes confined to the workspace, live file events."""
import shutil
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from layercad.server.app import create_app

EX = Path(__file__).parents[2] / "examples"


@pytest.fixture()
def client(tmp_path):
    shutil.copy(EX / "bracket.py", tmp_path / "bracket.py")
    app, hub = create_app(tmp_path, token="t0k")
    with TestClient(app) as c:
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
        with c.websocket_connect("/ws?token=wrong") as ws:
            ws.receive_json()


def test_build_render_and_confinement(client):
    c, hub, ws_dir = client
    with c.websocket_connect("/ws?token=t0k") as ws:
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
