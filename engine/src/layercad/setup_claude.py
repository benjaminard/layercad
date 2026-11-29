"""`layercad setup claude`: connect LayerCAD to Claude the way any user would.

Registers the LayerCAD MCP server
  * for Claude Code (all folders, user scope) — also used by the Claude desktop app's
    Code tab — via `claude mcp add --scope user` when the CLI exists, otherwise by editing
    ~/.claude.json;
  * for the Claude desktop app's chat, in claude_desktop_config.json, if the app is installed.

Existing files are backed up before they're changed and other servers are left alone.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .config import mcp_command

NAME = "layercad"


@dataclass
class Change:
    target: str
    path: str
    action: str  # "added" | "updated" | "removed" | "unchanged" | "skipped"
    note: str = ""


def desktop_config_path() -> Path:
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"
    if system == "Windows":
        return Path(os.environ.get("APPDATA", Path.home())) / "Claude/claude_desktop_config.json"
    return Path.home() / ".config/Claude/claude_desktop_config.json"


def code_config_path() -> Path:
    return Path.home() / ".claude.json"


def _entry() -> dict:
    cmd = mcp_command()
    return {"type": "stdio", "command": cmd[0], "args": cmd[1:], "env": {}}


def _write_json(path: Path, data: dict) -> None:
    """Back up, then replace atomically so a crash can't leave a half-written file."""
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".layercad-backup"))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def _edit(path: Path, remove: bool, target: str, dry_run: bool) -> Change:
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        return Change(target, str(path), "skipped", "file isn't valid JSON; not touching it")
    servers = data.setdefault("mcpServers", {})
    want = _entry()
    if remove:
        if NAME not in servers:
            return Change(target, str(path), "unchanged", "wasn't registered")
        del servers[NAME]
        action = "removed"
    else:
        if servers.get(NAME) == want:
            return Change(target, str(path), "unchanged", "already registered")
        action = "updated" if NAME in servers else "added"
        servers[NAME] = want
    if not dry_run:
        _write_json(path, data)
    return Change(target, str(path), action)


def setup_code(remove: bool = False, dry_run: bool = False) -> Change:
    claude = shutil.which("claude")
    if claude and not dry_run:
        subprocess.run([claude, "mcp", "remove", "--scope", "user", NAME],
                       capture_output=True, text=True)
        if remove:
            return Change("Claude Code", "claude mcp (user scope)", "removed")
        cmd = mcp_command()
        r = subprocess.run([claude, "mcp", "add", "--scope", "user", NAME, "--", *cmd],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return Change("Claude Code", "claude mcp (user scope)", "added")
    return _edit(code_config_path(), remove, "Claude Code", dry_run)


def setup_desktop(remove: bool = False, dry_run: bool = False, force: bool = False) -> Change:
    path = desktop_config_path()
    if not force and not path.parent.exists():
        return Change("Claude desktop app (chat)", str(path), "skipped",
                      "Claude desktop app not found")
    return _edit(path, remove, "Claude desktop app (chat)", dry_run)


def run(remove: bool = False, dry_run: bool = False, code: bool = True,
        desktop: bool = True) -> list[Change]:
    out = []
    if code:
        out.append(setup_code(remove, dry_run))
    if desktop:
        out.append(setup_desktop(remove, dry_run))
    return out


def report(changes: list[Change], remove: bool, dry_run: bool) -> str:
    lines = []
    for c in changes:
        verb = ("would be " + c.action) if dry_run and c.action in ("added", "updated",
                                                                    "removed") else c.action
        lines.append(f"  {c.target}: {verb}" + (f" ({c.note})" if c.note else "")
                     + f"\n    {c.path}")
    changed = any(c.action in ("added", "updated", "removed") for c in changes)
    head = "LayerCAD and Claude:" if not remove else "Disconnecting LayerCAD from Claude:"
    tail = ""
    if changed and not dry_run:
        tail = ("\nRestart Claude (quit and reopen the app, or start a new Claude Code "
                "session) to pick this up.")
        if not remove:
            tail += ("\nThen try: \"Use LayerCAD to make a wall hook for 8 mm towels with two "
                     "M4 screw holes.\"")
    return head + "\n" + "\n".join(lines) + tail
