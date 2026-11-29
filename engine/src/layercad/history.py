"""Version history for model files: every change can be undone.

Before LayerCAD (or Claude, through it) overwrites a model, the old version is saved to
~/.layercad/history/<model id>/. Restoring a version first saves the current one, so a
restore can itself be undone. The newest 100 versions per model are kept.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from .config import home

KEEP = 100
SOURCES = {"app": "you (app)", "mcp": "Claude", "support_free": "Make support-free",
           "restore": "before a restore", "cli": "command line",
           "external": "an editor outside LayerCAD (e.g. Claude Code)"}


def _dir(model: Path) -> Path:
    key = hashlib.sha1(str(model.resolve()).encode()).hexdigest()[:16]
    return home() / "history" / f"{model.stem}-{key}"


def _index(d: Path) -> list[dict[str, Any]]:
    try:
        return json.loads((d / "index.json").read_text())
    except (OSError, ValueError):
        return []


def snapshot(model: Path, source: str, note: str = "") -> dict[str, Any] | None:
    """Save the model's current contents (if it exists and differs from the last save)."""
    model = Path(model)
    if not model.exists():
        return None
    return save_content(model, model.read_text(), source, note)


def save_content(model: Path, code: str, source: str, note: str = "") -> dict | None:
    """Save given content as a version (used when a file changed outside LayerCAD and we
    still hold its previous contents)."""
    model = Path(model)
    d = _dir(model)
    entries = _index(d)
    if entries and (d / entries[-1]["file"]).exists() and \
            (d / entries[-1]["file"]).read_text() == code:
        return None
    d.mkdir(parents=True, exist_ok=True)
    vid = f"{time.strftime('%Y%m%d-%H%M%S')}-{len(entries) + 1:03d}"
    (d / f"{vid}.py").write_text(code)
    entry = {"id": vid, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "source": source,
             "by": SOURCES.get(source, source), "note": note, "file": f"{vid}.py",
             "lines": code.count("\n") + 1, "path": str(model.resolve())}
    entries.append(entry)
    for old in entries[:-KEEP]:
        (d / old["file"]).unlink(missing_ok=True)
    (d / "index.json").write_text(json.dumps(entries[-KEEP:], indent=1))
    return entry


def versions(model: Path) -> list[dict[str, Any]]:
    """Saved versions, newest first. Each was the file's content *before* a change."""
    return list(reversed(_index(_dir(Path(model)))))


def read(model: Path, version: str) -> str:
    d = _dir(Path(model))
    for e in _index(d):
        if e["id"] == version:
            return (d / e["file"]).read_text()
    raise KeyError(f"no version '{version}' of {Path(model).name}; see list_history")


def restore(model: Path, version: str) -> str:
    """Put a saved version back (saving the current one first). Returns the code."""
    code = read(model, version)
    snapshot(Path(model), "restore", note=f"restored {version}")
    Path(model).write_text(code)
    return code


def write(model: Path, code: str, source: str, note: str = "") -> None:
    """Write a model, keeping the previous version in history."""
    model = Path(model)
    if model.exists() and model.read_text() == code:
        return
    snapshot(model, source, note)
    model.parent.mkdir(parents=True, exist_ok=True)
    model.write_text(code)
