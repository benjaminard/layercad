"""Reference: Raspberry Pi 4 tray; M2.5 screws cut their thread in the standoffs."""
from layercad import *

params = Params(wall=Param(2, min=1.2, max=4), standoff=Param(5, min=3, max=12),
                height=Param(22, min=12, max=40))


def model(p):
    pi = size("raspberry_pi_4")
    gap = 1.0
    iw, il = pi.width + 2 * gap, pi.height + 2 * gap
    tray = Box(iw + 2 * p.wall, il + 2 * p.wall, p.height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    tray = fillet(tray.edges().filter_by(Axis.Z), 2.5)
    tray -= Pos(0, 0, p.wall) * Box(iw, il, p.height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    x0 = -pi.width / 2 + pi.hole_inset         # the holes sit towards the SD card end
    y0 = -pi.height / 2 + pi.hole_inset
    for x in (x0, x0 + pi.hole_spacing_x):
        for y in (y0, y0 + pi.hole_spacing_y):
            tray += Pos(x, y, p.wall) * Cylinder(3, p.standoff, align=(Align.CENTER, Align.CENTER, Align.MIN))
            tray -= Pos(x, y, p.wall + p.standoff) * hole(screw="M2.5", fit="tap",
                                                          depth=p.standoff)
    z = p.wall + p.standoff                    # ports: open to the top, so no bridges
    tray -= Pos(-8, -il / 2, z) * Box(62, 4 * p.wall, 50, align=(Align.CENTER, Align.CENTER, Align.MIN))        # USB-C, HDMI, audio
    tray -= Pos(iw / 2, 0, z) * Box(4 * p.wall, 52, 50, align=(Align.CENTER, Align.CENTER, Align.MIN))          # USB, Ethernet
    tray -= Pos(-iw / 2, 0, p.wall + 1) * Box(4 * p.wall, 16, 50, align=(Align.CENTER, Align.CENTER, Align.MIN))   # SD card
    return Scene(Body(tray, name="tray", color="#8A94A6"))
