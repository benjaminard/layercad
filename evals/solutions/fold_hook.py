"""Reference: fold-away hook. Printed flat: the wall plate is pin_hinge's leaf A (y < 0),
the arm is leaf B (y > 0); it swings up off the plate's plane to stick out of the wall."""
from layercad import *

params = Params(arm=Param(60, min=40, max=90), width=Param(40, min=30, max=60))


def model(p):
    d = 8
    hinge = pin_hinge(length=p.width, d=d, leaf=12, thickness=4)
    plate, arm = sorted(hinge.solids(), key=lambda s: s.center().Y)
    plate = Part(plate.wrapped) + Pos(0, -d / 2 - 1, 0) * Box(p.width, 46, 4, align=(Align.MIN, Align.MAX, Align.MIN))
    for x in (p.width * 0.25, p.width * 0.75):
        plate -= Pos(x, -32, 4) * hole(screw="M4", head="countersunk", through=True)
    arm = Part(arm.wrapped) + Pos(0, 10, 0) * Box(p.width, p.arm, 4,
                                                  align=(Align.MIN, Align.MIN, Align.MIN))
    # a lip at the arm's end so a bag strap can't slide off
    arm += Pos(0, 10 + p.arm - 5, 0) * Box(p.width, 5, 14, align=(Align.MIN, Align.MIN, Align.MIN))
    arm = chamfer(arm.edges().filter_by(Axis.X).sort_by(Axis.Z)[-1:], 1.5)
    return Scene(Body(plate, name="plate", color="#2C6FD3"),
                 Body(arm, name="arm", color="#2C6FD3",
                      swing=hinge_swing(d=d, range=(0, 100))))
