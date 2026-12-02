"""Will it hold? A stress simulation of the part as it will be printed.

    Body(hook, name="hook", fixed=[face(...)], loads=[Load(face(...), kg=5)])
    strength_check -> "Holds about 18 kg (3.6x the 5 kg). Weakest at ..., where layers pull apart."

How: the part is cut into a few tens of thousands of small blocks (finite elements). Blocks near
the surface are solid plastic (the perimeters and top/bottom layers), the ones inside are as
stiff as the infill. The blocks are 8-node bricks with extra bending modes, so a wall one block
thick still bends correctly. The result is compared with the material's typical strength along
the layers and, separately, the pull across the layers, where prints fail first.

It's an estimate: linear, one load case, typical material values. Sharp inside corners are
averaged over a block. Treat 3x or more as safe for something that always carries weight (plastic
creeps), 2x for short loads. Checked against beam theory in tests/test_strength.py.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .api import Body
from .evalgeom import solid_grid
from .profiles import Profile
from .scene import print_mesh

MAX_BLOCKS = 26000
NU = 0.36
G = 9.81
# node order of a brick: (x, y, z) corners
_N = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
               (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)])


def _elastic() -> np.ndarray:
    """Stress from strain (xx, yy, zz, xy, yz, zx) for modulus 1."""
    c = 1 / ((1 + NU) * (1 - 2 * NU))
    d = np.zeros((6, 6))
    d[:3, :3] = NU * c
    d[[0, 1, 2], [0, 1, 2]] = (1 - NU) * c
    d[[3, 4, 5], [3, 4, 5]] = 1 / (2 * (1 + NU))
    return d


def _strain(grad: np.ndarray) -> np.ndarray:
    """Strain matrix (6 x 3n) from shape function gradients (n x 3)."""
    b = np.zeros((6, 3 * len(grad)))
    for i, (gx, gy, gz) in enumerate(grad):
        b[:, 3 * i:3 * i + 3] = [(gx, 0, 0), (0, gy, 0), (0, 0, gz), (gy, gx, 0), (0, gz, gy),
                                 (gz, 0, gx)]
    return b


def _brick(h: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """One brick of size h and modulus 1: its stiffness (24 x 24) and the matrices giving the
    stress at the middle of each of its 6 sides (6 x 6 x 24). Wilson's incompatible modes are
    condensed out, which makes thin walls bend instead of locking up."""
    s = 2 * _N - 1.0

    def b_at(p):
        g = np.stack([s[:, 0] * (1 + s[:, 1] * p[1]) * (1 + s[:, 2] * p[2]),
                      s[:, 1] * (1 + s[:, 0] * p[0]) * (1 + s[:, 2] * p[2]),
                      s[:, 2] * (1 + s[:, 0] * p[0]) * (1 + s[:, 1] * p[1])], 1) / 8 * (2 / h)
        extra = np.diag(-2 * np.asarray(p, float)) * (2 / h)       # modes 1 - x^2, 1 - y^2, 1 - z^2
        return _strain(g), _strain(extra)

    d = _elastic()
    q = 1 / math.sqrt(3)
    vol = float(np.prod(h)) / 8
    kuu, kua, kaa = np.zeros((24, 24)), np.zeros((24, 9)), np.zeros((9, 9))
    for p in s * q:
        bu, ba = b_at(p)
        kuu += bu.T @ d @ bu * vol
        kua += bu.T @ d @ ba * vol
        kaa += ba.T @ d @ ba * vol
    rec = -np.linalg.solve(kaa, kua.T)                  # the modes from the corner movements
    sides = np.array([(-1, 0, 0), (1, 0, 0), (0, -1, 0), (0, 1, 0), (0, 0, -1), (0, 0, 1)], float)
    stress = np.stack([d @ (bu + ba @ rec) for bu, ba in map(b_at, sides)])
    return kuu + kua @ rec, stress


def _face_points(where: Any, spacing: float) -> np.ndarray:
    """Points spread over a face or faces."""
    faces = where if isinstance(where, (list, tuple)) else [where]
    out = []
    for f in faces:
        if not hasattr(f, "faces"):
            raise ValueError("fixed= and Load(...) take faces of the part, e.g. "
                             'face(part, "-Y", "largest")')
        for one in f.faces():
            vs, ts = one.tessellate(0.05, 0.3)
            v = np.array([[p.X, p.Y, p.Z] for p in vs])
            for a, b, c in ts:
                t = v[[a, b, c]]
                longest = max(np.linalg.norm(t[1] - t[0]), np.linalg.norm(t[2] - t[0]),
                              np.linalg.norm(t[2] - t[1]))
                n = max(1, min(200, int(math.ceil(longest / spacing))))
                i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
                ok = i + j <= n
                u, w = i[ok][:, None] / n, j[ok][:, None] / n
                out.append(t[0] + u * (t[1] - t[0]) + w * (t[2] - t[0]))
    return np.concatenate(out)


@dataclass
class StrengthResult:
    body: str
    load_n: float
    factor: float                   # times the given load before it breaks
    across_layers: bool             # it would fail by layers pulling apart
    at: tuple[float, float, float]  # the weakest spot
    moves_mm: float                 # how far the loaded place moves
    blocks: int
    block_mm: tuple[float, float, float]
    material: str
    notes: list[str] = field(default_factory=list)
    # for pictures: block centres and how much of their strength is used (0..1+ at breaking)
    centres: Any = None
    used: Any = None

    @property
    def verdict(self) -> str:
        return ("strong" if self.factor >= 3 else "ok for short loads" if self.factor >= 2 else
                "marginal" if self.factor >= 1 else "breaks")

    def summary(self) -> str:
        kg, holds = self.load_n / G, self.load_n * self.factor / G
        where = "x {:.0f}, y {:.0f}, z {:.0f}".format(*self.at)

        def w(v: float) -> str:
            return f"{v:.0f}" if v >= 10 else f"{v:.1f}"

        lines = [f"{self.body}: {self.verdict}. Estimated to break at about {w(holds)} kg, "
                 f"{self.factor:.1f}x the {w(kg)} kg load ({self.material}).",
                 f"Weakest at {where}: "
                 + ("the layers pull apart there." if self.across_layers else
                    "the plastic itself is overstressed there."),
                 f"Under the load it gives {self.moves_mm:.2f} mm."]
        if self.factor < 3:
            lines.append("To strengthen it: " + (
                "print it lying so the load runs along the layers (make_support_free with "
                "PrintSettings(load=...)), " if self.across_layers else "")
                + "thicken it there or fillet the inside corner, or use more walls "
                  "(PrintSettings(\"strong\")).")
        lines += self.notes
        lines.append("An estimate from typical material values: leave 3x for anything that always "
                     "carries weight, and never rely on it where a failure could hurt someone.")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {"body": self.body, "factor": round(self.factor, 2), "verdict": self.verdict,
                "load_kg": round(self.load_n / G, 3),
                "breaks_kg": round(self.load_n * self.factor / G, 2),
                "across_layers": self.across_layers, "at": [round(c, 1) for c in self.at],
                "moves_mm": round(self.moves_mm, 3), "blocks": self.blocks,
                "notes": self.notes, "summary": self.summary()}


def _blocks(mesh, limit: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """(how full each block is 0..1, block size, low corner, sub-samples per block)."""
    lo, hi = mesh.bounds
    ext = hi - lo
    fill = max(0.05, float(mesh.volume) / float(np.prod(ext)))
    pitch = max(0.4, (float(np.prod(ext)) * fill / limit) ** (1 / 3))
    for _ in range(6):
        n = np.maximum(2, np.round(ext / pitch)).astype(int)     # blocks end on the part's sides
        h = ext / n
        sub = 3
        fine = _sample(mesh, n * sub)
        full = fine.reshape(n[0], sub, n[1], sub, n[2], sub).mean(axis=(1, 3, 5))
        if (full > 0.2).sum() <= limit * 1.15:
            return full, h, lo, sub
        pitch *= 1.12
    return full, h, lo, sub


def _sample(mesh, n: np.ndarray) -> np.ndarray:
    """solid_grid with n[i] evenly spaced samples along each axis."""
    m = mesh.copy()
    lo, hi = m.bounds
    m.apply_translation(-lo)
    m.apply_scale((n + 1e-6) / (hi - lo))            # one sample per unit
    return solid_grid([m], 1.0)


def analyse(body: Body, prof: Profile, settings: dict[str, Any], up: np.ndarray,
            limit: int = MAX_BLOCKS) -> StrengthResult:
    """`up` is the direction the layers stack, in the body's own (design) coordinates;
    `settings` the print settings (walls, infill)."""
    from scipy.ndimage import distance_transform_edt, label
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import LinearOperator, cg
    from scipy.spatial import cKDTree

    mat = prof.material
    if not body.loads or body.fixed is None:
        raise ValueError(f"say how '{body.name}' is held and loaded: Body(part, name=..., "
                         "fixed=[face(part, ...)], loads=[Load(face(part, ...), kg=3)])")
    if mat.modulus_mpa < 300:
        raise ValueError(f"{mat.name} stretches far too much for this estimate (it assumes small "
                         "movements); it bends instead of breaking")
    mesh = print_mesh(body, "preview")
    full, h, lo, _ = _blocks(mesh, limit)
    solid = full > 0.2
    # only what hangs together with the held faces counts
    n = np.array(solid.shape)
    parts, count = label(solid)
    # solid shell, sparse inside: how deep is each block under the surface?
    depth = distance_transform_edt(np.pad(full > 0.5, 1), sampling=h)[1:-1, 1:-1, 1:-1]
    shell_mm = settings["walls"] * prof.line_width
    infill = settings["infill"] / 100
    # the share of the block that lies in the shell
    share = np.clip((shell_mm - (depth - h.mean())) / h.mean(), 0, 1)
    stiff = share + (1 - share) * max(infill ** 1.5, 0.005)
    e_mod = np.where(solid, full * stiff, 0)

    el = np.argwhere(solid)
    node = np.full(n + 1, -1, np.int64)
    corners = el[:, None, :] + _N[None]
    flat = np.unique(np.ravel_multi_index(corners.reshape(-1, 3).T, tuple(n + 1)))
    node.ravel()[flat] = np.arange(len(flat))
    conn = node[corners[..., 0], corners[..., 1], corners[..., 2]]
    xyz = lo + np.stack(np.unravel_index(flat, tuple(n + 1)), 1) * h
    tree = cKDTree(xyz)
    near = float(np.linalg.norm(h)) * 0.6

    def touched(where: Any, what: str) -> tuple[np.ndarray, np.ndarray]:
        pts = _face_points(where, float(h.min()) / 2)
        d, i = tree.query(pts, distance_upper_bound=near)
        ok = np.isfinite(d)
        if ok.mean() < 0.3:
            raise ValueError(f"the {what} isn't on '{body.name}' any more: take it from the "
                             "finished part, after the last cut")
        return np.unique(i[ok], return_counts=True)

    held, _ = touched(body.fixed, "fixed face")
    force = np.zeros((len(xyz), 3))
    loaded = []
    total = 0.0
    for ld in body.loads:
        idx, c = touched(ld.where, "loaded face")
        force[idx] += np.outer(c / c.sum(), np.array(ld.direction) * ld.force)
        loaded.append(idx)
        total += ld.force
    comp = parts[tuple(el.T)]
    node_comp = np.zeros(len(xyz), int)
    node_comp[conn.ravel()] = np.repeat(comp, 8)
    ok_comps = set(node_comp[held])
    if any(not set(node_comp[i]) <= ok_comps for i in loaded):
        raise ValueError(f"the loaded place isn't connected to what holds '{body.name}'")
    keep = np.isin(comp, list(ok_comps))
    el, conn, e_el = el[keep], conn[keep], (e_mod[tuple(el.T)] * mat.modulus_mpa)[keep]

    ke, sm = _brick(h)
    dof = (conn[:, :, None] * 3 + np.arange(3)).reshape(len(conn), 24)
    rows = np.repeat(dof, 24, axis=1).ravel()
    cols = np.tile(dof, (1, 24)).ravel()
    vals = (e_el[:, None] * ke.ravel()[None]).ravel()
    size = 3 * len(xyz)
    k = coo_matrix((vals, (rows, cols)), shape=(size, size)).tocsr()
    free = np.zeros(len(xyz), bool)
    free[conn.ravel()] = True
    free[held] = False
    fd = np.flatnonzero(np.repeat(free, 3))
    kf, f = k[fd][:, fd], force.ravel()[fd]
    u = np.zeros(size)
    if len(fd) < 24000:
        from scipy.sparse.linalg import splu

        u[fd] = splu(kf.tocsc()).solve(f)
    else:
        dg = 1 / np.sqrt(kf.diagonal())
        s = diags(dg)
        ks = (s @ kf @ s).tocsr()
        pre = _coarse(ks, dg, xyz[free], free, h)
        x, info = cg(ks, dg * f, rtol=1e-5, maxiter=6000,
                     M=LinearOperator(ks.shape, matvec=pre) if pre else None)
        if info:
            raise RuntimeError("the simulation didn't settle; try a simpler shape")
        u[fd] = dg * x

    # stress at the 6 side centres of every block, in the solid plastic
    st = np.einsum("kij,ej->eki", sm, u[dof]) * mat.modulus_mpa
    sx, sy, sz, txy, tyz, tzx = np.moveaxis(st, 2, 0)
    mises = np.sqrt(0.5 * ((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2)
                    + 3 * (txy ** 2 + tyz ** 2 + tzx ** 2))
    a, b, c = up
    pull = (sx * a * a + sy * b * b + sz * c * c
            + 2 * (txy * a * b + tyz * b * c + tzx * c * a))          # across the layers
    use_in = mises.max(1) / mat.strength_mpa
    use_z = np.maximum(pull, 0).max(1) / mat.strength_z_mpa
    use = np.maximum(use_in, use_z)
    # Right where it's held or loaded the numbers are an artefact of the model; blocks that are
    # mostly infill or mostly air don't decide either.
    rim = np.zeros(len(xyz), bool)
    rim[held] = True
    for i in loaded:
        rim[i] = True
    valid = (full[tuple(el.T)] > 0.6) & (share[tuple(el.T)] > 0.3) & ~rim[conn].any(1)
    if valid.sum() < 10:
        valid = full[tuple(el.T)] > 0.2
    order = np.flatnonzero(valid)[np.argsort(-use[valid])]
    # the worst few blocks, not a single spike
    top = order[:max(1, int(math.ceil(0.0005 * len(order))))]
    worst = float(np.mean(use[top]))
    centres = lo + (el + 0.5) * h
    moved = np.concatenate([np.linalg.norm(u.reshape(-1, 3)[i], axis=1) for i in loaded])
    notes = []
    thin = float(mesh.volume) / float(mesh.area) * 2
    if thin < 1.5 * float(h.max()):
        notes.append(f"Its walls (about {thin:.1f} mm) are only a block or two thick in this "
                     "simulation, so it's rougher than usual.")
    if float(moved.max()) > 0.1 * float(np.linalg.norm(h * n)):
        notes.append("It moves so far that the estimate isn't reliable: it's too flexible for this "
                     "load.")
    return StrengthResult(
        body=body.name, load_n=total, factor=1 / max(worst, 1e-9),
        across_layers=bool(np.mean(use_z[top]) >= np.mean(use_in[top])),
        at=tuple(float(v) for v in centres[top[0]]), moves_mm=float(moved.mean()),
        blocks=len(el), block_mm=tuple(float(v) for v in h), material=mat.name, notes=notes,
        centres=centres, used=np.where(valid, use, np.minimum(use, worst)))


def _coarse(ks, dg, xyz: np.ndarray, free: np.ndarray, h: np.ndarray):
    """A two-level preconditioner: groups of nodes move as rigid lumps. Cuts the iterations for
    long thin parts by 5-10x."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.linalg import splu

    cell = np.floor((xyz - xyz.min(0)) / (4.0 * h)).astype(int)
    _, g = np.unique(cell, axis=0, return_inverse=True)
    g = g.ravel()
    m = int(g.max()) + 1
    cen = np.stack([np.bincount(g, xyz[:, i]) for i in range(3)], 1) / np.bincount(g)[:, None]
    r = (xyz - cen[g]) / float(h.mean())
    nn = len(xyz)
    rows, cols, vals = [], [], []

    def add(axis, mode, v):
        rows.append(np.arange(nn) * 3 + axis)
        cols.append(g * 6 + mode)
        vals.append(v)

    for ax in range(3):
        add(ax, ax, np.ones(nn))
    for mode, (i, j) in enumerate(((1, 2), (2, 0), (0, 1))):       # turns about x, y, z
        add(j, 3 + mode, r[:, i])
        add(i, 3 + mode, -r[:, j])
    p = csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                   shape=(3 * nn, 6 * m))
    p = csr_matrix(p.multiply((1 / dg)[:, None]))                  # to the scaled unknowns
    ac = (p.T @ ks @ p).tocsc()
    ac = ac + csr_matrix((np.full(6 * m, 1e-9 * ac.diagonal().max()),
                          (np.arange(6 * m), np.arange(6 * m))), shape=ac.shape).tocsc()
    lu = splu(ac)
    pt = p.T.tocsr()
    return lambda x: x + p @ lu.solve(pt @ x)
