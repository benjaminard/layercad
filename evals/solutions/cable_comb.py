"""Reference: cable comb, cables in a ring around the centre, each slot open to the edge."""
import math

from layercad import *

params = Params(count=Param(6, min=3, max=16), cable_d=Param(6, min=3, max=12),
                thickness=Param(8, min=5, max=15))


def model(p):
    n, d = int(p.count), p.cable_d + 0.4                # a little room round each cable
    pitch = d + 3
    R = max(n * pitch / (2 * math.pi), d)              # ring the cables sit on
    comb = Cylinder(R + d / 2 + 3, p.thickness, align=(Align.CENTER, Align.CENTER, Align.MIN))
    for i in range(n):
        a = 360 * i / n
        at = Rot(0, 0, a) * Pos(R, 0, 0)
        comb -= at * Cylinder(d / 2, 3 * p.thickness)
        # snap-in throat a bit narrower than the cable, out to the rim
        comb -= at * Pos(d, 0, 0) * Box(2 * d, d * 0.8, 3 * p.thickness)
    comb -= Cylinder(max(R - d / 2 - 3, 2), 3 * p.thickness)   # light centre
    return Scene(Body(comb, name="comb", color="#333333"))
