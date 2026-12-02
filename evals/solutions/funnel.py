"""Reference: funnel, printed mouth down; a 45 degree cone needs no support."""
from layercad import *

print_orientation = (180, 0, 0)

params = Params(mouth=Param(80, min=40, max=160), spout=Param(10, min=5, max=30),
                spout_len=Param(30, min=10, max=60), wall=Param(1.6, min=1.2, max=3))


def model(p):
    ro, rs = p.mouth / 2, p.spout / 2
    cone_h = (ro - rs) * 1.1
    z1, z2 = p.spout_len, p.spout_len + cone_h
    z3 = z2 + 5

    def solid(inset, lo, hi):
        pts = [(0, lo), (rs - inset, lo), (rs - inset, z1), (ro - inset, z2), (ro - inset, hi),
               (0, hi)]
        return revolve(Plane.XZ * Polygon(*pts, align=None), Axis.Z)

    part = solid(0, 0, z3) - solid(p.wall, -1, z3 + 1)
    return Scene(Body(part, name="funnel", color="#F2B705"))
