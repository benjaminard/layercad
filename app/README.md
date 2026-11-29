# app/ — the Printwright UI

Vite + React 18 + TypeScript. Talks only to the engine's WebSocket API.

| File | What it does |
|---|---|
| `src/engine.ts` | WebSocket JSON-RPC client with reconnect; types for API results (`BuildResult`, `Finding`, `MeshBody`…); event subscription (`file_changed`, `focus`); base64 → typed array decoding |
| `src/App.tsx` | Layout and state: model picker, printer/material, Monaco editor (bundled locally, ⌘S saves), debounced live builds from unsaved code, error markers, selection card (Copy / Insert / Fillet / Chamfer / Hole here), parameter sliders, print-check list with hover highlight, bodies, export, following the AI |
| `src/Viewer.tsx` | three.js viewer: per-face meshes with B-rep face ids, edge lines, face/edge picking, check highlighting, overhang colouring, build plate, fit-to-view |
| `src/styles.css` | Dark theme; all colours as CSS variables |
| `vite.config.ts` | Dev server on :5173 proxying `/ws` to the engine; injects the engine token in dev |

```bash
npm install
npm run dev        # with `printwright serve` running on :8765
npm run build      # -> dist/, served by the engine at /
npx tsc -b         # typecheck
```

Recipe for new panels and viewer features: [docs/recipes/add-an-app-feature.md](../docs/recipes/add-an-app-feature.md).
