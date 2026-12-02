"""A planetary gear bearing that prints assembled: twist it once and it spins."""
from layercad import *

params = Params(
    sun=Param(12, min=9, max=24, help="teeth on the middle gear"),
    planet=Param(12, min=8, max=20, help="teeth on each planet"),
    planets=Param(4, options=[3, 4, 5, 6]),
    module=Param(1.5, min=1, max=3, help="tooth size"),
    thickness=Param(12, min=6, max=25),
    bore=Param(8, min=0, max=12, help="hole through the middle (0 = none)"),
)


def model(p):
    sun, planets, ring = planetary(int(p.sun), int(p.planet), int(p.planets), p.module,
                                   p.thickness, bore=p.bore)
    return Scene(Body(sun, name="sun", color="#F2B705", filament=2),
                 Body(planets, name="planets", color="#E8E8E8", filament=3),
                 Body(ring, name="ring", color="#2C6FD3", filament=1))
