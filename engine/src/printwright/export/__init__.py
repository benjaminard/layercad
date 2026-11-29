"""Export a Scene to 3MF (Bambu/Orca projects or plain), STL and STEP."""

from __future__ import annotations

from pathlib import Path

import trimesh
from build123d import Color, Compound, export_step

from ..api import Scene
from ..profiles import Profile
from ..scene import print_mesh
from .threemf import export_3mf

FORMATS = ("3mf", "stl", "step")


def export_stl(scene: Scene, path: str | Path, *, body: str | None = None) -> Path:
    """One STL of every printed body (or just `body`). STL has no colours or parts;
    use 3MF for multi-colour prints."""
    bodies = [scene.body(body)] if body else [b for b in scene.bodies if b.role == "part"]
    mesh = trimesh.util.concatenate([print_mesh(b) for b in bodies])
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(path, file_type="stl")
    return path


def export_step_file(scene: Scene, path: str | Path) -> Path:
    """STEP with each body named and coloured. Mesh-only bodies (OpenSCAD, STL imports)
    can't go into STEP and are skipped."""
    shapes = []
    for b in scene.bodies:
        if not b.is_brep:
            continue
        s = b.shape
        s.label = b.name
        s.color = Color(b.color)
        shapes.append(s)
    if not shapes:
        raise ValueError("nothing to write: STEP needs B-rep bodies (build123d models)")
    comp = Compound(children=shapes, label="model")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    export_step(comp, str(path))
    return path


def export(scene: Scene, path: str | Path, profile: Profile, fmt: str | None = None,
           **kw) -> Path:
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".")).lower()
    if fmt == "stp":
        fmt = "step"
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {FORMATS}")
    if fmt == "3mf":
        return export_3mf(scene, path, profile, **kw)
    if fmt == "stl":
        return export_stl(scene, path, **kw)
    return export_step_file(scene, path)


__all__ = ["FORMATS", "export", "export_3mf", "export_stl", "export_step_file"]
