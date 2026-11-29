# Recipe: add a library feature (what model authors call)

Examples: teardrop holes, ball joints, living hinges, gears, text emboss, Gridfinity bins.

**Files:** new or existing module in `engine/src/printwright/lib/`, `lib/__init__.py`,
`printwright/__init__.py` (public exports), `engine/tests/test_lib.py`, `lib/README.md`,
`engine/src/printwright/docs/llms.txt`, `docs/modeling-guide.md`, an example in
`examples/` if it's a headline feature.

## Conventions

- Return build123d `Part`s. Cut tools: top at z=0, pointing down -Z (so
  `part -= on(face) * tool` works). Solids that stand on the bed start at z=0.
- Sizes in mm. Clearances from `profile().fit(...)`; never constants.
- Docstring starts with usage lines. Validate arguments with helpful `ValueError`s.
- Prefer existing open-source building blocks (bd_warehouse for gears/fasteners) and wrap
  them with printing-aware defaults.

## Skeleton

```python
def teardrop_hole(d: float, depth: float, *, angle: float = 45) -> Part:
    """Horizontal hole that prints without support: a circle with a 45-degree point on top.

        part -= on(face(part, "-Y", "largest")) * teardrop_hole(5, depth=10)
    """
    ...
```

## Test

Prove it works physically: parts that must fit don't overlap and leave the expected
clearance (see `test_bolt_threads_into_nut_without_overlap`); results are valid solids;
print checks on a typical use pass.

## Expose it

Export from `lib/__init__.py` and `printwright/__init__.py`, then document it in
`llms.txt` (the AI only uses what it's told about) and the modeling guide.
