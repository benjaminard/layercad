# backends/ — model files in, Scene out

A backend runs one kind of model file and returns an `EvalResult` (scene, param schema,
resolved values, captured stdout, timing, warnings).

- `__init__.py` — `BACKENDS` maps file extensions to backend modules; `evaluate(path,
  code=None, overrides=None)` dispatches. Unsaved editor code is passed as `code`.
- `base.py` — `ModelError` (kind, message, line, trace, hint) and `EvalResult`;
  `model_frames()` keeps only the model's own traceback frames; `HINTS` maps kernel error
  text to advice.
- `build123d_backend.py` — compiles and `exec`s a `.py` model with
  `__name__ = "__printwright_model__"`, finds `params` and `model`, checks the declared API
  version, calls `model(p)` (or `model()`), coerces to a Scene, and validates bodies
  (non-empty solids, kernel validity, multi-piece warning).

## Error quality is a feature

The AI fixes models from these errors. Always give a line number (syntax errors via
`SyntaxError.lineno`, runtime via `model_frames`), the exception type and message, and a
hint when we can guess the fix. Add new `HINTS` entries when you see a confusing kernel error.

## Adding a backend

See [docs/recipes/add-a-backend.md](../../../../docs/recipes/add-a-backend.md). In short:
a module with `NAME` and `evaluate(path, code, overrides) -> EvalResult`, registered in
`BACKENDS`. Mesh backends put `trimesh.Trimesh` shapes in Bodies; everything else works.
