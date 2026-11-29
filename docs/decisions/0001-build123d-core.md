# 0001 — build123d as the modeling core

**Context.** The product needs readable model code an AI can write, fillets on any edge,
features placed on existing geometry, constraint sketches and STEP export. OpenSCAD is
the best-known open-source code CAD but works on meshes and can't query the geometry it
builds; its last stable release is 2021.01. A custom TypeScript API on OpenCascade WASM
was also considered.

**Decision.** Build on build123d (Python, Apache-2.0, OpenCascade B-rep). Add OpenSCAD
later as a second backend producing mesh Bodies.

**Consequences.** Real faces/edges, selectors, fillets, STEP and bd_warehouse threads for
free; AI writes Python well. Desktop distribution must bundle Python. Mesh-only models
(OpenSCAD, STL) can't be filleted or exported to STEP.
