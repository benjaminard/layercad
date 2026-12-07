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
  - `Metadata/project_settings.config`: the complete settings Bambu Studio itself would
    save (from `bambu_presets.project_config`), with the model's colours and print
    intent; preset names and a few material values when Bambu Studio isn't installed.
    Multi-colour plates keep the back-right corner for the prime tower (`wipe_tower`).
  - project information (`info=`): Title, Description, Designer, License, ProfileTitle,
    ProfileDescription; LayerCAD is credited unless told otherwise.
  - `Metadata/plate_1.png`: thumbnail from our renderer.
- `bambu_presets.py` — finds an installed Bambu Studio / OrcaSlicer, resolves preset
  `inherits` and `include`, has Bambu Studio's command line write the complete project
  settings (`project_config`, cached), and slices a 3MF with Bambu's own engine, the one
  MakerWorld runs on uploads (`bambu_check`). Nothing from Bambu is bundled.

Why it's built this way (what Bambu accepts, what breaks it) is in
[docs/3mf-and-slicers.md](../../../../docs/3mf-and-slicers.md). Read it before changing
`threemf.py`. Adding formats or dialects: [docs/recipes/add-an-exporter.md](../../../../docs/recipes/add-an-exporter.md).
