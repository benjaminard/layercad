"""Reference: bud vase; walls and print settings that hold water."""
from layercad import *

print_settings = PrintSettings("watertight")

params = Params(height=Param(150, min=80, max=220), wall=Param(2.4, min=1.6, max=4))


def model(p):
    def profile_(inset, z0):
        h = p.height
        return [(30 - inset, z0), (34 - inset, h * 0.3), (15 - inset, h * 0.75),
                (17 - inset, h)]

    def solid(pts):
        return revolve(Plane.XZ * Polygon((0, pts[0][1]), *pts, (0, pts[-1][1]), align=None),
                       Axis.Z)

    vase = solid(profile_(0, 0)) - solid(profile_(p.wall, 3))
    vase = chamfer(vase.edges().group_by(Axis.Z)[0], 1)
    return Scene(Body(vase, name="vase", color="#2C6FD3"))
