# Recipe: add a backend (a new model language or file type)

Next planned: OpenSCAD (`.scad`), STL/3MF/STEP import.

**Files:** `engine/src/printwright/backends/<name>_backend.py`, `backends/__init__.py`
(`BACKENDS`), `server/app.py` (`MODEL_EXTS` if a new extension), `backends/README.md`,
tests, docs.

## Contract

```python
NAME = "openscad"

def evaluate(path, code=None, overrides=None) -> EvalResult:
    # 1. read source (or use `code`), 2. resolve params (validate overrides!),
    # 3. produce geometry, 4. wrap in Scene(Body(...)), 5. return EvalResult
    ...
```

- Raise `ModelError(kind, message, line=..., hint=...)` with line numbers from the tool's
  output.
- Mesh results: `Body(trimesh.Trimesh(...), name=..., color=..., filament=...)`. Checks,
  3MF/STL export, rendering and the viewer work automatically; STEP export skips mesh
  bodies and face picking returns one face.
- Expose parameters as `Params(...).schema()` so sliders work.

## OpenSCAD notes

Run the OpenSCAD CLI (nightly, `--backend=manifold`) as a separate program (it's GPL;
never link it): `openscad -o out.3mf -D 'width=40' model.scad`. Read colours from the
3MF output for multi-colour; parse customizer comments (`width = 40; // [10:120]`) for
params; bundle BOSL2 (BSD-2) on `OPENSCADPATH`.

## Test

A `.scad` example in `examples/`, a test that it builds watertight and that a syntax
error reports the right line.
