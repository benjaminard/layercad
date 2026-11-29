"""The engine server: one API that both the app and the AI (via MCP) talk to.

Runs on localhost. Every connection must present the session token from
~/.printwright/server.json (the app gets it embedded in its page), so other websites
open in your browser can't reach the engine and run code.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import secrets
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from ..profiles import materials, printers
from .pool import Worker, WorkerError

STATE_FILE = Path.home() / ".printwright" / "server.json"
MODEL_EXTS = (".py", ".scad")
UI_DIR = Path(os.environ.get("PRINTWRIGHT_UI", Path(__file__).parents[4] / "app" / "dist"))


class Hub:
    def __init__(self, workspace: Path, token: str):
        self.workspace = workspace.resolve()
        self.token = token
        self.worker = Worker()
        self.clients: set[WebSocket] = set()
        self.watched: dict[str, float] = {}

    # --- helpers -------------------------------------------------------------------------
    def resolve(self, p: str) -> Path:
        path = Path(p).expanduser()
        if not path.is_absolute():
            path = self.workspace / path
        return path.resolve()

    def inside(self, path: Path) -> bool:
        return path == self.workspace or self.workspace in path.parents

    def ref(self, params: dict[str, Any]) -> dict[str, Any]:
        r = dict(params.get("model") or {})
        if "path" not in r:
            raise ValueError("missing model.path")
        r["path"] = str(self.resolve(r["path"]))
        self.watch(r["path"])
        return r

    def watch(self, path: str) -> None:
        if path not in self.watched and Path(path).exists():
            self.watched[path] = Path(path).stat().st_mtime

    async def broadcast(self, event: dict[str, Any]) -> None:
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def watch_loop(self) -> None:
        while True:
            await asyncio.sleep(0.4)
            for path, old in list(self.watched.items()):
                try:
                    m = Path(path).stat().st_mtime
                except FileNotFoundError:
                    continue
                if m != old:
                    self.watched[path] = m
                    await self.broadcast({"event": "file_changed", "path": path})

    async def call_worker(self, method: str, ref: dict[str, Any], **kw) -> Any:
        return await asyncio.to_thread(self.worker.call, method, ref, **kw)

    # --- the API -------------------------------------------------------------------------
    async def handle(self, method: str, params: dict[str, Any], source: str) -> Any:
        if method == "info":
            return {"workspace": str(self.workspace), "version": _version()}
        if method == "profiles":
            return {
                "printers": {k: {"name": v.name, "build_volume": list(v.build_volume),
                                 "nozzles": list(v.nozzles)} for k, v in printers().items()},
                "materials": {k: {"name": v.name, "max_overhang_deg": v.max_overhang_deg}
                              for k, v in materials().items()},
            }
        if method == "list_models":
            return sorted(str(p.relative_to(self.workspace)) for p in self.workspace.rglob("*")
                          if p.suffix in MODEL_EXTS and ".venv" not in p.parts
                          and not any(part.startswith(".") for part in p.parts))
        if method == "read_model":
            path = self.resolve(params["path"])
            return {"path": str(path), "code": path.read_text()}
        if method == "write_model":
            path = self.resolve(params["path"])
            if not self.inside(path):
                raise PermissionError(f"models can only be written inside {self.workspace}")
            if path.suffix not in MODEL_EXTS:
                raise ValueError(f"model files must end in {MODEL_EXTS}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(params["code"])
            self.watched[str(path)] = path.stat().st_mtime
            await self.broadcast({"event": "file_changed", "path": str(path), "by": source})
            return {"path": str(path), "bytes": len(params["code"])}
        if method == "focus":  # the AI says which model it's working on; the app follows
            ref = self.ref(params)
            await self.broadcast({"event": "focus", "model": ref, "by": source})
            return {"ok": True}

        ref = self.ref(params)
        if source == "mcp":  # let the app show what the AI is looking at
            await self.broadcast({"event": "focus", "model": ref, "by": source})
        if method == "build":
            return await self.call_worker("build", ref, checks=params.get("checks", True))
        if method == "meshes":
            return await self.call_worker("meshes", ref, quality=params.get("quality", "preview"))
        if method == "render":
            png = await self.call_worker("render", ref, views=params.get("views"),
                                         size=params.get("size", 420))
            return {"png_base64": base64.b64encode(png).decode()}
        if method == "check":
            return await self.call_worker("check", ref)
        if method == "topology":
            return await self.call_worker("topology", ref, body=params.get("body"),
                                          kind=params.get("kind", "faces"))
        if method == "selector":
            return await self.call_worker("selector", ref, body=params.get("body"),
                                          kind=params.get("kind", "face"),
                                          index=int(params["index"]))
        if method == "export":
            out = Path(params["out"]).expanduser()
            if not out.is_absolute():
                out = Path(ref["path"]).parent / out
            return await self.call_worker("export", ref, out=str(out), fmt=params.get("format"),
                                          force=params.get("force", False))
        raise ValueError(f"unknown method '{method}'")


def _version() -> str:
    from .. import __version__

    return __version__


def create_app(workspace: Path, token: str | None = None) -> tuple[Starlette, Hub]:
    hub = Hub(workspace, token or secrets.token_urlsafe(24))

    async def ws_endpoint(ws: WebSocket) -> None:
        if not secrets.compare_digest(ws.query_params.get("token", ""), hub.token):
            await ws.close(code=4401)
            return
        source = ws.query_params.get("client", "app")
        await ws.accept()
        hub.clients.add(ws)
        try:
            while True:
                msg = await ws.receive_json()
                asyncio.create_task(_reply(ws, msg, source))
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)

    async def _reply(ws: WebSocket, msg: dict[str, Any], source: str) -> None:
        mid = msg.get("id")
        try:
            result = await hub.handle(msg.get("method", ""), msg.get("params") or {}, source)
            reply = {"id": mid, "result": result}
        except WorkerError as e:
            reply = {"id": mid, "error": {"message": str(e), "kind": "worker"}}
        except Exception as e:
            reply = {"id": mid, "error": {"message": f"{type(e).__name__}: {e}"}}
        try:
            await ws.send_json(reply)
        except Exception:
            pass

    async def index(request) -> Any:
        page = UI_DIR / "index.html"
        if not page.exists():
            return HTMLResponse("<h1>Printwright engine is running</h1><p>The app UI isn't "
                                "built yet (cd app && npm run build).</p>")
        html = page.read_text().replace(
            "</head>", f"<script>window.PRINTWRIGHT_TOKEN={json.dumps(hub.token)};</script></head>")
        return HTMLResponse(html)

    async def health(request) -> Any:
        return JSONResponse({"ok": True})

    routes = [Route("/", index), Route("/health", health), WebSocketRoute("/ws", ws_endpoint)]
    if (UI_DIR / "assets").is_dir():
        routes.append(Mount("/assets", StaticFiles(directory=UI_DIR / "assets")))

    @contextlib.asynccontextmanager
    async def lifespan(app):
        watcher = asyncio.create_task(hub.watch_loop())
        # Warm the worker so the first real build is fast.
        warm = asyncio.create_task(asyncio.to_thread(
            hub.worker.call, "build", {"path": "__warmup__.py", "code":
                                       "from printwright import *\ndef model():\n"
                                       "    return Box(1, 1, 1)\n"}))
        try:
            yield
        finally:
            watcher.cancel()
            warm.cancel()
            hub.worker.close()

    app = Starlette(routes=routes, lifespan=lifespan)
    return app, hub


def write_state(port: int, token: str, workspace: Path) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({"port": port, "token": token, "pid": os.getpid(),
                                      "workspace": str(workspace)}))
    os.chmod(STATE_FILE, 0o600)


def read_state() -> dict[str, Any] | None:
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return None
