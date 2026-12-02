"""Reference: jar with a coarse screw lid."""
from layercad import *

params = Params(inner_d=Param(42, min=20, max=90), depth=Param(34, min=15, max=100),
                wall=Param(2, min=1.2, max=4), pitch=Param(3, min=2, max=5))


def model(p):
    thread_d = p.inner_d + 2 * p.wall + 1.24 * p.pitch     # a full wall under the thread
    r = thread_d / 2 + p.wall
    neck = 3 * p.pitch
    body_h = p.depth + p.wall - neck
    jar = Cylinder(r, body_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    jar = chamfer(jar.edges().group_by(Axis.Z)[0], 1)
    jar += Pos(0, 0, body_h) * threaded_rod(d=thread_d, pitch=p.pitch, length=neck)
    jar -= Pos(0, 0, p.wall) * Cylinder(p.inner_d / 2, 200, align=(Align.CENTER, Align.CENTER, Align.MIN))
    lid = Cylinder(r + p.wall, neck + p.wall, align=(Align.CENTER, Align.CENTER, Align.MIN))
    lid = chamfer(lid.edges().group_by(Axis.Z)[0], 1)
    lid = tap(lid, on(top(lid)), d=thread_d, pitch=p.pitch, depth=neck)
    return Scene(Body(jar, name="jar", color="#E8E8E8", group="jar"),
                 Body(Pos(2 * r + 12, 0, 0) * lid, name="lid", color="#D33A2C", group="lid"))
