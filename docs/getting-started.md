# Getting started

## 1. Install

### Mac: the app

Download `LayerCAD-<version>-mac-arm64.dmg` from the
[releases page](https://github.com/benjaminard/layercad/releases), open it and drag
**LayerCAD** onto **Applications**. Open LayerCAD from Applications (the first time,
right-click > **Open** until releases are signed). It starts the engine itself, and the
first time it asks to connect Claude: click **Connect**, then restart Claude. That's
sections 2 and 3 below done; skip to section 4. Quitting the app stops the engine.

The menus have **Connect to Claude…** and **Open Models Folder** (⇧⌘O). Claude's
`open_in_app` brings the app forward, and starts it if it isn't running.

### Any OS: with uv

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

LayerCAD.app opens if it's installed; otherwise the app opens in your browser. The first run creates **~/LayerCAD**, your models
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

## 4. Measure your printer's fits (once)

Lids, pegs, hinges and snap fits depend on how your printer prints small gaps. Print the
fit gauge (`fit_test` in your models folder), try the peg in each hole, and tell LayerCAD
three hole numbers: in the app click **Fits** next to the material, or run
`layercad calibrate --press N --sliding N --loose N`, or tell Claude. Every model then uses
your printer's real fits for that printer, material and nozzle.

## 5. Set your printer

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
