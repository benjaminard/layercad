"""Reference: phone stand at ~65 degrees with a cable slot."""
import math

from layercad import *

params = Params(phone_t=Param(12, min=6, max=20), angle=Param(65, min=50, max=80))

print_orientation = (0, 0, 0)  # how it lies on the bed (found by make_support_free)


def model(p):
    w = 70
    a = math.radians(p.angle)
    back_len = 100
    top = (40 + back_len * math.cos(a), back_len * math.sin(a))
    profile = Polygon((0, 0), (110, 0), (110, 8), (48, 8), (48 + 4, 22), (40, 22), (40, 8),
                      (40 - p.phone_t - 2, 8), (40 - p.phone_t - 2, 4), (8, 4),
                      (top[0] - 70, top[1]), (top[0] - 78, top[1] - 4), align=None)
    stand = extrude(Plane.XZ * profile, w / 2, both=True)
    stand -= Pos(40 - p.phone_t / 2 - 1, 0, 0) * Box(p.phone_t + 2, 14, 30,
                                                     align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Scene(Body(stand, name="stand", color="#222222"))
