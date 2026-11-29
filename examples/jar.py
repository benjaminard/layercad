"""A screw-top jar: coarse printable threads, lid printed separately."""
from printwright import *

params = Params(
    diameter=Param(60, min=30, max=120, help="outside diameter of the jar"),
    height=Param(50, min=20, max=150),
    wall=Param(2, min=1.2, max=4),
    pitch=Param(3, min=2, max=5, help="thread pitch; coarse prints best"),
)


def model(p):
    r = p.diameter / 2
    thread_d = p.diameter - 2 * p.wall          # threads sit on the jar's neck
    neck_h = 4 * p.pitch
    body = Cylinder(r, p.height - neck_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    body = chamfer(body.edges().group_by(Axis.Z)[0], 1)   # chamfer, not fillet, on the bed edge
    neck = Pos(0, 0, p.height - neck_h) * threaded_rod(d=thread_d, pitch=p.pitch, length=neck_h)
    jar = body + neck
    inner_r = thread_d / 2 - 0.62 * p.pitch - p.wall   # thread root minus a full wall
    jar -= Pos(0, 0, p.wall) * Cylinder(inner_r, p.height,
                                         align=(Align.CENTER, Align.CENTER, Align.MIN))

    # Lid: printed upside down (top on the bed), threads inside.
    lid_h = neck_h + p.wall
    lid = Cylinder(r + p.wall, lid_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    lid = chamfer(lid.edges().group_by(Axis.Z)[0], 1)
    lid = tap(lid, on(top(lid)), d=thread_d, pitch=p.pitch, depth=neck_h)
    lid = Pos(p.diameter + 15, 0, 0) * lid
    return Scene(
        Body(jar, name="jar", color="#E8E8E8", filament=1, group="jar"),
        Body(lid, name="lid", color="#D33A2C", filament=2, group="lid"),
    )
