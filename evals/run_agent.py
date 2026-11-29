#!/usr/bin/env python3
"""Run an AI agent on every eval task and score what it builds.

For each task: make an empty models folder, point the LayerCAD MCP server at it, give
the agent the prompt, then score the model it saved (the first .py file in the folder).

    python evals/run_agent.py --agent "claude -p" --out evals/results/run.json

The agent command gets the prompt appended as its last argument and must have the
LayerCAD MCP server available (e.g. `layercad setup claude`). LAYERCAD_WORKSPACE is set
for each task so the agent's models land in that task's folder.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).parent
INSTRUCTION = ("Use the LayerCAD tools to design this part and save it as a model "
               "(write_model). Check it with check_print and fix problems before finishing. "
               "Request: ")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True, help='command, e.g. "claude -p"')
    ap.add_argument("--tasks", nargs="*", help="task ids (default: all)")
    ap.add_argument("--out", default=str(HERE / "results" / f"{time.strftime('%Y-%m-%d-%H%M')}.json"))
    ap.add_argument("--timeout", type=int, default=900)
    a = ap.parse_args()

    sys.path.insert(0, str(HERE.parent / "engine" / "src"))
    from layercad.evals import load_task, score

    tasks = sorted((HERE / "tasks").glob("*.toml"))
    if a.tasks:
        tasks = [t for t in tasks if t.stem in a.tasks]
    results = []
    for t in tasks:
        task = load_task(t)
        ws = Path(tempfile.mkdtemp(prefix=f"layercad-eval-{t.stem}-"))
        env = {**os.environ, "LAYERCAD_WORKSPACE": str(ws)}
        cmd = shlex.split(a.agent) + [INSTRUCTION + task["prompt"]]
        t0 = time.time()
        try:
            subprocess.run(cmd, env=env, cwd=ws, timeout=a.timeout,
                           capture_output=True, text=True)
        except subprocess.TimeoutExpired:
            pass
        models = sorted(ws.glob("*.py"))
        if not models:
            r = {"task": t.stem, "score": 0.0, "passed": [], "failed": ["no model saved"]}
        else:
            r = score(task, models[0]).to_dict()
        r["seconds"] = round(time.time() - t0, 1)
        r["workspace"] = str(ws)
        results.append(r)
        print(f"{t.stem:24s} {r['score']:5.0f}%  {r['seconds']:6.0f}s")
    overall = round(sum(r["score"] for r in results) / max(len(results), 1), 1)
    print(f"{'overall':24s} {overall:5.0f}%")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"agent": a.agent, "overall": overall,
                                       "results": results}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
