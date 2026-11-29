"""An L-bracket with two countersunk screw holes and a filleted inside corner."""
from layercad import *

params = Params(
    width=Param(30, min=10, max=80, help="how wide the bracket is"),
    leg=Param(40, min=20, max=100, help="length of each leg"),
    thickness=Param(4, min=2, max=10),
    screw=Param("M4", options=["M3", "M4", "M5"]),
)

print_settings = PrintSettings("strong")  # it carries a load: 4 walls, 40% gyroid


def model(p):
    base = Box(p.leg, p.width, p.thickness, align=(Align.MIN, Align.CENTER, Align.MIN))
    wall = Box(p.thickness, p.width, p.leg, align=(Align.MIN, Align.CENTER, Align.MIN))
    part = base + wall

    # Round the inside corner where the legs meet: it's the edge running along Y
    # closest to the inside of the L.
    inside = part.edges().filter_by(Axis.Y).sort_by_distance((p.thickness, 0, p.thickness))[0]
    part = fillet(inside, p.thickness)

    # One countersunk screw hole in each leg, centred on the flat part of the leg.
    base_top = face(part, "+Z", "largest")
    part -= on(base_top) * hole(screw=p.screw, through=True, head="countersunk")
    back = face(part, "-X", "largest")
    part -= on(back, at=(0, p.leg * 0.15)) * hole(screw=p.screw, through=True, head="countersunk")
    return Scene(Body(part, name="bracket", color="#2C6FD3"))
