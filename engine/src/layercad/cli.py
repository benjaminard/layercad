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
import os
import socket
import subprocess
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


def desktop_app() -> Path | None:
    """The installed LayerCAD.app (macOS), if any: the one this Python runs inside, or
    one in /Applications or ~/Applications."""
    if sys.platform != "darwin" or os.environ.get("LAYERCAD_NO_DESKTOP"):
        return None
    exe = Path(sys.executable).resolve()
    for parent in exe.parents:
        if parent.suffix == ".app":
            return parent
    for d in (Path("/Applications"), Path.home() / "Applications"):
        if (d / "LayerCAD.app").exists():
            return d / "LayerCAD.app"
    return None


def focus_model(st: dict, model: str) -> None:
    """Tell the running app to show a model."""
    import asyncio

    from .mcp.server import _Remote

    async def go() -> None:
        r = _Remote(st, client="open")
        await r.call("focus", {"model": {"path": model, "params": {}}})
        await r.ws.close()

    try:
        asyncio.run(go())
    except Exception:
        pass


def show(st: dict, model: str | None = None) -> None:
    """Bring the running app forward: the desktop window if it's installed (never a browser
    then), else a browser tab."""
    # The app window shows whichever engine is running, so prefer it whenever it's
    # installed, even for an engine started from a terminal.
    app = st.get("desktop_app") if st.get("desktop_app") and Path(st["desktop_app"]).exists() \
        else desktop_app()
    if app:
        if model:
            focus_model(st, model)
        subprocess.Popen(["open", str(app)])
    else:
        webbrowser.open(app_url(st["port"], model))


def launch(model: str | None = None) -> dict | None:
    """Start the app in the background (the desktop app if installed, else the engine
    with a browser) and wait until it answers. Returns its state, or None if slow."""
    app = desktop_app()
    if app:
        subprocess.Popen(["open", str(app)])
    else:
        cmd = [sys.executable, "-m", "layercad.cli", "open", *([model] if model else [])]
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    for _ in range(120):
        time.sleep(0.25)
        st = running_server()
        if st:
            if app and model:
                focus_model(st, model)
            return st
    return None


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
    parent = os.environ.get("LAYERCAD_PARENT_PID")
    if parent:  # started by LayerCAD.app: stop if the app dies without stopping us
        def _watch() -> None:
            while True:
                time.sleep(1)
                try:
                    os.kill(int(parent), 0)
                except OSError:
                    server.should_exit = True
                    return
        threading.Thread(target=_watch, daemon=True).start()
    print(f"LayerCAD is running at {app_url(port)}  (models in {workspace})")
    print("Press Ctrl-C to stop.")
    try:
        server.run()
    finally:
        clear_state(hub.token)
    return 0


def _calibrate(a, config) -> int:
    from . import calibration
    from .profiles import make_profile

    cfg = config.load()
    printer, material = a.printer or cfg["printer"], a.material or cfg["material"]
    prof = make_profile(printer, material, a.nozzle)
    where = f"{prof.printer.name}, {prof.material.name}, {prof.nozzle:g} mm nozzle"
    if a.reset:
        done = calibration.reset(printer, material, prof.nozzle)
        print(f"{'Back to the default fits' if done else 'Nothing to reset'} for {where}.")
        return 0
    given = [a.press, a.sliding, a.loose]
    if any(v is not None for v in given):
        if any(v is None for v in given):
            print("Give all three: --press N --sliding N --loose N (the numbers on the gauge).",
                  file=sys.stderr)
            return 1
        try:
            e = calibration.save(printer, material, prof.nozzle, *given)
        except ValueError as err:
            print(err, file=sys.stderr)
            return 1
        print(f"Saved your fits for {where}:")
        for k in ("press", "snug", "sliding", "loose", "print_in_place"):
            print(f"  {k:15s} {e[k]:.2f} mm gap per side")
        print("Every model now uses these for this printer, material and nozzle.")
        return 0
    name = calibration.gauge_model(config.workspace())
    print(f"Fits for {where}: " + (f"measured on {prof.calibrated_on}." if prof.calibrated_on
                                    else "the defaults (not measured yet)."))
    for k in ("press", "snug", "sliding", "loose", "print_in_place"):
        print(f"  {k:15s} {prof.fit(k):.2f} mm")
    print(f"""
To measure them:
  1. Print the fit gauge: layercad export {name}   (it's {name}.py in your models folder)
  2. Try the peg in each hole. The numbers are the gap in hundredths of a mm.
  3. layercad calibrate --press N --sliding N --loose N
       press:   the first hole the peg goes into at all (pushed hard)
       sliding: the first hole it slides into by hand, smoothly
       loose:   the first hole where it wobbles or drops through""")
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
    cal = sub.add_parser("calibrate", help="measure your printer's real fits with the fit gauge")
    cal.add_argument("--press", type=float, help="first hole the peg goes into at all")
    cal.add_argument("--sliding", type=float, help="first hole it slides into smoothly")
    cal.add_argument("--loose", type=float, help="first hole where it wobbles")
    cal.add_argument("--printer")
    cal.add_argument("--material")
    cal.add_argument("--nozzle", type=float)
    cal.add_argument("--reset", action="store_true", help="go back to the default fits")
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
            b.add_argument("--no-slice", action="store_true",
                           help="skip the slicer check (print time and filament)")
        b.add_argument("-p", "--param", action="append")
        b.add_argument("--printer")
        b.add_argument("--material")
    a = ap.parse_args(argv)

    from . import config

    if a.cmd in (None, "open"):
        model = getattr(a, "model", None)
        st_ = running_server()
        if st_:
            show(st_, model)
            print("LayerCAD is already running.")
            return 0
        app = desktop_app()
        if app:  # also when this Python is the app's own: the app starts the engine (`serve`)
            launch(model)
            print(f"Opened {app}")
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
        from .evals import load_task, score_sandboxed

        r = score_sandboxed(load_task(a.task), a.model)
        print(r.summary())
        return 0 if not r.failed else 1
    if a.cmd == "calibrate":
        return _calibrate(a, config)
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

    from .server.pool import Worker, WorkerError

    model_file = _find_model(a.file, config.workspace())
    if model_file is None:
        print(f"No model '{a.file}' here or in {config.workspace()}. "
              "Run `layercad` to see your models.", file=sys.stderr)
        return 1
    ref = {"path": str(model_file.resolve()), "params": _params(a.param),
           "printer": a.printer, "material": a.material}
    writable = [model_file.resolve().parent]
    if a.cmd == "export":
        fmt = a.format or (Path(a.out).suffix.lstrip(".") if a.out else "3mf")
        out = Path(a.out or model_file.parent / "exports" / f"{model_file.stem}.{fmt}").resolve()
        writable.append(out.parent)
    # Model code runs in the sandboxed worker here too, as it does in the app.
    worker = Worker(writable=writable)
    try:
        if a.cmd == "build":
            r = worker.call("build", ref)
        else:
            r = worker.call("export", ref, timeout=900, out=str(out), fmt=fmt, force=a.force,
                            slice=not a.no_slice)
    except WorkerError as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        worker.close()
    print(r["summary"])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
