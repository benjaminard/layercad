"""Reference: a 220 mm saucer split to fit an A1 mini (180 mm bed)."""
from layercad import *

params = Params(d=Param(220, min=150, max=300), height=Param(20, min=10, max=40),
                wall=Param(3, min=2, max=5))


def model(p):
    r = p.d / 2
    s = Cylinder(r, p.height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    s -= Pos(0, 0, p.wall) * Cylinder(r - p.wall, p.height,
                                      align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Scene(*split_to_fit(s).bodies("saucer", color="#B5651D"))
