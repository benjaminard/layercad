"""Reference: NEMA 17 L bracket with gussets, printed on its motor face."""
from layercad import *

print_settings = PrintSettings("strong")

params = Params(thickness=Param(5, min=4, max=8), foot=Param(35, min=25, max=60))


def model(p):
    m = size("nema17")
    t, w = p.thickness, m.face + 12            # 6 mm gusset walls outside the motor
    part = Box(w, m.face + t, t, align=(Align.CENTER, Align.MIN, Align.MIN))
    part += Box(w, t, p.foot, align=(Align.CENTER, Align.MIN, Align.MIN))
    tri = Polygon((0, 0), (m.face, 0), (0, p.foot), align=None)
    for x in (-w / 2, w / 2 - 4):
        part += Pos(x, 0, 0) * extrude(Plane.YZ * tri, 4, dir=(1, 0, 0))
    cy = t + m.face / 2
    part -= Pos(0, cy, t) * hole(d=m.pilot_d, through=True, fit="loose")
    for x in (-m.hole_spacing / 2, m.hole_spacing / 2):
        for y in (-m.hole_spacing / 2, m.hole_spacing / 2):
            part -= Pos(x, cy + y, t) * hole(screw="M3", through=True)
    for x in (-13, 13):
        part -= Pos(x, t, p.foot - 12) * Rot(-90, 0, 0) * hole(screw="M5", depth=t + 1)
    return Scene(Body(part, name="mount", color="#8A94A6"))
