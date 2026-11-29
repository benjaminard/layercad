# export/ — 3MF, STL, STEP

- `__init__.py` — `export(scene, path, profile, fmt=None, **kw)` dispatches by format;
  `export_stl` (all printed bodies concatenated), `export_step_file` (B-rep bodies with
  labels and colours; mesh bodies are skipped).
- `threemf.py` — `export_3mf(scene, path, profile, dialect="bambu"|"orca"|"core",
  thumbnail=png_bytes, title=...)`. Writes the Bambu Studio 2.x project layout:
  - `3D/3dmodel.model`: one wrapper object per slicer object (per Body group) with
    `<components>` pointing at part meshes; build items placed on the bed.
  - `3D/Objects/object_1.model`: the meshes, with a materials-extension colour group so
    generic 3MF readers see colours.
  - `Metadata/model_settings.config`: object/part names, `extruder` (filament) per part,
    part subtype from `Body.role`, plate and assemble blocks.
  - `Metadata/project_settings.config`: preset *names* for the profile's printer, process
    and filament, `filament_colour` per slot, plus a few material values per slot.
  - `Metadata/plate_1.png`: thumbnail from our renderer.
- `bambu_presets.py` — finds an installed Bambu Studio / OrcaSlicer, resolves preset
  `inherits` chains, and copies a whitelist of material values per filament slot. Nothing
  from Bambu is bundled.

Why it's built this way (what Bambu accepts, what breaks it) is in
[docs/3mf-and-slicers.md](../../../../docs/3mf-and-slicers.md). Read it before changing
`threemf.py`. Adding formats or dialects: [docs/recipes/add-an-exporter.md](../../../../docs/recipes/add-an-exporter.md).
