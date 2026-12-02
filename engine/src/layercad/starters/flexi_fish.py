"""A flexi fish: any flat-bottomed shape, cut into links that print in place and flop."""
from layercad import *

params = Params(
    length=Param(120, min=80, max=200),
    height=Param(10, min=6, max=20),
    angle=Param(35, min=15, max=50, help="how far each joint bends"),
)


def model(p):
    L, w = p.length, p.length * 0.32
    outline = [(-0.5, 0), (-0.42, 0.28), (-0.25, 0.46), (0, 0.5), (0.2, 0.4), (0.34, 0.25),
               (0.5, 0.55)]
    side = [(x * L, y * w) for x, y in outline]
    fish_2d = Polygon(*side, (0.43 * L, 0), *[(x, -y) for x, y in reversed(side[1:])], align=None)
    fish = extrude(fish_2d, p.height, dir=(0, 0, 1))
    fish = chamfer(fish.edges().group_by(Axis.Z)[-1], 1.5)
    for s in (-1, 1):                                        # eyes
        fish -= Pos(-0.38 * L, s * 0.1 * w, p.height) * hole(d=4, depth=1.2)
    fish = articulate(fish, at=[-0.14 * L, 0.03 * L, 0.2 * L], axis="X", angle=p.angle)
    return Scene(Body(fish, name="fish", color="#F28C28"))
