# Recipe: add a printer or material

**Files:** `engine/src/printwright/profiles/data/printers/<id>.toml` or
`materials/<id>.toml`. Nothing else is needed: the app menus, checks, fits and exports
pick it up. Users can do the same in `~/.printwright/profiles/` without touching the repo.

## Printer

```toml
id = "prusa_mk4"
name = "Prusa MK4"
vendor = "Prusa"
build_volume = [250, 210, 220]
nozzles = [0.25, 0.4, 0.6, 0.8]
default_nozzle = 0.4
slicer = "orca"           # which 3MF dialect suits it
slicer_printer = ""       # slicer preset model name, if known
slicer_suffix = ""        # Bambu preset family (X1C / A1 / A1M) for Bambu printers
```

## Material

```toml
id = "pa_cf"
name = "PA-CF (nylon carbon fibre)"
max_overhang_deg = 40
max_bridge_mm = 10
hole_shrink_mm = 0.15
slicer_filament = "Bambu PA-CF"
slicer_type = "PA-CF"

[fits]          # radial clearance in mm at a 0.4 mm nozzle
press = 0.05
snug = 0.12
sliding = 0.22
loose = 0.32
print_in_place = 0.40
```

Measure fits by printing `examples/fit_test.py`. Run `uv run pytest -q` afterwards.
