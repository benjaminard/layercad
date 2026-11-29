# Getting started

## 1. Install

You need [uv](https://docs.astral.sh/uv/) (`brew install uv` on a Mac).

```bash
uv tool install git+https://github.com/benjaminard/layercad#subdirectory=engine
```

(Once LayerCAD is on PyPI this becomes `uv tool install layercad`.)

If uv warns that `~/.local/bin` is not on your PATH (it does the first time you install a
uv tool), run `uv tool update-shell` and open a new terminal window. Check with
`layercad --version`.

## 2. Open the app

```bash
layercad
```

Your browser opens the LayerCAD app. The first run creates **~/LayerCAD**, your models
folder, with starter models (a bracket, a two-colour coaster, a print-in-place hinge, a
threaded jar and a fit test).

## 3. Connect Claude

```bash
layercad setup claude
```

This registers LayerCAD with Claude Code (all folders) and the Claude desktop app, backing
up any file it changes. Restart Claude, then ask for a part:

> Use LayerCAD to make a wall hook for 8 mm towels with two M4 countersunk screw holes.

Claude writes the model into ~/LayerCAD, looks at rendered views, fixes problems the print
checks find, and can open it in the app (`open_in_app`) or in Bambu Studio
(`open_in_slicer`). Keep the app open to watch it work live.

## 4. Set your printer

```bash
layercad config printer bambu_a1     # bambu_p1s, bambu_x1c, bambu_a1, bambu_a1_mini, generic_fdm
layercad config material petg        # pla, petg, abs, tpu
layercad config workspace ~/Models/LayerCAD
```

Print `fit_test.py` once to check how tight parts fit on your printer.

## Everyday commands

| Command | Does |
|---|---|
| `layercad` / `layercad open hook` | open the app (on a model) |
| `layercad build hook -p width=50` | build a model and run print checks |
| `layercad export hook` | 3MF into ~/LayerCAD/exports (also `--format stl` / `step`) |
| `layercad config` | show settings |
| `layercad setup claude --remove` | disconnect from Claude |
| `uv tool upgrade layercad` | update |
