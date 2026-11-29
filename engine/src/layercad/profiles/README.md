# profiles/ — printers and materials

`data/printers/*.toml` and `data/materials/*.toml` are the built-ins; files in
`~/.layercad/profiles/{printers,materials}/` override or add (same `id` = override).

```python
make_profile("bambu_p1s", "pla", nozzle=0.4)   # -> Profile
profile()          # the active profile (set by the engine for each build)
fit("sliding")     # radial clearance in mm on the active profile (scaled for bigger nozzles)
```

`Profile` derives `line_width` (1.05 × nozzle), `min_wall` (2 lines), `min_feature`
(1 line). `describe()` is what the app and AI see.

## Printer fields
`id, name, vendor, build_volume [x,y,z], nozzles, default_nozzle, slicer ("bambu"/"orca"),
slicer_printer` (Bambu preset model name), `slicer_suffix` (preset family: X1C, A1, A1M, P3C). Filament and process preset names are looked up in the installed Bambu Studio (`export/bambu_presets.resolve`), trying `slicer_filament_alt` and " <nozzle> nozzle" variants, because Bambu doesn't name them the same way for every printer.

## Material fields
`id, name, max_overhang_deg, max_bridge_mm, hole_shrink_mm, slicer_filament, slicer_type,
[fits] press, snug, sliding, loose, print_in_place` (radial mm at 0.4 nozzle).

Recipe: [docs/recipes/add-a-printer-or-material.md](../../../../docs/recipes/add-a-printer-or-material.md).
