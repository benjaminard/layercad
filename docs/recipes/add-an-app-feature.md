# Recipe: add an app feature (panel, viewer tool, button)

**Files:** `app/src/App.tsx` (state, panels), `app/src/Viewer.tsx` (3D), `app/src/engine.ts`
(API types), `app/src/styles.css`, `app/README.md`. If it needs new data, add an engine
operation first ([add-an-mcp-tool.md](add-an-mcp-tool.md)) so the AI gets it too.

## Patterns

- Talk to the engine with `engine.call<T>("method", {model: ref(true), ...})`. `ref(true)`
  includes unsaved editor code so features work before saving.
- Panels are `.card` blocks in the `<aside>`; reuse `.row`, `.muted`, `.finding`.
- Code-writing buttons use `insert(text, beforeReturn)`; generate code with selectors
  from the engine, never hard-coded indices.
- Viewer: props in, callbacks out. Geometry rebuilds only when `bodies` changes; colour
  changes go through `paint()`. Picking returns `{body, kind, index}` with B-rep indices.
- Keep the AI in mind: anything a button does should also be possible through MCP.

## Verify

`npx tsc -b`, `npm run build`, run `printwright serve ../examples`, and click through the
feature (and check the browser console for errors).
