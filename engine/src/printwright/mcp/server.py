"""MCP server: lets Claude Code / Claude Desktop design printable parts with Printwright.

If the Printwright app/engine is running, tools go through it, so the app's preview follows
along live. Otherwise the engine runs headless inside this process.
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import json
import os
from importlib import resources
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import Image, MCPServer

from ..server.app import Hub, read_state

INSTRUCTIONS = """Printwright designs 3D-printable parts as Python (build123d) code.
Call get_api_docs first. Then: write_model -> render_views (look at it) -> fix ->
check_print -> export_model. Units are mm, Z is up, the bed is XY."""


class _Remote:
    """Talks to a running engine server over its WebSocket API."""

    def __init__(self, state: dict[str, Any]):
        self.url = f"ws://127.0.0.1:{state['port']}/ws?token={state['token']}&client=mcp"
        self.ws = None
        self.ids = itertools.count(1)
        self.lock = asyncio.Lock()

    async def call(self, method: str, params: dict[str, Any]) -> Any:
        import websockets

        async with self.lock:
            if self.ws is None:
                self.ws = await websockets.connect(self.url, max_size=64 * 1024 * 1024)
            mid = next(self.ids)
            await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
            while True:  # skip broadcast events until our reply arrives
                msg = json.loads(await self.ws.recv())
                if msg.get("id") == mid:
                    if "error" in msg:
                        raise RuntimeError(msg["error"]["message"])
                    return msg["result"]


class _Local:
    def __init__(self, workspace: Path):
        self.hub = Hub(workspace, token="local")

    async def call(self, method: str, params: dict[str, Any]) -> Any:
        return await self.hub.handle(method, params, "mcp")


_client: Any = None


async def _engine() -> Any:
    global _client
    if _client is None:
        state = read_state()
        if state:
            try:
                r = _Remote(state)
                await r.call("info", {})
                _client = r
            except Exception:
                _client = None
        if _client is None:
            ws = Path(os.environ.get("PRINTWRIGHT_WORKSPACE", Path.cwd()))
            _client = _Local(ws)
    return _client


def _model(path: str, params: dict | None, printer: str | None, material: str | None) -> dict:
    m: dict[str, Any] = {"path": path, "params": params or {}}
    if printer:
        m["printer"] = printer
    if material:
        m["material"] = material
    return {"model": m}


mcp = MCPServer("printwright", instructions=INSTRUCTIONS)


@mcp.tool()
def get_api_docs() -> str:
    """The Printwright modeling guide: API, selectors, hardware holes, fits, multi-colour,
    printability rules. Read this before writing a model."""
    return (resources.files("printwright") / "docs" / "llms.txt").read_text()


@mcp.tool()
async def list_models() -> str:
    """List model files in the workspace."""
    e = await _engine()
    info = await e.call("info", {})
    models = await e.call("list_models", {})
    return f"Workspace: {info['workspace']}\n" + ("\n".join(models) or "(no models yet)")


@mcp.tool()
async def read_model(path: str) -> str:
    """Read a model file's code. Paths are relative to the workspace or absolute."""
    e = await _engine()
    return (await e.call("read_model", {"path": path}))["code"]


@mcp.tool()
async def write_model(path: str, code: str, params: dict | None = None) -> str:
    """Write (create or replace) a model file, then build it and run print checks.
    Returns build errors with line numbers, part sizes and print-check findings."""
    e = await _engine()
    w = await e.call("write_model", {"path": path, "code": code})
    r = await e.call("build", _model(w["path"], params, None, None))
    return f"Wrote {w['path']}.\n" + r["summary"]


@mcp.tool()
async def build_model(path: str, params: dict | None = None, printer: str | None = None,
                      material: str | None = None) -> str:
    """Build a model (optionally with parameter overrides, e.g. {"width": 60}) and report
    sizes, parameters, warnings and print checks. printer: bambu_p1s, bambu_x1c, bambu_a1,
    bambu_a1_mini, generic_fdm. material: pla, petg, abs, tpu."""
    e = await _engine()
    r = await e.call("build", _model(path, params, printer, material))
    if not r["ok"]:
        return r["summary"]
    ps = ", ".join(f"{p['name']}={r['values'][p['name']]}" for p in r["params"]) or "none"
    return r["summary"] + f"\nParameters: {ps}"


@mcp.tool()
async def render_views(path: str, params: dict | None = None,
                       views: list[str] | None = None) -> list:
    """Render the model from several angles (default iso, front, right, top) so you can see
    it. Faces with print problems are painted orange. Other views: back, left, bottom,
    iso_back."""
    e = await _engine()
    m = _model(path, params, None, None)
    b = await e.call("build", {**m, "checks": False})
    if not b["ok"]:
        return [b["summary"]]
    r = await e.call("render", {**m, "views": views})
    return [Image(data=base64.b64decode(r["png_base64"]), format="png"), b["summary"]]


@mcp.tool()
async def list_faces(path: str, body: str | None = None, params: dict | None = None) -> str:
    """List a body's faces with type, area, centre, normal and a ready-to-use selector
    expression (assumes the shape variable is named `part`)."""
    e = await _engine()
    r = await e.call("topology", {**_model(path, params, None, None), "body": body,
                                  "kind": "faces"})
    if "error" in r:
        return r["error"]
    return f"Faces of '{r['body']}':\n" + "\n".join(
        f"[{f['index']}] {f['type']} area={f['area']} center={f['center']}"
        + (f" normal={f['normal']}" if "normal" in f else "") + f"  ->  {f['selector']}"
        for f in r["faces"])


@mcp.tool()
async def list_edges(path: str, body: str | None = None, params: dict | None = None) -> str:
    """List a body's edges with type, length, centre and a selector expression, for fillet()
    and chamfer()."""
    e = await _engine()
    r = await e.call("topology", {**_model(path, params, None, None), "body": body,
                                  "kind": "edges"})
    if "error" in r:
        return r["error"]
    return f"Edges of '{r['body']}':\n" + "\n".join(
        f"[{x['index']}] {x['type']} length={x['length']} center={x['center']}  ->  "
        f"{x['selector']}" for x in r["edges"])


@mcp.tool()
async def check_print(path: str, params: dict | None = None, printer: str | None = None,
                      material: str | None = None) -> str:
    """Run print checks (overhangs, wall thickness, cavities, bed contact, build volume,
    overlapping colours) for a printer and material."""
    e = await _engine()
    r = await e.call("check", _model(path, params, printer, material))
    return r["summary"]


@mcp.tool()
async def export_model(path: str, out: str, params: dict | None = None,
                       printer: str | None = None, material: str | None = None,
                       force: bool = False) -> str:
    """Export to .3mf (opens in Bambu Studio / OrcaSlicer as a project with colours on
    their filament slots), .stl or .step. Print checks run first; errors block the export
    unless force=true. Relative `out` paths are next to the model file."""
    e = await _engine()
    r = await e.call("export", {**_model(path, params, printer, material), "out": out,
                                "force": force})
    return r["summary"]


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
