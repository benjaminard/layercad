"""Reference: a flexi snake: a tapered body cut into captive links."""
from layercad import *

params = Params(length=Param(150, min=110, max=230), height=Param(9, min=6, max=14),
                links=Param(7, min=5, max=8))


def model(p):
    L, w = p.length, 20
    side = [(-L / 2, 4), (-0.45 * L, 9), (-0.4 * L, w / 2 + 1), (-0.3 * L, 9), (0.3 * L, 8.5),
            (L / 2, 2)]
    body = extrude(Polygon(*side, *[(x, -y) for x, y in reversed(side)], align=None), p.height,
                   dir=(0, 0, 1))
    body = chamfer(body.edges().group_by(Axis.Z)[-1], 1.2)
    n = int(p.links) - 1
    cuts = [(-0.28 + 0.56 * i / (n - 1)) * L for i in range(n)]
    for y in (-4, 4):
        body -= Pos(-0.42 * L, y, p.height) * hole(d=3, depth=1)
    return Scene(Body(articulate(body, at=cuts, axis="X", angle=35), name="snake", color="#3BA776"))
