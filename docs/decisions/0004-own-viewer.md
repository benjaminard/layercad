# 0004 — Own three.js viewer instead of three-cad-viewer

**Context.** The plan named three-cad-viewer (OCP CAD Viewer). It expects its own
tessellation format and UI.

**Decision.** A small three.js viewer (`app/src/Viewer.tsx`) on our mesh format, which
carries a B-rep face id per triangle and edge polylines indexed like `shape.edges()`.

**Consequences.** Picking maps directly to selectors; check findings paint exact faces;
overhang view is a recolour. We maintain camera/picking code ourselves (~300 lines).
Revisit if we need measuring/section tools that three-cad-viewer already has.
