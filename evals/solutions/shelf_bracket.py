"""Reference: support-free shelf bracket with a 45 deg brace, two M5 screws."""
from layercad import *

params = Params(depth=Param(150, min=80, max=250), width=Param(25, min=15, max=50))

print_settings = PrintSettings("strong")
print_orientation = (90, 0, 0)  # lie on its side: the triangle prints flat, no supports


def model(p):
    t = 6
    wall = Box(t, p.width, p.depth, align=(Align.MIN, Align.CENTER, Align.MIN))
    shelf = Pos(0, 0, p.depth - t) * Box(p.depth, p.width, t,
                                        align=(Align.MIN, Align.CENTER, Align.MIN))
    brace = extrude(Plane.XZ * Polygon((t, 20), (t, 30), (p.depth - 30, p.depth - t),
                                       (p.depth - 20, p.depth - t), align=None),
                    p.width / 2, both=True)
    part = wall + shelf + brace
    back = face(part, "-X", "largest")
    for up in (-35, 35):
        part -= on(back, at=(0, up)) * hole(screw="M5", through=True, head="countersunk")
    return Scene(Body(part, name="bracket", color="#2C6FD3"))
