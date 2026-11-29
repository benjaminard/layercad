# Changelog

## 0.1.0 — unreleased

- Installable as a normal tool: bundled app, `layercad` opens it, ~/LayerCAD models folder
  with starters, `layercad config`, `layercad setup claude`, build/export by name.
- MCP: models by name, open_in_app, open_in_slicer, guide resource, readable errors.

First working version: build123d engine, print layer (holes, fits, threads, joints,
placement, selectors), printer/material profiles, print checks, Bambu-project 3MF / STL /
STEP export, headless renderer, engine server with sandboxed worker, MCP server for
Claude, CLI, and the browser app (editor, live 3D preview, sliders, picking, checks,
export). See [ROADMAP.md](ROADMAP.md) for details.
