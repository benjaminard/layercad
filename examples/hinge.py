"""A print-in-place hinge: prints flat in one piece and folds straight off the bed."""
from printwright import *

params = Params(
    length=Param(40, min=20, max=120),
    knuckle=Param(8, min=6, max=16, help="knuckle diameter"),
    leaf=Param(18, min=8, max=60, help="width of each leaf"),
    knuckles=Param(5, options=[3, 5, 7, 9]),
    screws=Param(True, help="countersunk M3 holes in each leaf"),
)


def model(p):
    part = pin_hinge(length=p.length, d=p.knuckle, leaf=p.leaf, knuckles=p.knuckles)
    if p.screws:
        clear = p.knuckle / 2 + fit("print_in_place")
        for x in (p.length * 0.25, p.length * 0.75):
            for y in (-(clear + p.leaf / 2), clear + p.leaf / 2):
                part -= Pos(x, y, 2.4) * hole(screw="M3", through=True, head="countersunk")
    return Scene(Body(part, name="hinge", color="#2C6FD3"))
