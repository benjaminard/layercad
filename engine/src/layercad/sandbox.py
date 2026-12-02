"""What model code may do while it runs: compute shapes and read files. Not the network, not
other programs, not writing or deleting files.

Models come from the AI and from the internet, and a shape never needs any of that. This is a
Python audit hook: it catches whatever goes through Python's own functions and the standard
library. It's a seatbelt, not a prison: code determined to escape (through ctypes, say) still
can, so read a stranger's model before opening it.
"""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
import threading

_state = threading.local()
_installed = False

NETWORK = {"socket.connect", "socket.bind", "socket.getaddrinfo", "socket.gethostbyname",
           "socket.sendto", "urllib.Request", "http.client.connect", "ftplib.connect",
           "smtplib.connect"}
PROGRAMS = {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork",
            "os.forkpty", "os.startfile", "pty.spawn", "webbrowser.open"}
CHANGES = {"os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.chmod", "os.chown", "os.link",
           "os.symlink", "os.truncate", "shutil.rmtree", "shutil.move", "shutil.copyfile"}
_WRITE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def _allowed_path(p) -> bool:
    if isinstance(p, int):                  # an open file descriptor
        return True
    try:
        s = os.path.realpath(os.fsdecode(p))
    except (TypeError, ValueError):
        return False
    return s == os.devnull or "__pycache__" in s or s.startswith(_state.tmp)


def _hook(event: str, args) -> None:
    if not getattr(_state, "on", False):
        return
    if event in NETWORK:
        raise PermissionError("models can't use the network; put the data in the model file or "
                              "in a file next to it")
    if event in PROGRAMS:
        raise PermissionError("models can't start other programs")
    if event == "open":
        path, mode, flags = args
        writing = any(c in (mode or "") for c in "wax+") if mode else bool((flags or 0) & _WRITE)
        if writing and not _allowed_path(path):
            raise PermissionError(f"models can't write files ({path}); return the shape and "
                                  "LayerCAD exports it")
    elif event in CHANGES and args and not _allowed_path(args[0]):
        raise PermissionError(f"models can't change files ({args[0]})")


@contextlib.contextmanager
def model_code():
    """While this is active, this thread runs model code under the rules above."""
    global _installed
    if not _installed:
        sys.addaudithook(_hook)             # can't be removed, so it checks _state.on
        _installed = True
    before = getattr(_state, "on", False)
    _state.tmp = os.path.realpath(tempfile.gettempdir()) + os.sep
    _state.on = True
    try:
        yield
    finally:
        _state.on = before
