"""Reference: SKADIS holder for four screwdrivers: a shelf with gussets on the mount."""
from layercad import *

params = Params(count=Param(4, min=1, max=6), shaft=Param(8, min=3, max=12),
                pitch=Param(28, min=20, max=45))

print_orientation = (180, 0, 0)                # shelf on the bed


def model(p):
    w, t, depth, h = p.pitch * p.count, 5, 34, 44
    part = skadis_mount(w, h)
    part += Pos(0, 4, h - t) * Box(w, depth, t, align=(Align.CENTER, Align.MIN, Align.MIN))
    tri = Polygon((3, h - t), (3, 8), (4 + depth * 0.8, h - t), align=None)
    for x in (-w / 2, w / 2 - 4):
        part += Pos(x, 0, 0) * extrude(Plane.YZ * tri, 4, dir=(1, 0, 0))
    for i in range(int(p.count)):
        x = (i - (p.count - 1) / 2) * p.pitch
        part -= Pos(x, 4 + depth * 0.55, h) * hole(d=p.shaft, through=True, fit="loose")
    return Scene(Body(part, name="holder", color="#8A94A6"))
