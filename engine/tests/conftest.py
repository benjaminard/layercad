"""Every test runs with its own LayerCAD home so nothing touches the real ~/.layercad."""
import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("LAYERCAD_HOME", str(tmp_path / "lc-home"))
    monkeypatch.setenv("LAYERCAD_NO_DESKTOP", "1")  # never launch an installed LayerCAD.app
    yield
