# scene/ — triangles and pictures

- `tessellate.py`
  - `display_mesh(body, quality)` → `DisplayMesh`: per-B-rep-face triangles (vertices not
    shared between faces, so flat faces shade flat and curved faces smooth), a face id per
    triangle, and edge polylines indexed like `shape.edges()`. Used by the app viewer and
    the renderer.
  - `print_mesh(body)` / `print_mesh_with_ids(body)` → welded watertight `trimesh` (+ face
    id per triangle). Used by checks and exporters.
  - `QUALITY`: `preview` (0.05 mm, 0.25 rad) and `export` (0.01 mm, 0.1 rad).
- `render.py` — numpy z-buffer renderer. `render_view(scene, view)` and
  `render_sheet(scene, views)` (PNG bytes with overall dimensions). Views: iso, front,
  right, top, back, left, bottom, iso_back. `highlight` paints faces orange (check findings).
  Flat-on views carry overall sizes and hole diameters. `section:x|y|z[=mm]` cuts the model
  open (Manifold trim, cut surfaces hatched). `shifts` moves bodies to their plate places.

## Notes

- OCCT meshes shared edges identically on both faces, which is why welding by rounded
  position gives a watertight mesh. If a check ever reports "not watertight" on a valid
  B-rep, look here first.
- The renderer is CPU-only on purpose so the AI can get images on any machine. It loops
  per triangle; it's fine up to ~100k triangles. Speed-ups belong here.
