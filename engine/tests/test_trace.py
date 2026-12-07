"""Photo tracing: a synthetic phone photo of objects on Letter paper (tilted camera, uneven
light, soft shadows, noise, JPEG) must trace to the true sizes within about a millimetre."""
import math

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from layercad.lib.organizer import gridfinity_fit  # noqa: E402
from layercad.lib.trace import trace_photo, traced  # noqa: E402

S = 5.0                     # px per mm on the flat sheet we draw
PW, PH = 215.9, 279.4       # Letter, portrait


def _draw_sheet() -> np.ndarray:
    W, H = round(PW * S), round(PH * S)
    yy, xx = np.mgrid[0:H, 0:W]
    light = 238 - 25 * (xx / W) - 15 * (yy / H)                # uneven light
    sheet = np.dstack([light - 4, light, light + 2]).astype(np.float32)

    def mm(x, y):
        return int(round(x * S)), int(round((PH - y) * S))       # mm (y up) -> px

    shadow = np.zeros((H, W), np.uint8)
    # 1: a black 60 x 30 rectangle centred at (60, 200), turned 20 degrees
    rect = cv2.boxPoints(((60 * S, (PH - 200) * S), (60 * S, 30 * S), -20)).astype(np.int32)
    # 2: a red disc, 40 mm across, at (150, 190)
    # 3: a grey L, 50 x 50 with 15 mm legs, lower-left at (40, 50)
    ell = np.array([mm(40, 50), mm(90, 50), mm(90, 65), mm(55, 65), mm(55, 100), mm(40, 100)],
                   np.int32)
    for poly in (rect, ell):
        cv2.fillPoly(shadow, [poly + np.array([int(2 * S), int(2 * S)])], 255)
    cv2.circle(shadow, (mm(150, 190)[0] + int(2 * S), mm(150, 190)[1] + int(2 * S)),
               int(20 * S), 255, -1)
    shadow = cv2.GaussianBlur(shadow, (0, 0), 3 * S).astype(np.float32) / 255
    sheet *= (1 - 0.18 * shadow)[..., None]                        # soft shadows
    cv2.fillPoly(sheet, [rect], (25, 25, 25))
    cv2.circle(sheet, mm(150, 190), int(20 * S), (40, 40, 200), -1)
    cv2.fillPoly(sheet, [ell], (110, 110, 110))
    return sheet


def _photo(tmp_path) -> str:
    sheet = _draw_sheet()
    h, w = sheet.shape[:2]
    canvas = np.full((2400, 3200, 3), (55, 75, 95), np.float32)   # a wooden table
    canvas += np.random.default_rng(1).normal(0, 6, canvas.shape)
    # the camera is tilted: the sheet lands as a skewed quadrilateral
    dst = np.float32([[900, 260], [2250, 380], [2380, 2150], [760, 2020]])
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), dst)
    warped = cv2.warpPerspective(sheet, m, (3200, 2400))
    inside = cv2.warpPerspective(np.ones((h, w), np.float32), m, (3200, 2400))[..., None]
    photo = canvas * (1 - inside) + warped * inside
    photo = cv2.GaussianBlur(photo, (0, 0), 1.2)
    photo += np.random.default_rng(2).normal(0, 3, photo.shape)
    path = tmp_path / "desk.jpg"
    cv2.imwrite(str(path), np.clip(photo, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 85])
    return str(path)


def _rect_size(pts) -> tuple[float, float]:
    (_, _), (a, b), _ = cv2.minAreaRect(np.asarray(pts, np.float32))
    return tuple(sorted((a, b), reverse=True))


def test_trace_finds_the_true_sizes(tmp_path):
    t = trace_photo(_photo(tmp_path), paper="letter", height=12)
    assert len(t.items) == 3, t.summary()
    sizes = sorted((_rect_size(i.outline) for i in t.items), reverse=True)
    expect = sorted([(60, 30), (40, 40), (50, 50)], reverse=True)
    for got, want in zip(sorted(sizes), sorted(expect)):
        assert got == pytest.approx(want, abs=1.2), (sizes, t.summary())
    disc = min(t.items, key=lambda i: abs(_rect_size(i.outline)[0] - 40) + abs(_rect_size(i.outline)[1] - 40))
    area = cv2.contourArea(np.asarray(disc.outline, np.float32))
    assert area == pytest.approx(math.pi * 20 ** 2, rel=0.05)
    assert t.debug[:4] == b"\x89PNG" and not t.warnings


def test_trace_to_a_bin(tmp_path):
    t = trace_photo(_photo(tmp_path), paper="letter", height=12)
    j = tmp_path / "desk.outlines.json"
    j.write_text(t.to_json())
    items = traced(j, height=15, heights={"object 1": 10})
    assert {i.height for i in items} == {10.0, 15.0}
    fit = gridfinity_fit(items)
    assert fit.bin.is_valid and len(fit.pockets) == 3
    assert fit.cells[0] * fit.cells[1] <= 8                 # 2 x 4 with notches


def test_no_paper_is_a_clear_error(tmp_path):
    p = tmp_path / "dark.jpg"
    cv2.imwrite(str(p), np.full((600, 800, 3), 40, np.uint8))
    with pytest.raises(ValueError, match="couldn't find the sheet"):
        trace_photo(str(p))


def test_dropping_a_photo_makes_a_fitted_bin_model(tmp_path):
    """What the app's drag-and-drop and the trace_photo MCP tool do."""
    import base64
    from pathlib import Path

    from starlette.testclient import TestClient

    from layercad.server.app import create_app

    photo = Path(_photo(tmp_path))
    ws = tmp_path / "models"
    ws.mkdir()
    app, hub = create_app(ws, token="t0k")
    with TestClient(app, base_url="http://127.0.0.1") as c, c.websocket_connect("ws://127.0.0.1/ws?token=t0k&client=app") as w:
        w.send_json({"id": 1, "method": "import_file", "params": {
            "filename": "desk.jpg", "height": 14,
            "data_base64": base64.b64encode(photo.read_bytes()).decode()}})
        while (msg := w.receive_json()).get("id") != 1:
            pass
        r = msg["result"]
        assert r["model"] == "desk_bin.py" and r["objects"] == 3
        code = (ws / "desk_bin.py").read_text()
        assert 'traced("imports/desk.outlines.json"' in code and "height=Param(14" in code
        w.send_json({"id": 2, "method": "build", "params": {"model": {"path": "desk_bin.py"}}})
        while (msg := w.receive_json()).get("id") != 2:
            pass
        assert msg["result"]["ok"], msg["result"].get("summary")
        assert c.get("/files/imports/desk.trace.png?token=t0k").content[:4] == b"\x89PNG"
        assert c.get("/files/imports/desk.trace.png?token=nope").status_code == 403
        assert c.get("/files/../../etc/passwd?token=t0k").status_code == 404
