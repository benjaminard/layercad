# Recipe: add an export format or slicer dialect

**Files:** `engine/src/printwright/export/` (new module or `threemf.py` dialect),
`export/__init__.py` (`FORMATS`, `export()`), `engine/tests/test_core.py`,
`export/README.md`, `docs/3mf-and-slicers.md`, MCP `export_model` docstring, app export
buttons if user-facing.

## New format

```python
def export_obj(scene: Scene, path: Path, **kw) -> Path:
    mesh = trimesh.util.concatenate([print_mesh(b) for b in scene.bodies if b.role == "part"])
    ...
```

Register in `FORMATS` and `export()`. Use `print_mesh(body)` (export quality) for meshes,
`body.shape` for B-rep formats.

## New slicer dialect (OrcaSlicer, PrusaSlicer…)

1. Make a reference file *with the slicer itself* (save a two-colour project), unzip it,
   and compare with ours. Record the differences in `docs/3mf-and-slicers.md`.
2. Add the dialect in `threemf.py` (`APP`, metadata, config files).
3. Test structure in pytest; then open in the real slicer and slice (both filaments must
   show grams). Note the slicer version you tested.
