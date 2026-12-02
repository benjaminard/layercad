"""Reference: 20 and 40 tooth gears, meshed."""
from layercad import *

params = Params(module=Param(1.5, min=1, max=3), teeth_a=Param(20, min=12, max=40),
                teeth_b=Param(40, min=12, max=60), thickness=Param(8, min=3, max=20),
                bore=Param(5, min=2, max=8))


def model(p):
    a, b = gear_pair(p.teeth_a, p.teeth_b, p.module, p.thickness, bore=p.bore)
    return Scene(Body(a, name="gear a", color="#2C6FD3", group="a"),
                 Body(b, name="gear b", color="#F2B705", group="b"))
