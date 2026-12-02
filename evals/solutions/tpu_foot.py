"""Reference: four TPU speaker feet with the screw head sunk well below the floor side."""
from layercad import *

print_settings = PrintSettings("flexible")

params = Params(d=Param(25, min=18, max=50), height=Param(10, min=8, max=25),
                count=Param(4, min=1, max=12))


def model(p):
    foot = Cylinder(p.d / 2, p.height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    foot = chamfer(foot.edges().group_by(Axis.Z)[-1], 1.5)
    foot -= Pos(0, 0, p.height) * hole(screw="M4", head="socket", through=True)
    step = p.d + 10
    return Scene(*[Body(Pos((i % 2) * step, (i // 2) * step, 0) * foot, name=f"foot {i + 1}",
                        color="#8A94A6", group=f"foot {i + 1}") for i in range(int(p.count))])
