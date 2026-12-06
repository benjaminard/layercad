"""Reference: a downloaded STL bracket, upright made 10 mm taller, two M3 holes added."""
from layercad import *


def model():
    m = remix("imports/bracket.stl")
    top = m.max.Z                                        # 30: the upright's top (x 0..4)
    m = m + Pos(0, 0, top - 1) * Box(4, 40, 11, align=(Align.MIN, Align.CENTER, Align.MIN))
    for y in (-12, 12):                                  # M3 clearance (3.4), through the upright
        m = m - Pos(2, y, top) * Rot(0, 90, 0) * Cylinder(1.7, 20)
    return Scene(Body(m, name="bracket", color="#2C6FD3"))
