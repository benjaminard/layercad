"""Turn bodies into triangles.

Two outputs per body:
  * a *display* mesh: triangles grouped per B-rep face (so the viewer can pick faces
    and shade flat faces flat and curved faces smooth) plus edge polylines;
  * a *print* mesh: one welded, watertight trimesh for checks and export.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import trimesh
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location

from ..api import Body

# (linear tolerance mm, angular tolerance rad)
QUALITY = {"preview": (0.05, 0.25), "export": (0.01, 0.1)}


@dataclass
class DisplayMesh:
    positions: np.ndarray  # (n, 3) float32, not welded: vertices are per face
    indices: np.ndarray  # (m, 3) uint32
    face_ids: np.ndarray  # (m,) uint32, B-rep face index for each triangle
    edges: list[np.ndarray]  # polylines, each (k, 3) float32, indexed like shape.edges()


def _mesh_shape(shape, quality: str) -> None:
    tol, ang = QUALITY[quality]
    BRepTools.Clean_s(shape.wrapped)  # drop any coarser/finer mesh from earlier
    BRepMesh_IncrementalMesh(shape.wrapped, tol, False, ang, True)


def _face_triangles(face):
    loc = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(face.wrapped, loc)
    if tri is None:
        return None, None
    trsf = loc.Transformation()
    n = tri.NbNodes()
    pts = np.empty((n, 3), dtype=np.float64)
    for i in range(1, n + 1):
        p = tri.Node(i).Transformed(trsf)
        pts[i - 1] = (p.X(), p.Y(), p.Z())
    m = tri.NbTriangles()
    tris = np.empty((m, 3), dtype=np.int64)
    for i in range(1, m + 1):
        tris[i - 1] = tri.Triangle(i).Get()
    tris -= 1
    if face.wrapped.Orientation() == TopAbs_REVERSED:
        tris = tris[:, [0, 2, 1]]
    return pts, tris


def _edge_polyline(edge) -> np.ndarray:
    if edge.geom_type.name == "LINE":
        ts = [0.0, 1.0]
    else:
        n = int(min(128, max(8, math.ceil(edge.length / 1.0))))
        ts = [i / n for i in range(n + 1)]
    return np.array([tuple(edge.position_at(t)) for t in ts], dtype=np.float32)


def display_mesh(body: Body, quality: str = "preview") -> DisplayMesh:
    shape = body.shape
    if not body.is_brep:  # mesh backend: one "face"
        tm: trimesh.Trimesh = shape
        return DisplayMesh(
            positions=np.asarray(tm.vertices, dtype=np.float32),
            indices=np.asarray(tm.faces, dtype=np.uint32),
            face_ids=np.zeros(len(tm.faces), dtype=np.uint32),
            edges=[],
        )
    _mesh_shape(shape, quality)
    all_pts, all_tris, all_ids = [], [], []
    offset = 0
    for fi, face in enumerate(shape.faces()):
        pts, tris = _face_triangles(face)
        if pts is None:
            continue
        all_pts.append(pts)
        all_tris.append(tris + offset)
        all_ids.append(np.full(len(tris), fi, dtype=np.uint32))
        offset += len(pts)
    if not all_pts:
        raise ValueError(f"body '{body.name}' produced no triangles")
    return DisplayMesh(
        positions=np.concatenate(all_pts).astype(np.float32),
        indices=np.concatenate(all_tris).astype(np.uint32),
        face_ids=np.concatenate(all_ids),
        edges=[_edge_polyline(e) for e in shape.edges()],
    )


def print_mesh(body: Body, quality: str = "export") -> trimesh.Trimesh:
    """One welded mesh. OCCT meshes shared edges identically on both faces, so merging
    coincident vertices closes the surface."""
    return print_mesh_with_ids(body, quality)[0]


def print_mesh_with_ids(body: Body, quality: str = "export") -> tuple[trimesh.Trimesh, np.ndarray]:
    """The welded mesh plus the B-rep face index of each of its triangles."""
    if not body.is_brep:
        tm = body.shape
        return tm, np.zeros(len(tm.faces), dtype=np.uint32)
    dm = display_mesh(body, quality)
    tm = trimesh.Trimesh(vertices=dm.positions.astype(np.float64), faces=dm.indices,
                         process=False)
    tm.merge_vertices(digits_vertex=5)
    keep = tm.nondegenerate_faces()
    tm.update_faces(keep)
    tm.remove_unreferenced_vertices()
    return tm, dm.face_ids[keep]
