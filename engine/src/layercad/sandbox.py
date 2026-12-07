"""What model code may do while it runs: compute shapes and read files. Not the network, not
other programs, not writing or deleting files.

Models come from the AI and from the internet, and a shape never needs any of that. Two layers:

- A Python audit hook (`model_code()`): catches whatever goes through Python's own functions
  and gives the AI a clear error. It's a seatbelt, not a prison: code determined to escape
  (ctypes, or switching the hook off) still can.
- The wall (`confine_process()`): on macOS the whole worker process runs in the OS sandbox,
  which the kernel enforces: no network, no writes outside the models folder and temp
  folders, no programs outside the slicers' and Python's folders. Linux and Windows have only
  the seatbelt for now, so read a stranger's model before opening it there.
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


# --- The wall: the operating system's sandbox around the whole worker process ---------------

# Bambu Studio's command line aborts without the app launcher (LaunchServices), which the
# sandbox blocks because it can start programs outside the sandbox. Its jobs run no model code
# (preset names in, settings out; or slicing an exported 3MF), so the sandboxed worker asks
# its unsandboxed parent to run them: see `on_host` and `pool.Worker._host_job`.
_host = None


def set_host(fn) -> None:
    global _host
    _host = fn


def on_host(job: str, here, *args):
    """Run `here(*args)` directly, or, inside the sandboxed worker, as `job` in the parent."""
    return here(*args) if _host is None else _host(job, *args)


def _sbpl_str(p: str) -> str:
    return '"' + p.replace("\\", "\\\\").replace('"', '\\"') + '"'


def temp_root() -> str:
    """The temp folder the worker may write in. On macOS that's the per-user folder holding
    .../T and .../C; elsewhere just the temp dir itself (its parent may be /)."""
    t = os.path.realpath(tempfile.gettempdir())
    return os.path.dirname(t) if sys.platform == "darwin" else t


def macos_profile(writable: list[str], executable: list[str]) -> str:
    """Seatbelt rules for the worker: no network (not even localhost, so no talking to the
    engine server), no writes outside `writable`, no programs outside `executable` (programs
    it does start inherit these rules), and no asking other apps (Terminal, Finder, the
    launcher) to do things on its behalf."""
    write = " ".join(f"(subpath {_sbpl_str(p)})" for p in writable)
    run = " ".join(f"(subpath {_sbpl_str(p)})" for p in executable)
    return f"""(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write* {write}
       (literal "/dev/null") (literal "/dev/zero") (literal "/dev/dtracehelper")
       (regex #"^/dev/tty") (regex #"^/dev/fd/"))
(deny process-exec*)
(allow process-exec* {run})
(deny appleevent-send)
(deny mach-lookup (global-name "com.apple.coreservices.launchservicesd")  ; `open`, opening apps
                  (global-name "com.apple.coreservices.quarantine-resolver"))
"""


def confine_process(writable: list[str | os.PathLike]) -> str:
    """Put this process in the OS sandbox, for good (it can't be undone, and children
    inherit it). Returns what happened: "macos", "off" (LAYERCAD_NO_OS_SANDBOX=1) or
    "unsupported" (not macOS: only the audit hook above applies)."""
    if os.environ.get("LAYERCAD_NO_OS_SANDBOX") == "1":
        return "off"
    if sys.platform != "darwin":
        return "unsupported"
    import ctypes

    home = os.path.expanduser("~")
    real = lambda p: os.path.realpath(os.fspath(p))  # noqa: E731
    w = {real(p) for p in writable}
    w |= {temp_root(), "/private/tmp"}
    exe = {real(p) for p in (sys.prefix, sys.base_prefix, os.path.dirname(sys.executable))}
    exe |= {"/Applications", os.path.join(home, "Applications")}
    for var in ("LAYERCAD_SLICER", "LAYERCAD_BAMBU_CLI"):
        if os.environ.get(var):
            exe.add(real(os.path.dirname(os.environ[var])))
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    lib.sandbox_init.argtypes = [ctypes.c_char_p, ctypes.c_uint64,
                                 ctypes.POINTER(ctypes.c_char_p)]
    err = ctypes.c_char_p()
    if lib.sandbox_init(macos_profile(sorted(w), sorted(exe)).encode(), 0, ctypes.byref(err)):
        raise RuntimeError(f"couldn't start the model sandbox: {err.value!r}; set "
                           "LAYERCAD_NO_OS_SANDBOX=1 to run without it")
    return "macos"
