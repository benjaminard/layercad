"""Reference: drill bit stand, sizes engraved in front of each hole."""
from layercad import *

params = Params(height=Param(32, min=20, max=60), gap=Param(9, min=6, max=20))

SIZES = [3, 4, 5, 6, 8, 10]


def model(p):
    length = sum(SIZES) + p.gap * (len(SIZES) + 1)
    block = Box(length, 34, p.height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    block = chamfer(block.edges().group_by(Axis.Z)[-1], 1)
    face_ = top(block)
    x = -length / 2 + p.gap
    for d in SIZES:
        block -= on(face_, at=(x + d / 2, 6)) * hole(d=d, depth=p.height - 4, fit="loose")
        block -= on(face_, at=(x + d / 2, -8)) * engrave(str(d), size=7, depth=0.8)
        x += d + p.gap
    return Scene(Body(block, name="stand", color="#8A94A6"))
