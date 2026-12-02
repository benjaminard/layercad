"""Reference: box with a snap-on lid."""
from layercad import *

params = Params(length=Param(51, min=20, max=150), width=Param(31, min=20, max=100),
                depth=Param(22, min=12, max=60), wall=Param(2, min=1.6, max=4))


def model(p):
    case = enclosure(p.length, p.width, p.depth, wall=p.wall, lid="snap")
    return Scene(*case.bodies(color="#2C6FD3", lid_color="#F2B705"))
