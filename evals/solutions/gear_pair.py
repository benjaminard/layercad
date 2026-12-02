"""Reference: 20 and 40 tooth gears, meshed with a little backlash."""
from bd_warehouse.gear import SpurGear

from layercad import *

params = Params(module=Param(1.5, min=1, max=4), teeth_a=Param(20, min=12, max=60),
                teeth_b=Param(40, min=12, max=80), thickness=Param(8, min=3, max=20),
                bore=Param(5, min=2, max=12))


def gear(p, teeth):
    g = SpurGear(module=p.module, tooth_count=int(teeth), pressure_angle=20,
                 thickness=p.thickness, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return g - Pos(0, 0, p.thickness) * hole(d=p.bore, through=True, fit="sliding")


def model(p):
    centre = p.module * (p.teeth_a + p.teeth_b) / 2 + 0.15     # 0.15: printed backlash
    # turn B so that one of its gaps faces A's tooth
    b = Pos(centre, 0, 0) * Rot(0, 0, 180 + 180 / p.teeth_b) * gear(p, p.teeth_b)
    return Scene(Body(gear(p, p.teeth_a), name="gear a", color="#2C6FD3", group="a"),
                 Body(b, name="gear b", color="#F2B705", group="b"))
