# evals/ — how good is LayerCAD at turning requests into printable parts?

Each task in `tasks/` is a plain-language request (`prompt`) plus checkable expectations
(`[expect]`: builds, no print errors, no supports, size, holes, bodies, colours, params…;
the full list is in `engine/src/layercad/evals.py`).

`solutions/` holds a hand-written reference model per task. CI scores them all
(`engine/tests/test_evals.py`), which proves every task is achievable and keeps the
scorer honest.

## Scoring a model

```bash
cd engine
uv run layercad eval ../evals/tasks/towel_hook.toml ~/LayerCAD/towel_hook.py
```

## Running an AI against all tasks

`run_agent.py` gives each prompt to an agent with the LayerCAD MCP server in a fresh
folder, then scores whatever model it saved. It's written for the Claude Code CLI
(`claude -p`); any agent that can take a prompt on the command line works.

```bash
python evals/run_agent.py --agent "claude -p" --out evals/results/2026-11-29.json
```

Track the overall score over time; a change to the API, `llms.txt` or the tools should
not lower it.

## Adding a task

Write `tasks/<id>.toml` and `solutions/<id>.py`, run `uv run pytest tests/test_evals.py`.
Prefer requests real people make (see MakerWorld's most popular categories) and
expectations a slicer or a person would actually check.
