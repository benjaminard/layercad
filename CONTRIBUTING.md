# Contributing

Thanks for building on Printwright. Humans and AI agents are both welcome; the rules are
the same. Start with [AGENTS.md](AGENTS.md) — it has the map, the invariants and links
to step-by-step recipes.

## Set up

```bash
brew install uv node        # or your platform's equivalents
cd engine && uv sync        # Python 3.12 env with build123d, OCP, bd_warehouse, manifold3d...
cd ../app && npm install
```

## Run

```bash
cd app && npm run build                       # build the UI the engine serves
cd ../engine && uv run printwright serve ../examples   # http://127.0.0.1:8765
# UI development with hot reload (engine must be running on :8765):
cd app && npm run dev                         # http://localhost:5173
```

## Test

```bash
cd engine && uv run pytest -q
cd app && npx tsc -b
```

CI (`.github/workflows/ci.yml`) runs both on every push and pull request.

## Making a change

1. Find the recipe for what you're adding in [docs/recipes/](docs/recipes/). Each lists the
   files to touch, a code skeleton, and how to test.
2. Keep the invariants in [AGENTS.md](AGENTS.md).
3. Add tests: for checks, a shape that must be flagged and one that must not.
4. Update docs: the folder's `README.md`, `engine/src/printwright/docs/llms.txt` if model
   authors (or the AI) will use it, `docs/` references, and [ROADMAP.md](ROADMAP.md).
5. One feature per pull request; describe what you verified.

## Style

- Python: type hints, small pure functions, docstrings that explain *why* and show usage.
  Errors tell the user what to do next. Millimetres everywhere.
- TypeScript: strict mode, no UI framework beyond React, CSS variables in `styles.css`.
- Don't bundle third-party slicer data or GPL code into the package; call GPL tools
  (OpenSCAD, slicers) as separate programs.

## License

By contributing you agree your contributions are licensed under Apache-2.0.
