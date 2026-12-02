# checks/ — print checks

`run_checks(scene, profile, only=None) -> Report`. A `Report` has `findings`, a
`verdict` ("ok" / "warnings" / "errors"), `to_dict()` and a human/AI-readable `summary()`.

## Checks

| name | what it finds |
|---|---|
| `watertight` | holes or bad edges in the mesh (also validated by Manifold) |
| `cavity` | sealed hollows inside a solid — usually a cut that went the wrong way |
| `build_volume` | doesn't fit the printer (XY footprint may be rotated) |
| `overhang` | faces steeper than the material's limit; flat ceilings classified as bridges; tiny ones as info; faces resting on another body of the same object don't count |
| `wall_thickness` | inward ray casting; walls vs nozzle (perimeters), horizontal layers vs layer height; only parallel opposite walls count; tiny regions downgraded |
| `fused_gaps` | print-in-place parts closer than a printable gap, within a body and between bodies of one object (touching = joined) |
| `pillar` | a thin column standing alone, over 10x taller than it is wide (tracked slice by slice) |
| `trapped_support` (after `overhang`) | supports with no straight way out |
| `bed_contact` (per object) | nothing flat on the bed, tall on a tiny base, or standing on a few tiny spots |
| `overlap` (per scene) | bodies that overlap (shared volume prints in one colour) |
| `assembly` (`assembly_collisions`, assembled scene) | separate pieces colliding where the model puts them |
| `swing` (`swing_collisions`, assembled scene) | a `Body(swing=Swing(...))` turned through its range every `step` degrees hits another part (> 0.01 mm^3 beyond what it already overlaps at rest); reports the body, the angles and the free range |

Small harmless overhang findings are merged into one line per body.

## Writing a check

```python
@check("my_check")
def _my_check(ctx: Ctx) -> list[Finding]:
    # ctx.body, ctx.mesh (welded trimesh), ctx.face_ids (per triangle), ctx.profile,
    # ctx.bed_z, ctx.neighbours (other bodies of the same object, or None)
    return [Finding("my_check", "warning", ctx.body.name, "what's wrong",
                    value=..., limit=..., faces=[...], hint="what to do")]
```

Severity: `error` = won't print, `warning` = will print badly, `info` = worth knowing.
Every number comes from `ctx.profile`. Return B-rep face ids so the viewer can paint them.
Full recipe: [docs/recipes/add-a-print-check.md](../../../../docs/recipes/add-a-print-check.md).
