"""Reference: desk-edge clip for three 6 mm cables, one M3 screw."""
from layercad import *

params = Params(cable_d=Param(6, min=3, max=10), cables=Param(3, min=1, max=6))


def model(p):
    pitch = p.cable_d + 3
    length = pitch * p.cables + 16
    base = Box(length, 16, 4, align=(Align.MIN, Align.CENTER, Align.MIN))
    clip = base + Pos(0, 0, 4) * Box(length - 14, 16, p.cable_d + 2,
                                     align=(Align.MIN, Align.CENTER, Align.MIN))
    for i in range(int(p.cables)):
        x = 4 + pitch * (i + 0.5)
        # vertical slot down to a round seat the cable snaps into
        clip -= Pos(x, 0, 4 + p.cable_d / 2 + 1) * Rot(90, 0, 0) * Cylinder(
            p.cable_d / 2 + fit("snug"), 20)
        clip -= Pos(x, 0, 4 + p.cable_d + 2) * Box(p.cable_d * 0.75, 20, p.cable_d,
                                                  align=(Align.CENTER, Align.CENTER, Align.CENTER))
    clip -= Pos(length - 7, 0, 4) * hole(screw="M3", through=True, head="countersunk")
    return Scene(Body(clip, name="clip", color="#222222"))
