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
| **Support-free printing** | Says whether supports are needed; one click finds the best way to lay the part on the bed (also for strength, from the load direction), adds teardrop holes and 45° gussets, and verifies. |
| **Text, magnets, threads, frameworks** | Raised / engraved / two-colour inlaid text and SVG logos; magnet pockets, including magnets sealed inside with an automatic pause in the 3MF; Gridfinity bins and baseplates; IKEA SKADIS mounts; a table of real-world sizes. |
| **Remix and split** | Import STL / 3MF / STEP and change them; split parts bigger than the printer into pieces with alignment pins. |
| **Print settings in the file** | Say what the part is for (strong, cosmetic, watertight…) and walls, infill, brim and ironing go into the 3MF. 10 materials. |
| **Undo everything** | Every change by you, Claude or a one-click fix is versioned; restore any version. |
| **AI via MCP** | Claude designs, *looks at* (rendered views), checks, fixes, remixes and exports models through 18 MCP tools and a `design_part` prompt. The app follows along live. Evals score how well it does. |

## Quick start

**Mac app:** download `LayerCAD-<version>-mac-arm64.dmg` from
[Releases](https://github.com/benjaminard/layercad/releases), drag LayerCAD to
Applications and open it. It asks once whether to connect Claude. Nothing else to install.
(Until releases are signed: right-click > Open the first time.)

**Or with uv** (any OS; also gives you the `layercad` command):

```bash
uv tool install git+https://github.com/benjaminard/layercad#subdirectory=engine
layercad                  # opens the app; creates ~/LayerCAD with starter models
layercad setup claude     # connects Claude Code and the Claude desktop app
```

Then ask Claude: *"Use LayerCAD to make a wall hook for 8 mm towels with two M4 screw
holes."* Full walkthrough: [docs/getting-started.md](docs/getting-started.md).

**Working on LayerCAD itself?** See [CONTRIBUTING.md](CONTRIBUTING.md). Opening this repo in
Claude Code also offers a `layercad-dev` MCP server that runs the code from your checkout.

## Safety

Models are Python code, so opening one runs it. LayerCAD runs model code in a separate
worker that, on macOS, the operating system sandboxes: no network, no writes outside your
models and export folders, no starting other apps. On Linux and Windows only a lighter
Python-level guard applies, so read models from strangers before opening them there. The
local engine answers only to local pages that hold its session token. Details and how to
report a problem: [SECURITY.md](SECURITY.md).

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
| [SECURITY.md](SECURITY.md) | See how model code is fenced in, and report a security problem. |
| [docs/](docs/README.md) | Modeling guide, engine API, MCP tools, slicer/3MF notes, decisions, and step-by-step **recipes** for adding checks, library parts, backends, exporters, MCP tools, printers and app panels. |
| A `README.md` in every source folder | What that module does, its files, and how to extend it. |

## License

Apache-2.0. LayerCAD builds on build123d, OpenCascade (OCP), bd_warehouse, Manifold,
trimesh, three.js, Monaco and the MCP SDK. Bambu Studio / OrcaSlicer presets are read
from the user's own install at export time and are never bundled.
