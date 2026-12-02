"""Reference: LEGO-compatible brick, studs up, tubes underneath."""
import math

from layercad import *

params = Params(nx=Param(4, min=2, max=12), ny=Param(2, min=2, max=6),
                grip=Param(0.0, min=-0.2, max=0.2, help="tune the clutch: + is tighter"))


def model(p):
    g = size("lego_brick")
    nx, ny = int(p.nx), int(p.ny)
    w, d, wall, roof = nx * g.stud_pitch - 0.2, ny * g.stud_pitch - 0.2, 1.5, 1.2
    brick = Box(w, d, g.brick_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    brick -= Box(w - 2 * wall, d - 2 * wall, g.brick_h - roof, align=(Align.CENTER, Align.CENTER, Align.MIN))
    tube_d = math.sqrt(2) * g.stud_pitch - g.stud_d + p.grip
    tube = Cylinder(tube_d / 2, g.brick_h - roof, align=(Align.CENTER, Align.CENTER, Align.MIN)) - Cylinder(g.stud_d / 2, 50)
    for i in range(nx - 1):
        for j in range(ny - 1):
            brick += Pos((i - (nx - 2) / 2) * g.stud_pitch, (j - (ny - 2) / 2) * g.stud_pitch,
                         0) * tube
    for i in range(nx):
        for j in range(ny):
            brick += Pos((i - (nx - 1) / 2) * g.stud_pitch, (j - (ny - 1) / 2) * g.stud_pitch,
                         g.brick_h) * Cylinder(g.stud_d / 2, g.stud_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Scene(Body(brick, name="brick", color="#D33A2C"))
