#!/usr/bin/env python3
"""Run an AI agent on every eval task and score what it builds.

For each task: an empty models folder and its own LayerCAD home (so a LayerCAD app you have
open is never touched), the prompt to the agent, then a score for the model it saved.

    uv run --project engine python evals/run_agent.py                        # Claude Code
    uv run --project engine python evals/run_agent.py --model sonnet --tasks funnel key_tag
    uv run --project engine python evals/run_agent.py --agent "my-agent --mcp {mcp_config}"
    ... --compare evals/results/earlier.json                                 # what changed

A custom agent command gets the prompt as its last argument; {mcp_config} becomes the path of
an MCP config file that starts this checkout's LayerCAD for the task. Every task is a whole
design session: a full run uses a lot of tokens, so try a few with --tasks first.
"""

from __future__ import annotations

import argparse
import json
import re
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).parent
INSTRUCTION = ("Use the LayerCAD tools to design this part and save it as a model "
               "(write_model). Check it with check_print and fix problems before finishing. "
               "Request: ")


# The agent must not open windows on the machine that runs the evals.
NO_WINDOWS = "mcp__layercad__open_in_app,mcp__layercad__open_in_slicer"


def find_claude() -> str:
    exe = shutil.which("claude")
    if exe:
        return exe
    apps = sorted((Path.home() / "Library/Application Support/Claude/claude-code").glob(
        "*/*/claude.app/Contents/MacOS/claude"), key=lambda p: p.stat().st_mtime)
    if not apps:
        sys.exit("The claude command isn't installed; pass --agent with another agent.")
    return str(apps[-1])


def claude_command(model: str | None) -> list[str]:
    return [find_claude(), "-p", "--mcp-config", "{mcp_config}", "--strict-mcp-config",
            "--allowedTools=mcp__layercad__*", f"--disallowedTools={NO_WINDOWS}",
            "--output-format", "stream-json", "--verbose", *(["--model", model] if model else [])]


def prepare(root: Path) -> tuple[Path, dict[str, str], Path]:
    """A models folder, the environment and the MCP config for one task."""
    ws, home = root / "models", root / "home"
    ws.mkdir()
    home.mkdir()
    (home / "config.toml").write_text(f"workspace = {json.dumps(str(ws))}\n")
    env = {"LAYERCAD_HOME": str(home), "LAYERCAD_WORKSPACE": str(ws),
           "LAYERCAD_NO_DESKTOP": "1"}
    cfg = root / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"layercad": {
        "command": sys.executable, "args": ["-m", "layercad.cli", "mcp"], "env": env}}}))
    return ws, env, cfg


LIMIT = re.compile(r"(hit|reached) your [^\"]*?limit[^\"]*")
BUILD_ERROR = re.compile(r"^(Saved \S+\.\n)?(runtime|syntax) error|^(Saved \S+\.\n)?\w+Error: ")


def read_transcript(out: str) -> tuple[dict, int, list[str]]:
    """Claude Code's stream-json output: the final result, the number of LayerCAD tool
    calls and the errors those calls returned (where the agent struggled, even if it got
    there in the end). Other agents' output gives an empty result."""
    said: dict = {}
    calls, errors = 0, []
    ours: set = set()             # LayerCAD's tool calls (other tools' refusals aren't ours)
    for line in out.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("type") == "result":
            said = ev
        msg = ev.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        for c in content if isinstance(content, list) else []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_use" and c.get("name", "").startswith("mcp__layercad"):
                calls += 1
                ours.add(c.get("id"))
            if c.get("type") == "tool_result" and c.get("tool_use_id") in ours:
                body = c.get("content")
                if isinstance(body, list):
                    body = " ".join(b.get("text", "") for b in body if isinstance(b, dict))
                body = str(body)
                # a tool error, or a model that didn't build (reported as plain text)
                if c.get("is_error") or BUILD_ERROR.search(body):
                    errors.append(body[:400])
    return said, calls, errors


def pick_models(ws: Path, answer: str) -> list[Path]:
    """The model the agent handed over: the one its final answer names first (agents also
    save scratch models to test things, and may mention them later), else the last saved."""
    saved = sorted(ws.glob("*.py"), key=lambda f: f.stat().st_mtime, reverse=True)
    def first(pattern: str) -> dict:
        return {m: re.search(pattern.format(re.escape(m.stem)), answer) for m in saved}

    # written as a name (`jar_lid`, 'jar_lid'), else as a plain word ("your jar" is not a name)
    at = first(r"[`'\"]{}[`'\"]")
    if not any(at.values()):
        at = first(r"\b{}\b")
    named = sorted((m for m in saved if at[m]), key=lambda m: at[m].start())  # first named
    return named + [m for m in saved if m not in named]


