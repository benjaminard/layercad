"""layercad command line.

  layercad                         open the app (starts the engine if needed)
  layercad setup claude            connect LayerCAD to Claude Code and the Claude app
  layercad config [KEY [VALUE]]    show or change settings (workspace, printer, material)
  layercad build NAME [-p k=v]     build a model ("hook" or a path) and run print checks
  layercad export NAME [OUT]       export .3mf (default) / .stl / .step
  layercad serve [DIR]             run the engine without opening a browser
  layercad mcp                     MCP server on stdio (Claude starts this itself)
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

DEFAULT_PORT = 8765


def _params(items: list[str] | None) -> dict:
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        try:
            out[k] = json.loads(v)
        except ValueError:
            out[k] = v
    return out


def _find_model(name: str, workspace: Path) -> Path | None:
    """A path, or a model name in the models folder ("hook" -> ~/LayerCAD/hook.py)."""
    for cand in (Path(name), workspace / name, workspace / f"{name}.py"):
        if cand.is_file():
            return cand.resolve()
    return None


def running_server() -> dict | None:
    """The engine server that's already running, if it answers."""
    from .server.app import read_state

    st = read_state()
    if not st:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{st['port']}/health", timeout=1) as r:
            if r.status == 200:
                return st
    except OSError:
        pass
    return None


def app_url(port: int, model: str | None = None) -> str:
    url = f"http://127.0.0.1:{port}/"
    if model:
        url += "?" + urllib.parse.urlencode({"model": model})
    return url


def _free_port(start: int) -> int:
    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("no free port found")


def serve(workspace: Path, port: int | None = None, open_browser: bool = False,
          model: str | None = None) -> int:
    import uvicorn

    from .server.app import clear_state, create_app, write_state

    port = _free_port(port or DEFAULT_PORT)
    app, hub = create_app(workspace)
    write_state(port, hub.token, workspace)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                           log_level="warning"))
    if open_browser:
        def _open() -> None:
            while not server.started:
                time.sleep(0.05)
            webbrowser.open(app_url(port, model))
        threading.Thread(target=_open, daemon=True).start()
    print(f"LayerCAD is running at {app_url(port)}  (models in {workspace})")
    print("Press Ctrl-C to stop.")
    try:
        server.run()
    finally:
        clear_state(hub.token)
    return 0


def main(argv: list[str] | None = None) -> int:
    from . import __version__

    ap = argparse.ArgumentParser(prog="layercad",
                                 description="LayerCAD: CAD for 3D printing, built for AI")
    ap.add_argument("--version", action="version", version=f"layercad {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    o = sub.add_parser("open", help="open the app (default)")
    o.add_argument("model", nargs="?", help="model to show, e.g. hook.py")
    s = sub.add_parser("serve", help="run the engine without opening a browser")
    s.add_argument("dir", nargs="?")
    s.add_argument("--port", type=int)
    sub.add_parser("mcp", help="MCP server on stdio (Claude runs this)")
    st = sub.add_parser("setup", help="connect LayerCAD to other apps")
    st.add_argument("what", choices=["claude"])
    st.add_argument("--remove", action="store_true", help="disconnect instead")
    st.add_argument("--dry-run", action="store_true", help="show what would change")
    ev = sub.add_parser("eval", help="score a model against an eval task")
    ev.add_argument("task", help="evals/tasks/<id>.toml")
    ev.add_argument("model", help="the model file to score")
    c = sub.add_parser("config", help="show or change settings")
    c.add_argument("key", nargs="?")
    c.add_argument("value", nargs="?")
    for name in ("build", "export"):
        b = sub.add_parser(name)
        b.add_argument("file")
        if name == "export":
            b.add_argument("out", nargs="?", help="default: exports/<model>.<format> next to it")
            b.add_argument("--format", choices=["3mf", "stl", "step"], default=None)
            b.add_argument("--force", action="store_true")
        b.add_argument("-p", "--param", action="append")
        b.add_argument("--printer")
        b.add_argument("--material")
    a = ap.parse_args(argv)

    from . import config

    if a.cmd in (None, "open"):
        model = getattr(a, "model", None)
        st_ = running_server()
        if st_:
            webbrowser.open(app_url(st_["port"], model))
            print(f"LayerCAD is already running: {app_url(st_['port'])}")
            return 0
        return serve(config.workspace(), open_browser=True, model=model)
    if a.cmd == "serve":
        ws = Path(a.dir).resolve() if a.dir else config.workspace()
        return serve(ws, a.port)
    if a.cmd == "mcp":
        from .mcp.server import main as mcp_main

        mcp_main()
        return 0
    if a.cmd == "setup":
        from . import setup_claude

        changes = setup_claude.run(remove=a.remove, dry_run=a.dry_run)
        print(setup_claude.report(changes, a.remove, a.dry_run))
        return 0
    if a.cmd == "eval":
        from .evals import load_task, score

        r = score(load_task(a.task), a.model)
        print(r.summary())
        return 0 if not r.failed else 1
    if a.cmd == "config":
        if a.key and a.value is not None:
            try:
                config.set_value(a.key, a.value)
            except (KeyError, ValueError) as e:
                print(e, file=sys.stderr)
                return 1
        cfg = config.load()
        keys = [a.key] if a.key else list(cfg)
        for k in keys:
            print(f"{k} = {cfg.get(k)}")
        print(f"(settings file: {config.config_path()})", file=sys.stderr)
        return 0

    from .engine import Engine, ModelRef

    model_file = _find_model(a.file, config.workspace())
    if model_file is None:
        print(f"No model '{a.file}' here or in {config.workspace()}. "
              "Run `layercad` to see your models.", file=sys.stderr)
        return 1
    ref = ModelRef.from_dict({"path": str(model_file), "params": _params(a.param),
                              "printer": a.printer, "material": a.material})
    e = Engine()
    if a.cmd == "build":
        r = e.build(ref)
        print(r["summary"])
        return 0 if r["ok"] else 1
    fmt = a.format or (Path(a.out).suffix.lstrip(".") if a.out else "3mf")
    out = a.out or str(model_file.parent / "exports" / f"{model_file.stem}.{fmt}")
    r = e.export(ref, out, fmt, force=a.force)
    print(r["summary"])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
