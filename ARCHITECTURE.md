# Architecture

LayerCAD is a Python engine with two clients — a browser app and an MCP server for
AI assistants — that both speak the same API. This page explains the pieces and the
reasoning behind them. Decisions are recorded in more detail in [docs/decisions/](docs/decisions/).

```
            Claude Code / Claude Desktop                    You
                       │ MCP (stdio)                         │
              layercad mcp ───────┐            app (React + Monaco + three.js)
                                     ▼                       │
            ┌──────────── engine server (server/app.py) ◄────┘  JSON-RPC over WebSocket,
            │   token auth · workspace confinement · file watching · live events
            │
            │   worker process (server/pool.py) — model code only ever runs here
            │     Engine (engine.py): build · meshes · render · check · topology ·
            │                         selector · export, all through one LRU cache
            │       ├─ backends/   model file -> Scene        (build123d; OpenSCAD next)
            │       ├─ scene/      tessellate, render PNG views
            │       ├─ checks/     Scene + Profile -> Findings
            │       ├─ export/     Scene + Profile -> 3MF / STL / STEP
            │       ├─ lib/        what model authors call: holes, fits, threads, joints, on(), face()
            │       └─ profiles/   printer + material data -> Profile
```

## The core contract: Scene

Every model, whatever language it's written in, produces a `Scene` (`api/scene.py`):
a list of `Body` objects, each with a shape (build123d B-rep, or a trimesh mesh for
mesh backends), a unique `name`, a `color`, a `filament` slot, a `role` (part / modifier /
support blocker / support enforcer) and a `group`. Bodies in the same group become one
slicer object and keep their relative positions (a base plus a coloured inlay); different
groups are separate objects (a jar and its lid).

Everything downstream — checks, exporters, the renderer, the MCP tools, the viewer —
consumes only the Scene. That is what makes new backends and new features cheap.

## Model files

Plain Python. `from layercad import *` brings in all of build123d plus the print
layer (`lib/`). A file defines optional `params = Params(...)` and a `model(p)` function
that returns a Scene, a Body, or a bare shape. Parameters become sliders in the app and
overridable values for the AI and CLI.

## Profiles

`profiles/` holds TOML data for printers (build volume, nozzles, slicer preset names) and
materials (max overhang, bridge length, hole shrink, radial fit clearances). A `Profile`
= printer + nozzle + material + layer height, and derives line width, minimum wall and
nozzle-scaled fits. The active profile lives in a context variable set by the engine
before each build, so library functions like `hole(fit="snug")` and checks read the same
numbers. Users override/add profiles in `~/.layercad/profiles/`.

## Checks

`checks/__init__.py` registers check functions with `@check("name")`. Each receives a
`Ctx` (body, its welded mesh, triangle→B-rep-face ids, profile, bed height, neighbouring
bodies of the same object) and returns `Finding`s with severity, message, measured value,
limit, face ids and a hint. The face ids let the viewer paint problems and let the AI
select the faces in code. Bodies of the same object support each other (an inlay resting
in a pocket isn't an overhang).

## Tessellation, rendering, selection

`scene/tessellate.py` meshes each B-rep face separately (keeping face ids) and welds them
into a watertight print mesh. `scene/render.py` is a numpy z-buffer renderer: no GPU, so
the AI can get pictures anywhere. `lib/selectors.py` turns a picked face/edge into a
selector expression and *verifies it by evaluation* before returning it.

## Server, worker, MCP

`server/app.py` (Starlette) exposes `Hub.handle(method, params)` over a WebSocket. It
requires the session token from `~/.layercad/server.json` (the app gets it injected),
confines writes to the workspace, watches files, and broadcasts `file_changed` and
`focus` events — so when Claude edits or builds a model, the app switches to it live.
It answers only to local host names and local pages (no DNS rebinding). Model evaluation
happens in a spawned worker process with a timeout and automatic restart; on macOS the worker
runs in the OS sandbox (no network, writes only to the models, cache and temp folders). See
[SECURITY.md](SECURITY.md).

`mcp/server.py` exposes 10 tools. If an engine server is running it connects to it (so
the app follows along); otherwise it runs the same `Hub` in-process.

## Export

`export/threemf.py` writes the layout Bambu Studio 2.x writes itself (wrapper objects with
components, part meshes in `3D/Objects/object_1.model`, `model_settings.config` with
per-part filament, a small `project_settings.config` with preset names and colours).
Findings about what Bambu needs are in [docs/3mf-and-slicers.md](docs/3mf-and-slicers.md).

## App

`app/` is a Vite + React + TypeScript single page: Monaco editor (bundled, offline),
an own three.js viewer (face/edge picking, check highlighting, overhang view), parameter
sliders, print-check and body panels, export buttons. It talks only to the engine API.

## Why these choices

- **build123d over OpenSCAD as the core**: OpenSCAD can't query the geometry it builds, so
  "fillet this edge" and "hole on this face" can't be done properly; build123d has real
  faces/edges (OpenCascade), selectors, fillets and STEP. OpenSCAD will be a second backend
  for its huge model library. ([ADR 0001](docs/decisions/0001-build123d-core.md))
- **Python**: AI models write Python best, and build123d/bd_warehouse already exist.
- **One API, two clients** so the human and the AI always see the same model.
  ([ADR 0003](docs/decisions/0003-one-api-two-clients.md))
- **Own viewer instead of three-cad-viewer**: our mesh format carries B-rep face ids, and
  owning the viewer keeps check highlighting and click-to-code simple.
  ([ADR 0004](docs/decisions/0004-own-viewer.md))
