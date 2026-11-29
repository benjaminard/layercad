"""Fit calibration: print this, then try the peg in each hole.

Holes 1-5 are sized for press, snug, sliding, loose and print_in_place fits on your
printer profile. If hole 3 ("sliding") is too tight
or too loose, adjust the fits in ~/.printwright/profiles/materials/<material>.toml.
"""
from printwright import *

params = Params(peg_d=Param(6, min=3, max=12, help="test peg diameter"))

FITS = ["press", "snug", "sliding", "loose", "print_in_place"]


def model(p):
    step = p.peg_d + 8
    plate = Box(step * len(FITS), 16, 4, align=(Align.MIN, Align.CENTER, Align.MIN))
    plate = chamfer(plate.edges().group_by(Axis.Z)[-1], 0.6)
    for i, name in enumerate(FITS):
        x = step * (i + 0.5)
        plate -= Pos(x, 2, 4) * hole(d=p.peg_d, through=True, fit=name)
        label = Pos(x, -5, 4 - 0.6) * extrude(Text(str(i + 1), font_size=5), 0.6, dir=(0, 0, 1))
        plate -= label
    pin = peg(d=p.peg_d, h=10) + Box(p.peg_d + 6, p.peg_d + 6, 2,
                                     align=(Align.CENTER, Align.CENTER, Align.MIN))
    pin = Pos(-p.peg_d - 8, 0, 0) * pin
    return Scene(Body(plate, name="plate", color="#2C6FD3", group="plate"),
                 Body(pin, name="peg", color="#F2B705", group="peg"))