def add_files(task: dict, ws: Path) -> None:
    """The files a task starts from, in the models folder's imports/."""
    if task.get("files"):
        (ws / "imports").mkdir(exist_ok=True)
        for name in task["files"]:
            shutil.copy(HERE / "fixtures" / name, ws / "imports" / name)


def compare(old: dict, new: dict) -> list[str]:
    before = {r["task"]: r["score"] for r in old["results"]}
    rows = [(r["task"], before[r["task"]], r["score"]) for r in new["results"]
            if r["task"] in before and before[r["task"]] != r["score"]]
    return [f"{t:24s} {a:5.0f}% -> {b:3.0f}%" for t, a, b in rows] or ["no task's score changed"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", help="agent command (default: Claude Code)")
    ap.add_argument("--model", help="model for Claude Code, e.g. sonnet")
    ap.add_argument("--compare", help="an earlier results file to compare with")
    ap.add_argument("--tasks", nargs="*", help="task ids (default: all)")
    ap.add_argument("--out", default=str(HERE / "results" / f"{time.strftime('%Y-%m-%d-%H%M')}.json"))
    ap.add_argument("--timeout", type=int, default=900)
    a = ap.parse_args()

    agent = shlex.split(a.agent) if a.agent else claude_command(a.model)
    from layercad.evals import load_task, score_sandboxed

    tasks = sorted((HERE / "tasks").glob("*.toml"))
    if a.tasks:
        unknown = set(a.tasks) - {t.stem for t in tasks}
        if unknown:
            sys.exit(f"no such task: {', '.join(sorted(unknown))}")
        tasks = [t for t in tasks if t.stem in a.tasks]
    earlier = json.loads(Path(a.compare).read_text()) if a.compare else None
    results = []
    for t in tasks:
        task = load_task(t)
        root = Path(tempfile.mkdtemp(prefix=f"layercad-eval-{t.stem}-"))
        ws, env, cfg = prepare(root)
        add_files(task, ws)
        cmd = [c.replace("{mcp_config}", str(cfg)) for c in agent] + [INSTRUCTION + task["prompt"]]
        t0 = time.time()
        said: dict = {}
        calls, errors = 0, []
        note = None
        try:
            # run as a clean session: not a child of whatever Claude Code session started this
            base = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_CODE_")}
            p = subprocess.run(cmd, env={**base, **env}, cwd=ws, timeout=a.timeout,
                               capture_output=True, text=True, stdin=subprocess.DEVNULL)
            (root / "agent.log").write_text(p.stdout + "\n--- stderr ---\n" + p.stderr)
            if p.returncode and "Not logged in" in p.stdout + p.stderr:
                sys.exit("Claude Code isn't logged in, so nothing was scored. Run this once in a "
                         f"terminal, then /login:\n  {shlex.quote(cmd[0])}")
            if p.returncode and LIMIT.search(p.stdout + p.stderr):
                print(f"Stopped at {t.stem}: the Claude plan's usage limit was reached "
                      f"({LIMIT.search(p.stdout + p.stderr)[0]}). Scored only the tasks that "
                      "ran; run the rest later with --tasks.")
                break
            if p.returncode:
                note = f"the agent exited with {p.returncode}: {(p.stderr or p.stdout)[-300:]}"
            said, calls, errors = read_transcript(p.stdout)
        except subprocess.TimeoutExpired:
            note = f"the agent ran out of time ({a.timeout} s)"
        models = pick_models(ws, said.get("result", "") if isinstance(said, dict) else "")
        if not models:
            r = {"task": t.stem, "score": 0.0, "passed": [], "failed": ["no model saved"]}
        else:
            r = score_sandboxed(task, models[0]).to_dict()
        r["seconds"] = round(time.time() - t0, 1)
        r["workspace"] = str(root)
        if note:
            r["note"] = note
        if isinstance(said, dict) and "total_cost_usd" in said:
            r["turns"], r["cost_usd"] = said.get("num_turns"), round(said["total_cost_usd"], 3)
        r["tool_calls"], r["tool_errors"] = calls, errors
        results.append(r)
        print(f"{t.stem:24s} {r['score']:5.0f}%  {r['seconds']:6.0f}s"
              + f"  {calls} tool calls, {len(errors)} errors"
              + "".join(f"\n    {f}" for f in r["failed"]) + (f"\n    {note}" if note else ""))
    overall = round(sum(r["score"] for r in results) / max(len(results), 1), 1)
    print(f"{'overall':24s} {overall:5.0f}%")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    run = {"agent": a.agent or f"claude ({a.model or 'default model'})", "overall": overall,
           "results": results}
    Path(a.out).write_text(json.dumps(run, indent=2))
    if earlier:
        print("\n".join(compare(earlier, run)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
