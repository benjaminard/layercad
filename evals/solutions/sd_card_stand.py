"""Reference: eight SD cards on edge, half sticking out."""
from layercad import *

params = Params(cards=Param(8, min=1, max=20), pitch=Param(8, min=5, max=15),
                depth=Param(16, min=10, max=25))


def model(p):
    sd = size("sd_card")
    w, l, h = sd.width + 12, p.pitch * p.cards + 6, p.depth + 3
    block = Box(w, l, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    block = chamfer(block.edges().group_by(Axis.Z)[-1], 1)
    gap = fit("loose")
    for i in range(int(p.cards)):
        y = (i - (p.cards - 1) / 2) * p.pitch
        block -= Pos(0, y, 3) * Box(sd.width + 2 * gap, sd.thickness + 2 * gap, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Scene(Body(block, name="stand", color="#8A94A6"))
