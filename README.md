# LayerCAD

**CAD for 3D printing, written as code, built to work with AI.**

Describe a part in plain words. An AI (Claude, through MCP) writes the model as readable
Python, you watch it appear in a live 3D preview, built-in print checks catch problems
before you print, and the export opens straight in Bambu Studio as a multi-colour project.

```python
from layercad import *

params = Params(width=Param(40, min=10, max=120), screw=Param("M4", options=["M3", "M4"]))

def model(p):
    part = Box(p.width, 20, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    part = fillet(part.edges().filter_by(Axis.Z), 3)              # one-step fillets
    part -= on(top(part)) * hole(screw=p.screw, through=True)     # a hole on this face
    return Scene(Body(part, name="base", color="#2C6FD3", filament=1))
```

## What it does

| | |
|---|---|
| **Models are code** | Plain Python on [build123d](https://github.com/gumyr/build123d) (OpenCascade B-rep). Readable, diffable, easy for an AI to write and edit. |
| **Live preview** | Browser app with editor, 3D view, sliders generated from `params`, rebuilds as you type. |
| **Fillets and chamfers on any edge** | Click an edge, press Fillet: the code is written for you. |
| **Features on geometry** | `on(face) * hole(...)`, `face(part, "+Z", "largest")`: no hand-calculated positions. |
| **Print checks** | Overhangs, wall thickness, sealed cavities, bed contact, build volume, overlapping colours, print-in-place gaps — tuned by printer + nozzle + material profile. |
| **Hardware and fits** | ISO screw holes, countersinks, heat-set inserts, nut traps, printable threads, print-in-place hinges, snap fits, named fits (press / snug / sliding / loose). |
| **Export** | 3MF that opens in Bambu Studio as a project with each colour on its own filament slot; STL; STEP with names and colours. |
| **AI via MCP** | Claude writes, builds, *looks at* (rendered views), checks and exports models through 10 MCP tools. The app follows along live. |

## Quick start

Requires macOS or Linux, [uv](https://docs.astral.sh/uv/), and Node 18+ (only to build the app).

```bash
git clone <this repo> layercad && cd layercad
cd app && npm install && npm run build && cd ..        # build the app UI once
cd engine && uv sync                                    # install the engine
uv run layercad serve ../examples                    # open http://127.0.0.1:8765
```

Connect Claude Code: open this folder in Claude Code and approve the `layercad` MCP
server (configured in `.mcp.json`). Or register it globally (the app shows what Claude is
doing while it's open):

```bash
claude mcp add layercad -- uv run --project /path/to/layercad/engine layercad mcp
```

Command line, no app needed:

```bash
uv run layercad build ../examples/coaster.py -p star_points=6
uv run layercad export ../examples/coaster.py coaster.3mf
```

## Project status

Early but working: the engine, print checks, threads and joints, 3MF/STL/STEP export,
the MCP server and the app all run and are tested. See [ROADMAP.md](ROADMAP.md) for
what's done, what's next and known issues.

## Documentation map

| Read this | When you want to |
|---|---|
| [AGENTS.md](AGENTS.md) | You are an AI agent (or a human in a hurry) about to change code. Start here. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Understand how the pieces fit and why. |
| [ROADMAP.md](ROADMAP.md) | See status, next steps and known issues. |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Set up, test, and send changes. |
| [docs/](docs/README.md) | Modeling guide, engine API, MCP tools, slicer/3MF notes, decisions, and step-by-step **recipes** for adding checks, library parts, backends, exporters, MCP tools, printers and app panels. |
| A `README.md` in every source folder | What that module does, its files, and how to extend it. |

## License

Apache-2.0. LayerCAD builds on build123d, OpenCascade (OCP), bd_warehouse, Manifold,
trimesh, three.js, Monaco and the MCP SDK. Bambu Studio / OrcaSlicer presets are read
from the user's own install at export time and are never bundled.
