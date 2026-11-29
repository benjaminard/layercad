"""Reference: wall hook for towel loops, two M4 countersunk screws."""
from layercad import *

print_settings = PrintSettings("strong", load=(0, 0, -1))  # a towel hangs on it

params = Params(rod=Param(8, min=4, max=20, help="towel loop thickness"),
                width=Param(20, min=14, max=40))

print_orientation = (0, 90, 0)  # how it lies on the bed (found by make_support_free)


def model(p):
    t = 5
    plate = Box(p.width, t, 70, align=(Align.CENTER, Align.MIN, Align.MIN))
    arm = Box(p.width, p.rod + 2 * t, t, align=(Align.CENTER, Align.MIN, Align.MIN))
    lip = Pos(0, p.rod + t, 0) * Box(p.width, t, 14, align=(Align.CENTER, Align.MIN, Align.MIN))
    hook = plate + arm + lip
    front = face(hook, "+Y", "largest")
    for z in (8, 26):
        hook -= on(front, at=(0, z)) * hole(screw="M4", through=True, head="countersunk")
    return Scene(Body(hook, name="hook", color="#2C6FD3"))
