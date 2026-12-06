"""Reference: a lid for a downloaded jar, its thread cut by a copy of the jar's own neck."""
from layercad import *

params = Params(wall=Param(2.4, min=1.6, max=4))


def model(p):
    jar = remix("imports/jar.stl")
    t = jar.find_thread()                          # the neck's thread, measured
    z0 = t.origin[2] + 0.4                         # clear of the jar's shoulder
    cap = Pos(0, 0, z0) * Cylinder(t.major_d / 2 + p.wall, t.length + 1 + p.wall,
                                   align=(Align.CENTER, Align.CENTER, Align.MIN))
    cap = chamfer(cap.edges().group_by(Axis.Z)[-1], 1)
    lid = as_mesh(cap) - jar.thread_cutter(t)      # pitch and phase match: it screws on
    return Scene(Body(jar, name="jar", color="#E8E8E8", group="jar"),
                 Body(lid, name="lid", color="#D33A2C", group="lid", orientation=(180, 0, 0)))
