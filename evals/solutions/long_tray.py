"""Reference: cable tray longer than the bed, split with sliding dovetails."""
from layercad import *

printer = "bambu_p1s"

params = Params(length=Param(400, min=100, max=900), width=Param(80, min=40, max=200),
                height=Param(40, min=20, max=80), wall=Param(6, min=3, max=10))


def model(p):
    tray = Box(p.length, p.width, p.height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    tray -= Pos(0, 0, 4) * Box(p.length - 2 * p.wall, p.width - 2 * p.wall, p.height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Scene(*split_to_fit(tray).bodies("tray", color="#2C6FD3"))
