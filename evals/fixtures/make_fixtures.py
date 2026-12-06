"""Makes the files some eval tasks start from (a task's `files = [...]` are copied into the
agent's imports/ folder). Run from the repo root to rebuild them:

    uv run --project engine python evals/fixtures/make_fixtures.py
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import trimesh

HERE = Path(__file__).parent


def stl(shape, name: str) -> None:
    from build123d import export_stl

    export_stl(shape, str(HERE / name), tolerance=0.02, angular_tolerance=0.1)


def bracket():
    """A downloaded-looking L bracket: 40 wide, 4 thick, 35 mm foot, 30 mm upright, two
    M4 holes in the foot."""
    from layercad import Align, Box, Cylinder, Pos, fillet, Axis

    foot = Box(35, 40, 4, align=(Align.MIN, Align.CENTER, Align.MIN))
    up = Box(4, 40, 30, align=(Align.MIN, Align.CENTER, Align.MIN))
    part = foot + up
    part = fillet(part.edges().filter_by(Axis.Y).sort_by_distance((4, 0, 4))[:1], 4)
    for y in (-12, 12):
        part -= Pos(22, y, 0) * Cylinder(2.2, 20)
    stl(part, "bracket.stl")


def jar():
    """A screw-top jar body (no lid): 50 mm inside, 3 mm pitch thread on the neck."""
    from layercad import Align, Axis, Cylinder, Pos, chamfer, threaded_rod

    inner, wall, pitch, depth = 50.0, 2.0, 3.0, 40.0
    thread_d = inner + 2 * wall + 1.24 * pitch
    r = thread_d / 2 + wall
    neck = 3 * pitch
    body_h = depth + wall - neck
    j = Cylinder(r, body_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    j = chamfer(j.edges().group_by(Axis.Z)[0], 1)
    j += Pos(0, 0, body_h) * threaded_rod(d=thread_d, pitch=pitch, length=neck)
    j -= Pos(0, 0, wall) * Cylinder(inner / 2, 200, align=(Align.CENTER, Align.CENTER, Align.MIN))
    stl(j, "jar.stl")


def scan_photos():
    """Three scan-rig photos (top, front, side) of a 76 x 38 x 24 mm multimeter-sized block."""
    sys.path.insert(0, str(HERE.parents[1] / "engine" / "tests"))
    from scan_sim import photos

    b = trimesh.creation.box((76, 38, 24))
    b.apply_translation((0, 0, 12))
    b.apply_transform(trimesh.transformations.rotation_matrix(math.radians(15), (0, 0, 1)))
    b.apply_translation((10, -5, 0))
    for p, name in zip(photos(HERE, b, stem="meter"), ("top", "front", "side")):
        Path(p).rename(HERE / f"meter_{name}.jpg")


if __name__ == "__main__":
    bracket()
    jar()
    scan_photos()
    print("\n".join(sorted(p.name for p in HERE.iterdir() if p.suffix != ".py")))
