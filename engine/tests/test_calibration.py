"""Fit calibration: the gauge, saving three readings, and every model using them."""
from pathlib import Path

import pytest

from layercad import calibration
from layercad.engine import Engine, ModelRef
from layercad.profiles import make_profile

EX = Path(__file__).parents[2] / "examples"


def test_readings_become_the_five_fits():
    f = calibration.fits_from_gauge(5, 15, 25)            # labels, hundredths of a mm
    assert f == {"press": 0.05, "snug": 0.1, "sliding": 0.15, "loose": 0.25,
                 "print_in_place": 0.3}
    assert calibration.fits_from_gauge(0.05, 0.15, 0.25) == f   # or millimetres
    with pytest.raises(ValueError, match="press <= sliding <= loose"):
        calibration.fits_from_gauge(20, 10, 30)


def test_saved_fits_are_used_for_that_printer_material_and_nozzle_only():
    default = make_profile("bambu_p1s", "pla").fit("sliding")
    calibration.save("bambu_p1s", "pla", 0.4, 5, 30, 40)
    p = make_profile("bambu_p1s", "pla")
    assert p.fit("sliding") == 0.30 and p.calibrated_on
    assert make_profile("bambu_p1s", "petg").fit("sliding") != 0.30     # other material
    assert make_profile("bambu_a1", "pla").fit("sliding") != 0.30       # other printer
    assert calibration.reset("bambu_p1s", "pla", 0.4)
    assert make_profile("bambu_p1s", "pla").fit("sliding") == default


def test_models_rebuild_with_new_fits(tmp_path):
    f = tmp_path / "lid.py"
    f.write_text("from layercad import *\n\n\ndef model():\n"
                 "    b = Box(20, 20, 6, align=(Align.CENTER, Align.CENTER, Align.MIN))\n"
                 "    return b - Pos(0, 0, 6) * hole(d=8, depth=4, fit='sliding')\n")
    e = Engine()
    v0 = e.build(ModelRef.from_dict({"path": str(f)}))["bodies"][0]["volume_mm3"]
    calibration.save("bambu_p1s", "pla", 0.4, 10, 40, 50)                # much looser
    v1 = e.build(ModelRef.from_dict({"path": str(f)}))["bodies"][0]["volume_mm3"]
    assert v1 < v0                                    # bigger hole: the cache didn't hide it


def test_gauge_model_is_added_without_touching_user_files(tmp_path):
    assert calibration.gauge_model(tmp_path) == "fit_test"
    assert "fit_gauge(" in (tmp_path / "fit_test.py").read_text()
    (tmp_path / "fit_test.py").write_text("# my own test\n")
    assert calibration.gauge_model(tmp_path) == "fit_gauge"
    assert (tmp_path / "fit_test.py").read_text() == "# my own test\n"


def test_gauge_builds_and_prints_without_supports():
    r = Engine().build(ModelRef.from_dict({"path": str(EX / "fit_test.py")}))
    assert r["ok"] and r["checks"]["verdict"] != "errors"
    assert not r["checks"]["supports"]["needed"]
