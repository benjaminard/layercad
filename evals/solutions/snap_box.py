"""Reference: box with a snap-on lid: a ridge round the lid's skirt clicks into a groove."""
from layercad import *

params = Params(length=Param(54, min=20, max=150), width=Param(34, min=20, max=100),
                depth=Param(20, min=8, max=60, help="inside the box"),
                wall=Param(2, min=1.6, max=4))


def ridge(length, r):
    """A 45 degree ridge along X: prints without support on a vertical wall."""
    prof = Plane.YZ * Polygon((0, -r), (r, 0), (0, r), (-r, 0), align=None)
    return extrude(prof, length / 2, both=True)


def model(p):
    ow, ol, h = p.length + 2 * p.wall, p.width + 2 * p.wall, p.depth + p.wall
    box = Box(ow, ol, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    box -= Pos(0, 0, p.wall) * Box(p.length, p.width, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    gap, skirt_t, skirt_h = fit("sliding"), 1.3, 5
    # the lid is drawn as it prints: top on the bed, skirt up
    lid = Box(ow, ol, p.wall, align=(Align.CENTER, Align.CENTER, Align.MIN))
    sw, sl = p.length - 2 * gap, p.width - 2 * gap
    lid += Pos(0, 0, p.wall) * (Box(sw, sl, skirt_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
                                - Box(sw - 2 * skirt_t, sl - 2 * skirt_t, skirt_h, align=(Align.CENTER, Align.CENTER, Align.MIN)))
    for s in (-1, 1):
        lid += Pos(0, s * sl / 2, p.wall + 3) * ridge(sw * 0.5, 0.6)
        box -= Pos(0, s * p.width / 2, h - 3) * ridge(sw * 0.5 + 2, 0.7)
    lid = Pos(0, ol + 15, 0) * lid
    return Scene(Body(box, name="box", color="#2C6FD3", group="box"),
                 Body(lid, name="lid", color="#F2B705", group="lid"))
