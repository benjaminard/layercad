# Recipe: add a print check

**Files:** `engine/src/printwright/checks/__init__.py`, `engine/tests/test_core.py`,
`engine/src/printwright/checks/README.md`, `engine/src/printwright/docs/llms.txt`
(printability rules), `docs/modeling-guide.md` (Print checks), `ROADMAP.md`.

## 1. Write the check

```python
@check("thin_pins")
def _thin_pins(ctx: Ctx) -> list[Finding]:
    """Vertical pins thinner than ~3 line widths snap off."""
    limit = 3 * ctx.profile.line_width          # numbers come from the profile
    ...                                          # use ctx.mesh (welded trimesh),
                                                 # ctx.face_ids, ctx.body.shape (B-rep)
    if problem:
        return [Finding("thin_pins", "warning", ctx.body.name,
                        f"pin only {d:.2f} mm across; it will snap",
                        value=d, limit=limit, faces=[...b-rep face ids...],
                        hint=f"make it at least {limit:.1f} mm or add a fillet at its base")]
    return []
```

- Per-body checks use `@check`. Checks across bodies (like `overlap`) or per object
  (like `bed_contact`) are called from `run_checks`.
- Severity: error = won't print; warning = prints badly; info = good to know.
- Always return face ids so the app can paint them and the AI can select them.
- Keep it fast (< 100 ms on example models); sample big meshes like `wall_thickness`.

## 2. Test it

In `test_core.py::test_check_flags_known_bad_shapes` add a shape that must be flagged, and
make sure `test_clean_examples_have_no_warnings` still passes (no false positives on the
examples). Then run every example through `printwright build` and read the output.

## 3. Document it

Add a row to the table in `checks/README.md`, a rule of thumb to `llms.txt`, and a line
to the Print checks section of `docs/modeling-guide.md`.
