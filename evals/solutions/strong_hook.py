"""A coat hook that says what it must hold: strength_check tells how many kg break it."""
from layercad import *

params = Params(
    kg=Param(8, min=1, max=12, unit="kg", help="what it has to carry"),
    thickness=Param(10, min=8, max=14),
    width=Param(22, min=14, max=40),
    reach=Param(40, min=25, max=70),
)

print_settings = PrintSettings("strong", load=(0, 0, -1))
print_orientation = (0, 90, 0)                 # on its side: layers run along the hook


def model(p):
    t = p.thickness
    plate = Box(p.width, 6, 80, align=(Align.CENTER, Align.MIN, Align.MIN))
    arm = Pos(0, 5, 10) * Box(p.width, p.reach + 1, t, align=(Align.CENTER, Align.MIN, Align.MIN))
    tip = Pos(0, 6 + p.reach - t, 10) * Box(p.width, t, t + 14,
                                            align=(Align.CENTER, Align.MIN, Align.MIN))
    hook = plate + arm + tip
    for z in (10, 10 + t):                     # the corner that carries the load
        edge = hook.edges().filter_by(Axis.X).sort_by_distance((0, 6, z))[0]
        hook = fillet(edge, min(8, 0.9 * (10 if z == 10 else 14)))
    for up in (-30, 30):
        hook -= Pos(0, 6, 40 + up) * Rot(-90, 0, 0) * hole(screw="M4", depth=7, head="countersunk")
    heads = [f for f in hook.faces() if f.geom_type == GeomType.CONE]
    seat = hook.faces().filter_by(GeomType.PLANE).sort_by_distance((0, 6 + p.reach / 2, 10 + t))[0]
    return Scene(Body(hook, name="hook", color="#2C6FD3", fixed=heads, loads=[Load(seat, kg=p.kg)]))
