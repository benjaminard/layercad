"""What a new user gets: settings, a models folder with starters, the bundled app, and
connecting to Claude without touching other settings."""
import json
from pathlib import Path

from layercad import config, setup_claude

REPO = Path(__file__).parents[2]


def test_first_run_creates_models_folder_with_starters(tmp_path):
    config.set_value("workspace", str(tmp_path / "LayerCAD"))
    ws = config.workspace()
    assert (ws / "README.md").exists()
    assert sorted(p.name for p in ws.glob("*.py")) == sorted(
        p.name for p in (REPO / "examples").glob("*.py"))


def test_upgrade_adds_new_starters_but_keeps_user_changes(tmp_path):
    ws = tmp_path / "LayerCAD"
    ws.mkdir()
    (ws / "bracket.py").write_text("# mine")          # an existing user's edited model
    config.set_value("workspace", str(ws))
    config.workspace()
    assert (ws / "bracket.py").read_text() == "# mine"
    assert (ws / "fridge_magnet.py").exists()         # new starters arrive
    (ws / "fridge_magnet.py").unlink()                # deleted by the user...
    config.workspace()
    assert not (ws / "fridge_magnet.py").exists()     # ...stays deleted


def test_starters_and_ui_in_package_are_up_to_date():
    pkg = REPO / "engine/src/layercad"
    for ex in (REPO / "examples").glob("*.py"):
        assert (pkg / "starters" / ex.name).read_text() == ex.read_text(), \
            "run scripts/sync-package-assets.sh"
    assert config.ui_dir() is not None and (config.ui_dir() / "index.html").exists()


def test_config_validates_values():
    import pytest

    with pytest.raises(ValueError):
        config.set_value("printer", "no_such_printer")
    config.set_value("material", "petg")
    assert config.get("material") == "petg"


def test_setup_claude_edits_only_our_entry(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(setup_claude.shutil, "which", lambda name: None)
    code_cfg = tmp_path / ".claude.json"
    code_cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "keep": 1}))
    desktop = setup_claude.desktop_config_path()
    desktop.parent.mkdir(parents=True)

    changes = setup_claude.run()
    assert [c.action for c in changes] == ["added", "added"]
    data = json.loads(code_cfg.read_text())
    assert data["keep"] == 1 and "other" in data["mcpServers"]
    assert data["mcpServers"]["layercad"]["args"][-1] == "mcp"
    assert json.loads(desktop.read_text())["mcpServers"]["layercad"]
    assert (tmp_path / ".claude.json.layercad-backup").exists()

    assert [c.action for c in setup_claude.run()] == ["unchanged", "unchanged"]
    assert [c.action for c in setup_claude.run(remove=True)] == ["removed", "removed"]
    assert "layercad" not in json.loads(code_cfg.read_text())["mcpServers"]


def test_setup_skips_desktop_when_not_installed(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(setup_claude.shutil, "which", lambda name: None)
    c = setup_claude.setup_desktop()
    assert c.action == "skipped"
