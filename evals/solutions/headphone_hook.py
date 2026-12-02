"""Reference: under-desk headphone hook, screwed up into the desk, printed on its side."""
from layercad import *

print_settings = PrintSettings("strong", load=(0, 0, -1))
print_orientation = (90, 0, 0)                 # on its side: layers run along the hook

params = Params(band=Param(40, min=20, max=60, help="headband width"),
                width=Param(40, min=24, max=60), drop=Param(35, min=25, max=60))


def model(p):
    t = 7
    plate = Pos(0, 0, p.drop + t) * Box(p.band + 2 * t, p.width, t, align=(Align.MIN, Align.CENTER, Align.MIN))
    back = Box(t, p.width, p.drop + 2 * t, align=(Align.MIN, Align.CENTER, Align.MIN))
    arm = Box(p.band + 2 * t, p.width, t, align=(Align.MIN, Align.CENTER, Align.MIN))
    lip = Pos(p.band + t, 0, 0) * Box(t, p.width, t + 8, align=(Align.MIN, Align.CENTER, Align.MIN))
    hook = plate + back + arm + lip
    for e_z in (t, p.drop + t):                # stiffen the two inside corners
        corner = hook.edges().filter_by(Axis.Y).sort_by_distance((t, 0, e_z))[0]
        hook = chamfer(corner, 5)
    for x in (t + 14, t + p.band - 6):         # heads sunk into the plate's underside
        hook -= Pos(x, 0, p.drop + t) * Rot(180, 0, 0) * hole(screw="M4", depth=t + 1,
                                                              head="countersunk")
    return Scene(Body(hook, name="hook", color="#8A94A6"))
