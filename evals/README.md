# evals/ — how good is LayerCAD at turning requests into printable parts?

Each task in `tasks/` is a plain-language request (`prompt`) plus checkable expectations
(`[expect]`: builds, no print errors, no supports, size, holes, bodies, colours, params…;
the full list is in `engine/src/layercad/evals.py`). There are 41.

Expectations should test that the part **does its job**, not just that it's the right size:
`holds` (a deck of cards really fits inside, with walls around it), `hole_spacing` (the VESA
or NEMA 17 pattern is right), `lean` (the phone leans at 65 degrees), `works_with` (still
builds when a parameter the request named changes), `intent` (a vase is set to hold water).
They work however the model is built or turned (`evalgeom.py`). The first phone stand
reference leaned at 86 degrees and scored 100% until `lean` existed.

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
folder, then scores the model it saved last. Claude Code is the default; `--agent` takes any
other command that accepts a prompt as its last argument.

```bash
uv run --project engine python evals/run_agent.py --model sonnet --tasks funnel key_tag
uv run --project engine python evals/run_agent.py --out evals/results/2026-12-02.json
uv run --project engine python evals/run_agent.py --compare evals/results/2026-12-02.json
```

Each task gets its own models folder and LayerCAD home, so an open LayerCAD app isn't
touched. `claude` must be logged in on its own (`claude`, then `/login`). Every task is a
whole design session: a full run uses a lot of tokens.

Track the overall score over time; a change to the API, `llms.txt` or the tools should
not lower it.

## Tasks that start from files

Some requests start from something the user has: a downloaded STL to remix, a jar whose lid
is lost, photos from the scan rig. `files = ["jar.stl"]` in the task copies
`fixtures/jar.stl` into the agent's `imports/` folder (and beside the reference solution in
CI). `fixtures/make_fixtures.py` rebuilds them.

## Reading a run

Each result has `tool_calls` and `tool_errors`: the build errors and tool errors the agent
hit before it finished. A task can score 100% after five failed builds; those errors are
where the API, `llms.txt` or a tool's message can get better.

## Adding a task

Write `tasks/<id>.toml` and `solutions/<id>.py`, run `uv run pytest tests/test_evals.py`.
Prefer requests real people make (see MakerWorld's most popular categories) and
expectations a slicer or a person would actually check.
