"""Reference: 608 pillow block; the bearing presses in against a shoulder."""
from layercad import *

print_settings = PrintSettings("strong")
print_orientation = (90, 0, 0)                 # bearing axis up: a round, strong seat

params = Params(wall=Param(5, min=3, max=10), shoulder=Param(2, min=1.2, max=4))


def model(p):
    b = size("bearing_608")
    r, depth = b.d / 2 + p.wall, b.width + p.shoulder
    cz = r + 2
    body = Pos(0, 0, cz) * Rot(90, 0, 0) * Cylinder(r, depth)
    body += Box(2 * r, depth, cz, align=(Align.CENTER, Align.CENTER, Align.MIN))
    body += Box(2 * r + 30, 16, 7, align=(Align.CENTER, Align.CENTER, Align.MIN)) & Pos(0, 0, 0) * Box(200, depth, 50)
    front = Pos(0, -depth / 2, cz) * Rot(90, 0, 0)         # +Z out of the front face
    body -= front * hole(d=b.d, depth=b.width, fit="press")
    body -= front * hole(d=b.bore + 6, through=True)       # clears the inner ring and shaft
    for x in (-r - 8, r + 8):
        body -= Pos(x, 0, 7) * hole(screw="M4", depth=8, teardrop=True)
    return Scene(Body(body, name="block", color="#2C6FD3"))
