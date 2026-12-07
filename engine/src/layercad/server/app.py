"""The engine server: one API that both the app and the AI (via MCP) talk to.

Runs on localhost. Every connection must present the session token from
~/.layercad/server.json (the app gets it embedded in its page), so other websites
open in your browser can't reach the engine and run code. Requests must also name the
engine by a local host name (127.0.0.1, localhost, ::1), and browser WebSockets must come
from a local page: otherwise a website could point its own domain at 127.0.0.1 (DNS
rebinding), read the page that carries the token and take over the engine.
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
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from ..config import home, ui_dir
from ..config import load as load_config
from ..profiles import materials, printers
from .pool import Worker, WorkerError

MODEL_EXTS = (".py", ".scad")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _hostname(value: str) -> str:
    """'127.0.0.1:8765' -> '127.0.0.1', '[::1]:80' -> '::1', 'http://localhost:5173' -> 'localhost'."""
    try:
        return (urlsplit(value if "//" in value else f"//{value}").hostname or "").lower()
    except ValueError:
        return ""


class LocalOnly:
    """Refuse requests that don't name the engine by a local host name, and WebSockets
    opened by pages from anywhere else. Clients without an Origin (the MCP server, tests)
    still need the token."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] in ("http", "websocket"):
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            origin = headers.get("origin")
            if (_hostname(headers.get("host", "")) not in LOCAL_HOSTS
                    or (scope["type"] == "websocket" and origin is not None
                        and _hostname(origin) not in LOCAL_HOSTS)):
                if scope["type"] == "http":
                    await PlainTextResponse("forbidden host", status_code=403)(scope, receive, send)
                else:
                    await receive()  # websocket.connect
                    await send({"type": "websocket.close", "code": 4403})
                return
        await self.app(scope, receive, send)


