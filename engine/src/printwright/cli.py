"""printwright command line.

  printwright serve [DIR] [--port 8765]   run the engine + app for a folder of models
  printwright mcp                         MCP server for Claude (stdio)
  printwright build FILE [-p k=v ...]     build and print a summary with print checks
  printwright export FILE OUT [-p k=v]    export .3mf / .stl / .step
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _params(items: list[str] | None) -> dict:
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        try:
            out[k] = json.loads(v)
        except ValueError:
            out[k] = v
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="printwright", description="CAD for 3D printing with AI")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("dir", nargs="?", default=".")
    s.add_argument("--port", type=int, default=8765)
    sub.add_parser("mcp")
    for name in ("build", "export"):
        c = sub.add_parser(name)
        c.add_argument("file")
        if name == "export":
            c.add_argument("out")
            c.add_argument("--force", action="store_true")
        c.add_argument("-p", "--param", action="append")
        c.add_argument("--printer", default="bambu_p1s")
        c.add_argument("--material", default="pla")
    a = ap.parse_args(argv)

    if a.cmd == "serve":
        import uvicorn

        from .server.app import create_app, write_state

        ws = Path(a.dir).resolve()
        app, hub = create_app(ws)
        write_state(a.port, hub.token, ws)
        print(f"Printwright: http://127.0.0.1:{a.port}/  (models in {ws})")
        uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")
        return 0
    if a.cmd == "mcp":
        from .mcp.server import main as mcp_main

        mcp_main()
        return 0

    from .engine import Engine, ModelRef

    ref = ModelRef.from_dict({"path": a.file, "params": _params(a.param),
                              "printer": a.printer, "material": a.material})
    e = Engine()
    if a.cmd == "build":
        r = e.build(ref)
        print(r["summary"])
        return 0 if r["ok"] else 1
    r = e.export(ref, a.out, force=a.force)
    print(r["summary"])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
