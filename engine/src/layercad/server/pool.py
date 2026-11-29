"""Model code runs in a separate worker process.

Models are Python code, from the AI or from the internet, so they never run inside the
server itself: a crash, an infinite loop or a memory blow-up kills only the worker,
which is restarted. The worker stays warm (build123d imported, cache filled) between calls.
"""

from __future__ import annotations

import multiprocessing as mp
import threading
import traceback
from typing import Any

DEFAULT_TIMEOUT = 120.0


def _worker_main(conn) -> None:
    import resource

    # Cap memory so a runaway model can't take the machine down (best effort; macOS
    # ignores RLIMIT_AS, so the timeout is the real backstop there).
    try:
        resource.setrlimit(resource.RLIMIT_AS, (8 * 1024**3, 8 * 1024**3))
    except (ValueError, OSError):
        pass
    from ..engine import Engine, ModelRef

    engine = Engine()
    conn.send(("ready", None))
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


class Worker:
    def __init__(self) -> None:
        self._ctx = mp.get_context("spawn")
        self._lock = threading.Lock()
        self._proc = None
        self._conn = None

    def _start(self) -> None:
        parent, child = self._ctx.Pipe()
        self._proc = self._ctx.Process(target=_worker_main, args=(child,), daemon=True)
        self._proc.start()
        self._conn = parent
        if not parent.poll(120):
            raise WorkerError("model worker failed to start")
        parent.recv()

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
            if not self._conn.poll(timeout):
                self._stop()
                raise WorkerError(f"model took longer than {timeout:.0f}s and was stopped; "
                                  "look for an endless loop or a very fine tessellation")
            try:
                status, payload = self._conn.recv()
            except EOFError:
                self._stop()
                raise WorkerError("the model worker crashed (the kernel may have hit a bug); "
                                  "it has been restarted") from None
            if status == "error":
                raise WorkerError(payload)
            return payload

    def close(self) -> None:
        with self._lock:
            self._stop()
