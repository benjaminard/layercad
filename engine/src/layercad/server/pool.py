"""Model code runs in a separate worker process.

Models are Python code, from the AI or from the internet, so they never run inside the
server itself: a crash, an infinite loop or a memory blow-up kills only the worker,
which is restarted. The worker stays warm (build123d imported, cache filled) between calls.
On macOS the worker also runs in the OS sandbox (`sandbox.confine_process`), before any model
code is loaded: it may write only to the models folder, exports and temp folders.
"""

from __future__ import annotations

import multiprocessing as mp
import threading
import traceback
from pathlib import Path
from typing import Any

DEFAULT_TIMEOUT = 120.0


def _worker_main(conn, writable: list[str]) -> None:
    import resource

    from ..config import home
    from ..sandbox import confine_process, set_host

    # Cap memory so a runaway model can't take the machine down (best effort; macOS
    # ignores RLIMIT_AS, so the timeout is the real backstop there).
    try:
        resource.setrlimit(resource.RLIMIT_AS, (8 * 1024**3, 8 * 1024**3))
    except (ValueError, OSError):
        pass
    from ..engine import Engine, ModelRef

    # Import first (some libraries write caches on first import), then lock the door.
    sandbox = confine_process([*writable, home() / "cache"])

    def host(job: str, *args):
        conn.send(("host", (job, args)))
        status, payload = conn.recv()
        if status == "error":
            raise RuntimeError(payload)
        return payload

    if sandbox == "macos":
        set_host(host)
    engine = Engine()
    conn.send(("ready", sandbox))
    while True:
        try:
            msg = conn.recv()
        except EOFError:
            return
        method, ref, kwargs = msg
        try:
            result = getattr(engine, method)(ModelRef.from_dict(ref), **kwargs)
            conn.send(("ok", result))
        except Exception as e:  # report, keep the worker alive
            conn.send(("error", f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=3)}"))


class WorkerError(RuntimeError):
    pass


def _run_confined(conn, writable: list[str], module: str, name: str, args: tuple) -> None:
    import importlib

    from ..config import home
    from ..sandbox import confine_process

    fn = getattr(importlib.import_module(module), name)  # import first, then lock the door
    confine_process([*writable, home() / "cache"])
    try:
        conn.send(("ok", fn(*args)))
    except Exception as e:
        conn.send(("error", f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=3)}"))


def run_sandboxed(fn, *args, writable: list[str | Path], timeout: float = 600) -> Any:
    """`fn(*args)` once, in a fresh sandboxed process (for one-off jobs that run model code
    and need more than the Engine methods `Worker.call` offers, like scoring an eval).
    `fn` must be a module-level function; its result must pickle."""
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    p = ctx.Process(target=_run_confined, daemon=True,
                    args=(child, [str(w) for w in writable], fn.__module__, fn.__qualname__, args))
    p.start()
    try:
        if not parent.poll(timeout):
            raise WorkerError(f"took longer than {timeout:.0f}s and was stopped")
        status, payload = parent.recv()
    except EOFError:
        raise WorkerError("the sandboxed process crashed") from None
    finally:
        p.kill()
        p.join(5)
    if status == "error":
        raise WorkerError(payload)
    return payload


class Worker:
    def __init__(self, writable: list[str | Path] = ()) -> None:
        """`writable`: folders model work may write to (the models folder; exports go there)."""
        self.writable = [str(p) for p in writable]
        self.sandbox: str | None = None  # "macos", "off" or "unsupported" once started
        self._ctx = mp.get_context("spawn")
        self._lock = threading.Lock()
        self._proc = None
        self._conn = None

    def _start(self) -> None:
        parent, child = self._ctx.Pipe()
        self._proc = self._ctx.Process(target=_worker_main, args=(child, self.writable),
                                       daemon=True)
        self._proc.start()
        self._conn = parent
        if not parent.poll(120):
            raise WorkerError("model worker failed to start")
        try:
            _, self.sandbox = parent.recv()
        except EOFError:
            self._stop()
            raise WorkerError("model worker failed to start (its sandbox may have failed; "
                              "LAYERCAD_NO_OS_SANDBOX=1 runs without it)") from None

    def _stop(self) -> None:
        if self._proc is not None:
            self._proc.kill()
            self._proc.join(5)
        self._proc = self._conn = None

    def call(self, method: str, ref: dict[str, Any], timeout: float = DEFAULT_TIMEOUT,
             **kwargs) -> Any:
        with self._lock:
            if self._proc is None or not self._proc.is_alive():
                self._start()
            self._conn.send((method, ref, kwargs))
            while True:
                if not self._conn.poll(timeout):
                    self._stop()
                    raise WorkerError(f"model took longer than {timeout:.0f}s and was stopped; "
                                      "look for an endless loop or a very fine tessellation")
                try:
                    status, payload = self._conn.recv()
                except EOFError:
                    self._stop()
                    raise WorkerError("the model worker crashed (the kernel may have hit a "
                                      "bug); it has been restarted") from None
                if status != "host":
                    break
                try:
                    reply = ("ok", self._host_job(*payload))
                except Exception as e:
                    reply = ("error", f"{type(e).__name__}: {e}")
                self._conn.send(reply)
            if status == "error":
                raise WorkerError(payload)
            return payload

    def _host_job(self, job: str, args: tuple) -> Any:
        """The few jobs the sandboxed worker may ask for (see sandbox.on_host). Only these,
        only with plain arguments: model code can reach this pipe too."""
        import os
        import tempfile

        from ..export import bambu_presets as bp

        if job == "bambu_cli_config" and len(args) == 3 and all(isinstance(a, str) for a in args):
            return bp.cli_config_here(*args)
        if job == "bambu_check" and len(args) == 1 and isinstance(args[0], str):
            p = Path(os.path.realpath(args[0]))
            roots = [Path(os.path.realpath(r)) for r in
                     (*self.writable, os.path.dirname(os.path.realpath(tempfile.gettempdir())))]
            if p.suffix.lower() == ".3mf" and any(r == p or r in p.parents for r in roots):
                return bp.bambu_check_here(p)
        raise PermissionError(f"the worker can't ask for {job!r} with those arguments")

    def close(self) -> None:
        with self._lock:
            self._stop()