class Hub:
    def __init__(self, workspace: Path, token: str):
        self.workspace = workspace.resolve()
        self.token = token
        self.worker = Worker(writable=[self.workspace])
        self.clients: set[WebSocket] = set()
        self.app_clients: set[WebSocket] = set()  # the app's own windows (for app_snapshot)
        self.snapshots: dict[str, asyncio.Future] = {}
        self.watched: dict[str, float] = {}
        self.known: dict[str, str] = {}  # last contents seen, to version outside edits

    # --- helpers -------------------------------------------------------------------------
    def resolve(self, p: str) -> Path:
        path = Path(p).expanduser()
        if not path.is_absolute():
            path = self.workspace / path
        return path.resolve()

    def resolve_model(self, p: str) -> Path:
        """Like resolve(), but "hook" means hook.py in the workspace."""
        path = Path(p)
        if path.suffix == "":
            path = path.with_suffix(".py")
        return self.resolve(str(path))

    def inside(self, path: Path) -> bool:
        return path == self.workspace or self.workspace in path.parents

    def ref(self, params: dict[str, Any]) -> dict[str, Any]:
        r = dict(params.get("model") or {})
        if "path" not in r:
            raise ValueError("missing model.path")
        r["path"] = str(self.resolve_model(r["path"]))
        if not Path(r["path"]).exists() and not r.get("code"):
            raise FileNotFoundError(f"no model '{params['model']['path']}' in {self.workspace}; "
                                    "use list_models to see what exists")
        self.watch(r["path"])
        return r

    def watch(self, path: str) -> None:
        if path not in self.watched and Path(path).exists():
            self.watched[path] = Path(path).stat().st_mtime
            self.known[path] = Path(path).read_text()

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
                    new = Path(path).read_text()
                    prev = self.known.get(path)
                    if prev is not None and prev != new:
                        from ..history import save_content

                        save_content(Path(path), prev, "external")
                    self.known[path] = new
                    await self.broadcast({"event": "file_changed", "path": path})

    async def _import_file(self, params: dict[str, Any], source: str) -> dict[str, Any]:
        """Copy an STL/3MF/OBJ/STEP into imports/ and create a model that loads it."""
        import re

        from ..lib.remix import MESH_TYPES, STEP_TYPES
        from ..lib.trace import PHOTO_TYPES

        filename = Path(params["filename"]).name
        ext = Path(filename).suffix.lower()
        if ext not in MESH_TYPES + STEP_TYPES + PHOTO_TYPES:
            raise ValueError(f"can't import {ext or 'that'} files; use STL, 3MF, OBJ or STEP "
                             "(or a JPG/PNG/HEIC photo of objects on paper, for a fitted bin)")
        data = base64.b64decode(params["data_base64"])
        if len(data) > 200 * 1024 * 1024:
            raise ValueError("file is over 200 MB")
        stem = re.sub(r"[^A-Za-z0-9_]+", "_", Path(filename).stem).strip("_").lower() or "model"
        name = re.sub(r"[^A-Za-z0-9_]+", "_", params.get("name") or stem).strip("_") or stem
        dest = self.workspace / "imports" / f"{stem}{ext}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        if ext in PHOTO_TYPES:
            from ..lib.scan import is_rig_photo, scan_bin_model

            more = []          # the scan rig's other photos, dropped together
            for extra in params.get("more") or []:
                fn = Path(extra["filename"]).name
                if Path(fn).suffix.lower() not in PHOTO_TYPES:
                    raise ValueError(f"{fn} isn't a photo; drop only the rig photos together")
                d = self.workspace / "imports" / fn
                d.write_bytes(base64.b64decode(extra["data_base64"]))
                more.append(d)
            if more or await asyncio.to_thread(is_rig_photo, dest):
                # photos from the scan rig: outlines and heights, nothing to measure
                h = params.get("height")
                r = await asyncio.to_thread(scan_bin_model, self.workspace, [dest, *more],
                                            name,
                                            height=float(h) if h and not more else None)
                self.watch(str(self.workspace / r["model"]))
                await self.broadcast({"event": "file_changed",
                                      "path": str(self.workspace / r["model"]), "by": source})
                return {**r, "file": str(dest)}
            # a photo of objects on paper: trace them, write a model for a fitted bin
            from ..lib.trace import photo_bin_model

            r = await asyncio.to_thread(photo_bin_model, self.workspace, dest, f"{name}_bin",
                                        paper=params.get("paper") or "letter",
                                        height=float(params.get("height") or 20))
            self.watch(str(self.workspace / r["model"]))
            await self.broadcast({"event": "file_changed", "path": str(self.workspace / r["model"]),
                                  "by": source})
            return {**r, "file": str(dest)}
        model = self.workspace / f"{name}.py"
        n = 2
        while model.exists():
            model = self.workspace / f"{name}_{n}.py"
            n += 1
        kind = "an editable solid (STEP)" if ext in STEP_TYPES else "a mesh"
        n_parts = 1
        if ext not in STEP_TYPES:
            def _count() -> int:
                from ..lib.remix import remix_parts

                return len(remix_parts(dest))
            try:
                n_parts = await asyncio.to_thread(_count)
            except Exception:
                n_parts = 1
        head = f'"""Remix of {filename} ({kind}). Credit the original author if you share it."""'
        if n_parts > 1:
            body = f'''
def model():
    # {n_parts} separate parts, each its own object on the plate, named as in the file.
    parts = remix_parts("imports/{dest.name}")
    # Change one by name, e.g.:
    #   parts["Part 1"] -= parts["Part 1"].at("+Z") * hole(d=5, depth=4)
    return Scene(*(Body(m, name=n, group=n) for n, m in parts.items()))
'''
        else:
            body = f'''
def model():
    part = remix("imports/{dest.name}")
    # Make your changes here, e.g.:
    #   part -= part.at("+Z") * hole(d=5, depth=4)      (meshes: place with part.at(side))
    #   part = part.resized(z=40)                        (meshes: scale to a size)
    return Scene(Body(part, name="{name}"))
'''
        model.write_text(f"{head}\nfrom layercad import *\n\n{body}")
        self.watch(str(model))
        await self.broadcast({"event": "file_changed", "path": str(model), "by": source})
        return {"model": str(model.relative_to(self.workspace)), "file": str(dest)}

    async def _calibration(self, method: str, params: dict[str, Any], source: str) -> dict:
        """Fit calibration: status (+ the gauge model), save three gauge readings, reset."""
        from .. import calibration
        from ..profiles import make_profile

        cfg = load_config()
        printer = params.get("printer") or cfg["printer"]
        material = params.get("material") or cfg["material"]
        nozzle = make_profile(printer, material, params.get("nozzle")).nozzle
        if method == "calibrate":
            calibration.save(printer, material, nozzle, params["press"], params["sliding"],
                             params["loose"])
        elif method == "calibration_reset":
            calibration.reset(printer, material, nozzle)
        if method != "calibration":
            await self.broadcast({"event": "calibration_changed", "by": source})
        prof = make_profile(printer, material, nozzle)
        return {"printer": prof.printer.name, "material": prof.material.name,
                "nozzle": prof.nozzle, "measured": prof.calibrated_on or None,
                "fits": {k: prof.fit(k) for k in ("press", "snug", "sliding", "loose",
                                                  "print_in_place")},
                "gauge_model": calibration.gauge_model(self.workspace),
                "gauge_labels": [round(g * 100) for g in calibration.GAUGE_GAPS]}

    async def call_worker(self, method: str, ref: dict[str, Any], **kw) -> Any:
        return await asyncio.to_thread(self.worker.call, method, ref, **kw)

    # --- the API -------------------------------------------------------------------------
    async def handle(self, method: str, params: dict[str, Any], source: str) -> Any:
        if method == "info":
            cfg = load_config()
            return {"workspace": str(self.workspace), "version": _version(),
                    "printer": cfg["printer"], "material": cfg["material"],
                    "support_free": bool(cfg["support_free"])}
        if method == "profiles":
            return {
                "printers": {k: {"name": v.name, "build_volume": list(v.build_volume),
                                 "nozzles": list(v.nozzles), "slicer": v.slicer} for k, v in printers().items()},
                "materials": {k: {"name": v.name, "max_overhang_deg": v.max_overhang_deg}
                              for k, v in materials().items()},
            }
        if method == "list_models":
            return sorted(str(p.relative_to(self.workspace)) for p in self.workspace.rglob("*")
                          if p.suffix in MODEL_EXTS and ".venv" not in p.parts
                          and not any(part.startswith(".") for part in p.parts))
        if method == "read_model":
            path = self.resolve_model(params["path"])
            return {"path": str(path), "code": path.read_text()}
        if method == "write_model":
            path = self.resolve_model(params["path"])
            if not self.inside(path):
                raise PermissionError(f"models can only be written inside {self.workspace}")
            if path.suffix not in MODEL_EXTS:
                raise ValueError(f"model files must end in {MODEL_EXTS}")
            from ..history import write as write_versioned

            write_versioned(path, params["code"], source, params.get("note", ""))
            self.watched[str(path)] = path.stat().st_mtime
            self.known[str(path)] = params["code"]
            await self.broadcast({"event": "file_changed", "path": str(path), "by": source})
            return {"path": str(path), "bytes": len(params["code"])}
        if method == "import_file":
            return await self._import_file(params, source)
        if method in ("history", "history_read", "restore"):
            from .. import history

            path = self.resolve_model(params["path"])
            if method == "history":
                return {"path": str(path), "versions": history.versions(path)}
            if method == "history_read":
                return {"code": history.read(path, params["version"])}
            if not self.inside(path):
                raise PermissionError(f"models can only be written inside {self.workspace}")
            code = history.restore(path, params["version"])
            self.watched[str(path)] = path.stat().st_mtime
            self.known[str(path)] = code
            await self.broadcast({"event": "file_changed", "path": str(path), "by": source})
            return {"path": str(path), "restored": params["version"], "bytes": len(code)}
        if method in ("calibration", "calibrate", "calibration_reset"):
            return await self._calibration(method, params, source)
        if method == "app_snapshot":  # what the app shows right now (picture + state)
            if not self.app_clients:
                raise RuntimeError("The LayerCAD app isn't open, so there's nothing to look at. "
                                   "Use render_views for pictures of a model, or open_in_app.")
            rid = secrets.token_hex(6)
            fut = asyncio.get_running_loop().create_future()
            self.snapshots[rid] = fut
            for ws in list(self.app_clients):
                try:
                    await ws.send_json({"event": "snapshot_request", "id": rid,
                                        "view": params.get("view")})
                except Exception:
                    self.app_clients.discard(ws)
            try:
                return await asyncio.wait_for(fut, 20)
            except asyncio.TimeoutError:
                raise RuntimeError("The app didn't answer in time (is its window minimized?)") from None
            finally:
                self.snapshots.pop(rid, None)
        if method == "snapshot_reply":
            fut = self.snapshots.get(params.get("id", ""))
            if fut is not None and not fut.done():
                fut.set_result({"png_base64": params.get("png_base64", ""),
                                "state": params.get("state", {})})
            return {"ok": True}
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
            return await self.call_worker("meshes", ref, quality=params.get("quality", "preview"),
                                          layout=params.get("layout", "printed"))
        if method == "render":
            png = await self.call_worker("render", ref, views=params.get("views"),
                                         size=params.get("size", 420),
                                         layout=params.get("layout", "designed"))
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
        if method == "support_free":
            res = await self.call_worker("support_free", ref)
            if params.get("apply") and res.get("code"):
                path = Path(ref["path"])
                if not self.inside(path):
                    raise PermissionError(f"models can only be written inside {self.workspace}")
                from ..history import write as write_versioned

                write_versioned(path, res["code"], "support_free", "Make support-free")
                self.watched[str(path)] = path.stat().st_mtime
                self.known[str(path)] = res["code"]
                await self.broadcast({"event": "file_changed", "path": str(path),
                                      "by": source})
                res["applied"] = True
            return res
        if method == "export":
            fmt = params.get("format") or "3mf"
            out = Path(params.get("out") or f"exports/{Path(ref['path']).stem}.{fmt}").expanduser()
            if not out.is_absolute():
                out = Path(ref["path"]).parent / out
            return await self.call_worker("export", ref, out=str(out), fmt=params.get("format"),
                                          force=params.get("force", False),
                                          slice=params.get("slice", False),
                                          timeout=600 if params.get("slice") else 120)
        if method == "open_in_slicer":  # export the 3MF and open it, ready to print
            from ..opener import open_in_slicer

            out = Path(ref["path"]).parent / "exports" / f"{Path(ref['path']).stem}.3mf"
            res = await self.call_worker("export", ref, out=str(out), fmt="3mf",
                                         force=params.get("force", False))
            if res["ok"]:
                slicer = params.get("slicer") or \
                    printers()[res["checks"]["profile"]["printer"]].slicer
                res["opened_in"] = open_in_slicer(res["exported"], slicer)
            return res
        if method == "strength":
            return await self.call_worker("strength", ref, picture=params.get("picture", False),
                                          timeout=300)
        if method == "publish":
            out = Path(ref["path"]).parent / "exports" / f"{Path(ref['path']).stem}-publish"
            return await self.call_worker("publish", ref, out=str(out),
                                          listing=params.get("listing"), timeout=600)
        if method == "fits":
            return await self.call_worker("fits", ref)
        if method == "sweep":
            return await self.call_worker("sweep", ref, timeout=400)
        if method == "slice":  # big kits take a while: one slicer run per piece
            return await self.call_worker("slice", ref, timeout=600)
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
        if source == "app":
            hub.app_clients.add(ws)
        try:
            while True:
                msg = await ws.receive_json()
                asyncio.create_task(_reply(ws, msg, source))
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)
            hub.app_clients.discard(ws)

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
        ui = ui_dir()
        page = ui / "index.html" if ui else None
        if page is None:
            return HTMLResponse("<h1>LayerCAD engine is running</h1><p>The app UI isn't "
                                "built yet (cd app && npm run build).</p>")
        html = page.read_text().replace(
            "</head>", f"<script>window.LAYERCAD_TOKEN={json.dumps(hub.token)};</script></head>")
        # never cached: the page carries this session's token, which changes every start
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    async def health(request) -> Any:
        return JSONResponse({"ok": True})

    async def files(request) -> Any:
        """Images from the models folder (trace check images), for the app to show."""
        if not secrets.compare_digest(request.query_params.get("token", ""), hub.token):
            return PlainTextResponse("forbidden", status_code=403)
        p = (hub.workspace / request.path_params["path"]).resolve()
        if (not str(p).startswith(str(hub.workspace.resolve()) + os.sep) or not p.is_file()
                or p.suffix.lower() not in (".png", ".jpg", ".jpeg")):
            return PlainTextResponse("not found", status_code=404)
        return FileResponse(p, headers={"Cache-Control": "no-store"})

    routes = [Route("/", index), Route("/health", health), Route("/files/{path:path}", files),
              WebSocketRoute("/ws", ws_endpoint)]
    ui = ui_dir()
    if ui and (ui / "assets").is_dir():
        routes.append(Mount("/assets", StaticFiles(directory=ui / "assets")))

    @contextlib.asynccontextmanager
    async def lifespan(app):
        watcher = asyncio.create_task(hub.watch_loop())
        # Warm the worker so the first real build is fast.
        warm = asyncio.create_task(asyncio.to_thread(
            hub.worker.call, "build", {"path": "__warmup__.py", "code":
                                       "from layercad import *\ndef model():\n"
                                       "    return Box(1, 1, 1)\n"}))
        try:
            yield
        finally:
            watcher.cancel()
            warm.cancel()
            hub.worker.close()
            clear_state(hub.token)  # here, not after server.run(): SIGTERM may skip that

    app = Starlette(routes=routes, lifespan=lifespan, middleware=[Middleware(LocalOnly)])
    return app, hub


def state_file() -> Path:
    return home() / "server.json"


def write_state(port: int, token: str, workspace: Path) -> None:
    STATE_FILE = state_file()
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    st = {"port": port, "token": token, "pid": os.getpid(), "workspace": str(workspace)}
    if os.environ.get("LAYERCAD_DESKTOP_APP"):  # started by LayerCAD.app: show its window
        st["desktop_app"] = os.environ["LAYERCAD_DESKTOP_APP"]
    STATE_FILE.write_text(json.dumps(st))
    os.chmod(STATE_FILE, 0o600)


def clear_state(token: str) -> None:
    """Remove server.json if it still describes this server."""
    st = read_state()
    if st and st.get("token") == token:
        state_file().unlink(missing_ok=True)


def read_state() -> dict[str, Any] | None:
    try:
        return json.loads(state_file().read_text())
    except (OSError, ValueError):
        return None
