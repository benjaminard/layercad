"""A round coaster with a raised ring and a two-colour star inlay."""
import math

from printwright import *

params = Params(
    diameter=Param(90, min=50, max=140),
    thickness=Param(4, min=2.4, max=8),
    rim=Param(2, min=0, max=5, help="height of the raised rim"),
    star_points=Param(5, min=3, max=12),
)


def model(p):
    base = Cylinder(p.diameter / 2, p.thickness, align=(Align.CENTER, Align.CENTER, Align.MIN))
    if p.rim > 0:
        ring = Cylinder(p.diameter / 2, p.rim, align=(Align.CENTER, Align.CENTER, Align.MIN))
        ring -= Cylinder(p.diameter / 2 - 3, p.rim, align=(Align.CENTER, Align.CENTER, Align.MIN))
        base += Pos(0, 0, p.thickness) * ring
    base = fillet(base.edges().group_by(Axis.Z)[0], 1)  # soften the bottom edge

    # The star is cut 0.6 mm (three layers) into the top and filled with a second colour.
    depth = 0.6
    outer, inner, n = p.diameter * 0.3, p.diameter * 0.13, int(p.star_points)
    pts = [
        ((outer if i % 2 == 0 else inner) * math.sin(math.pi * i / n),
         (outer if i % 2 == 0 else inner) * math.cos(math.pi * i / n))
        for i in range(2 * n)
    ]
    star_2d = Polygon(*pts, align=None)
    star = Pos(0, 0, p.thickness - depth) * extrude(star_2d, depth, dir=(0, 0, 1))
    base -= star
    return Scene(
        Body(base, name="coaster", color="#222222", filament=1),
        Body(star, name="star", color="#F2B705", filament=2),
    )
