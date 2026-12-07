"""The scan rig: synthetic phone photos of objects in the rig (scan_sim) must measure to
the true outline and height, never too small (a pocket that's too small is useless)."""
import base64
import math
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
trimesh = pytest.importorskip("trimesh")

from layercad.lib.scan import is_rig_photo, scan_photos  # noqa: E402

from scan_sim import TOP, photos  # noqa: E402


def _placed(m, deg, at):
    m.apply_transform(trimesh.transformations.rotation_matrix(math.radians(deg), (0, 0, 1)))
    m.apply_translation(at)
    return m


def _box(size=(80, 40, 25), deg=20, at=(20, -10, 0)):
    b = trimesh.creation.box(size)
    b.apply_translation((0, 0, size[2] / 2))
    return _placed(b, deg, at)


def _rect(outline):
    (_, _), (a, b), _ = cv2.minAreaRect(np.asarray(outline, np.float32))
    return tuple(sorted((a, b), reverse=True))


def test_three_photos_measure_outline_and_height(tmp_path):
    s = scan_photos(photos(tmp_path, _box()))
    assert [v.kind for v in s.views] == ["top", "front", "side"]
    assert len(s.items) == 1, s.summary()
    w, d = _rect(s.items[0].outline)
    # never smaller than the object, at most ~1.75 mm bigger each side
    assert 80 - 0.2 <= w <= 83.5 and 40 - 0.2 <= d <= 43.5, (w, d)
    assert s.items[0].height == pytest.approx(25, abs=1.0)
    assert s.debug[:4] == b"\x89PNG" and not s.warnings


def test_a_tall_can_is_not_bigger_than_it_is(tmp_path):
    """A photo from above alone makes tall things look too big; the side views fix that."""
    c = trimesh.creation.cylinder(20, 60, sections=96)
    c.apply_translation((-30, 20, 30))
    s = scan_photos(photos(tmp_path, c, stem="can"))
    area = cv2.contourArea(np.asarray(s.items[0].outline, np.float32))
    r = math.sqrt(area / math.pi)
    assert 20 - 0.2 <= r <= 21.5, r
    assert s.items[0].height == pytest.approx(60, abs=1.0)


def test_one_photo_from_above_with_a_height(tmp_path):
    s = scan_photos(photos(tmp_path, _box(size=(60, 30, 1.5)), views=(TOP,), stem="flat"),
                    height=1.5)
    w, d = _rect(s.items[0].outline)
    assert 60 - 0.3 <= w <= 62.5 and 30 - 0.3 <= d <= 32.5, (w, d)
    assert s.items[0].height == 1.5


def test_photos_without_the_rig_are_a_clear_error(tmp_path):
    p = tmp_path / "desk.jpg"
    cv2.imwrite(str(p), np.full((600, 800, 3), 200, np.uint8))
    assert not is_rig_photo(p)
    with pytest.raises(ValueError, match="marker"):
        scan_photos([p])


def test_dropping_rig_photos_makes_a_measured_bin(tmp_path):
    """What the app does when 2-3 photos are dropped together, and the scan_photos tool."""
    from starlette.testclient import TestClient

    from layercad.server.app import create_app

    shots = [Path(p) for p in photos(tmp_path, _box(), stem="pliers")]
    enc = [{"filename": p.name, "data_base64": base64.b64encode(p.read_bytes()).decode()}
           for p in shots]
    ws = tmp_path / "models"
    ws.mkdir()
    app, _ = create_app(ws, token="t0k")
    with TestClient(app, base_url="http://127.0.0.1") as c, c.websocket_connect("ws://127.0.0.1/ws?token=t0k&client=app") as w:
        w.send_json({"id": 1, "method": "import_file", "params": {**enc[0], "more": enc[1:]}})
        while (msg := w.receive_json()).get("id") != 1:
            pass
        r = msg["result"]
        assert r["scan"] and r["model"] == "pliers_0_bin.py" and r["objects"] == 1, r
        code = (ws / r["model"]).read_text()
        assert 'traced("imports/pliers_0_scan.outlines.json", heights=heights)' in code
        w.send_json({"id": 2, "method": "build", "params": {"model": {"path": r["model"]}}})
        while (msg := w.receive_json()).get("id") != 2:
            pass
        assert msg["result"]["ok"], msg["result"].get("summary")
        assert c.get("/files/imports/pliers_0_scan.trace.png?token=t0k").content[:4] == b"\x89PNG"
