"""Reference: oven knob on a 6 mm D shaft, printed top down so the bore needs no support."""
import math

from layercad import *

print_orientation = (180, 0, 0)

params = Params(d=Param(35, min=20, max=60), height=Param(18, min=12, max=30),
                shaft=Param(6, min=4, max=10), flat=Param(5, min=3, max=9, help="across the D"))


def model(p):
    knob = Cylinder(p.d / 2 + 1.5, p.height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    n = 16
    for i in range(n):                         # flutes to grip
        a = 2 * math.pi * i / n
        knob -= Pos((p.d / 2 + 3) * math.cos(a), (p.d / 2 + 3) * math.sin(a), 0) * \
            Cylinder(2.8, 3 * p.height)
    bore = Rot(180, 0, 0) * hole(d=p.shaft, depth=p.height - 4, fit="snug")
    r = p.shaft / 2
    bore -= Pos(p.flat - r + fit("snug"), 0, 0) * Box(
        r, 2 * p.shaft, 3 * p.height, align=(Align.MIN, Align.CENTER, Align.CENTER))
    knob -= bore
    knob -= Pos(p.d / 4, 0, p.height - 0.8) * Box(p.d / 2 - 5, 2, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Scene(Body(knob, name="knob", color="#8A94A6"))
