"""Reference: 60 x 40 x 30 box with a sliding lid in grooves, printed as two pieces."""
from layercad import *

params = Params(length=Param(60, min=30, max=150), width=Param(40, min=20, max=100),
                height=Param(30, min=15, max=80), wall=Param(2, min=1.2, max=4))


def model(p):
    lid_t = 1.6
    groove_depth = 1.2
    box = Box(p.length, p.width, p.height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    box -= Pos(0, 0, p.wall) * Box(p.length - 2 * p.wall, p.width - 2 * p.wall, p.height,
                                   align=(Align.CENTER, Align.CENTER, Align.MIN))
    # groove for the lid: open at the +X end; 45 deg top so it prints without support
    slot_w = p.width - 2 * p.wall + 2 * groove_depth
    gz = p.height - 1.2 - lid_t
    groove = Pos(p.wall, 0, gz) * Box(p.length, slot_w, lid_t + 2 * fit("sliding"),
                                      align=(Align.CENTER, Align.CENTER, Align.MIN))
    box -= groove
    box -= Pos(p.wall, 0, gz + lid_t) * Box(p.length, p.width - 2 * p.wall, 2,
                                            align=(Align.CENTER, Align.CENTER, Align.MIN))
    lid = Box(p.length - p.wall, slot_w - 2 * fit("sliding"), lid_t,
              align=(Align.CENTER, Align.CENTER, Align.MIN))
    lid = Pos(0, p.width + 15, 0) * lid
    return Scene(Body(box, name="box", color="#2C6FD3", group="box"),
                 Body(lid, name="lid", color="#F2B705", group="lid"))
