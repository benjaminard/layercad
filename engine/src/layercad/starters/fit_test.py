"""Fit gauge: print it, then try the peg in each hole and tell LayerCAD three holes.

    press    the first hole the peg goes into at all (pushed hard)
    sliding  the first hole it slides into by hand, smoothly
    loose    the first hole where it wobbles or drops through

The numbers on the plate are the gap in hundredths of a mm. In the app: Fits > Calibrate;
or `layercad calibrate --press 5 --sliding 15 --loose 25`; or tell Claude.
Every model then uses your printer's real fits for this printer, material and nozzle.
"""
from layercad import *
from layercad.lib.gauges import fit_gauge

params = Params(peg_d=Param(6, min=4, max=10, help="test peg diameter"))


def model(p):
    plate, pin = fit_gauge(p.peg_d)
    return Scene(Body(plate, name="gauge", color="#2C6FD3", group="gauge"),
                 Body(Pos(0, -40, 0) * pin, name="peg", color="#F2B705", group="peg"))
