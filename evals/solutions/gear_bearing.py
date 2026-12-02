"""A planetary gear bearing that prints assembled: twist it once and it spins."""
from layercad import *

params = Params(
    sun=Param(12, min=9, max=24, help="teeth on the middle gear"),
    planet=Param(12, min=8, max=20, help="teeth on each planet"),
    planets=Param(4, options=[3, 4, 5, 6], help="the nearest number that fits is used"),
    module=Param(1.5, min=1, max=3, help="tooth size"),
    thickness=Param(12, min=6, max=25),
    bore=Param(8, min=0, max=12, help="hole through the middle (0 = none)"),
)


def model(p):
    n = min(planet_counts(p.sun, p.planet, p.module), key=lambda k: abs(k - p.planets))
    bore = min(p.bore, (p.sun - 2.5) * p.module - 3)          # leave a wall under the teeth
    sun, planets, ring = planetary(p.sun, p.planet, n, p.module, p.thickness, bore=max(bore, 0))
    return Scene(Body(sun, name="sun", color="#F2B705", filament=2),
                 Body(planets, name="planets", color="#E8E8E8", filament=3),
                 Body(ring, name="ring", color="#2C6FD3", filament=1))
