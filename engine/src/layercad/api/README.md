# api/ — the model contract

- `params.py` — `Param` (one adjustable value: number, bool, choice, text) and `Params`
  (a model's parameter set). `Params.schema()` feeds the app's sliders and the AI;
  `Params.resolve(overrides)` validates (min/max/options) and returns the values object
  passed to `model(p)`.
- `scene.py` — `Body` (one printable piece: shape, name, color, filament, role, group,
  orientation, swing), `Swing` (a hinged body's axis and range; moves with `Location * swing`
  and `swing.mirror(plane)`) and `Scene` (a list of bodies). `Scene.coerce()` accepts a Scene, Body, list, or bare shape.
- `__init__.py` — exports and `API_VERSION` (models may declare `layercad_api = "0.1"`).

## Rules

- Body names are unique within a Scene. Colours are normalised to `#RRGGBB`.
- `filament` is 1-based (AMS / tool slot). Default colour follows the slot.
- `group` → slicer object. Same group = one object with parts in place; default group
  is `"model"`. `Body.object_name` gives the effective group.
- `role` maps to slicer volume types: part, modifier, support_blocker, support_enforcer.
- A shape is B-rep if it has `.wrapped` (build123d); otherwise it's a `trimesh.Trimesh`.

## Extending

Adding a field to `Body` (e.g. per-body print settings) means updating: the exporters
(`export/threemf.py` model_settings), `engine._body_info`, the app's `BodyInfo` type, and
`docs/llms.txt`. Keep defaults so existing models don't change.
