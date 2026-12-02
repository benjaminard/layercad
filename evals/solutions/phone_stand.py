"""Reference: phone stand. The phone leans back at `angle` on a slab, its foot in a trough."""
import math

from layercad import *

params = Params(phone_t=Param(12, min=6, max=20, help="phone thickness, with its case"),
                angle=Param(65, min=50, max=80, help="lean from horizontal"),
                width=Param(70, min=50, max=100))

print_orientation = (90, 0, 0)  # on its side: every face is a wall


def model(p):
    a = math.radians(p.angle)
    back = (math.cos(a), math.sin(a))          # up along the phone
    out = (-math.sin(a), math.cos(a))          # from the slab towards the user
    t, gap, length = 5, p.phone_t + 1, 95

    def at(u, v):                              # u along the phone, v out of the slab
        return (u * back[0] + v * out[0], u * back[1] + v * out[1])

    slab = Polygon(at(-t, -t), at(length, -t), at(length, 0), at(-t, 0), align=None)
    sole = Polygon(at(-t, -t), at(0, -t), at(0, gap + t), at(-t, gap + t), align=None)
    lip = Polygon(at(-t, gap), at(12, gap), at(12, gap + t), at(-t, gap + t), align=None)
    top_ = at(length - 15, -t)
    foot_z = at(-t, -t)[1] - 4
    foot_x = at(-t, gap + t)[0]
    base = Polygon((foot_x, foot_z), (top_[0] + 25, foot_z), (top_[0] + 25, foot_z + 5),
                   (foot_x, foot_z + 5), align=None)
    leg = Polygon((top_[0] + 19, foot_z), (top_[0] + 25, foot_z), at(length - 10, -t + 1),
                  at(length - 18, -t + 1), align=None)
    front = Polygon((foot_x, foot_z), at(-t, -t), at(0, 0), at(0, gap + t), at(-t, gap + t),
                    align=None)
    stand = extrude(Plane.XZ * (slab + sole + lip + base + leg + front), p.width / 2, both=True)
    # the charging cable comes up through the trough
    mid = at(0, gap / 2)
    stand -= Pos(mid[0], 0, mid[1]) * Rot(0, 90 - p.angle, 0) * Box(gap, 14, 60)
    return Scene(Body(stand, name="stand", color="#8A94A6"))
