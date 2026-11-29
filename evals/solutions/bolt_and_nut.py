"""Reference: printable M10 bolt with hex head, and a matching nut."""
import math

from layercad import *

params = Params(length=Param(30, min=10, max=80))


def model(p):
    af = 16  # across flats, M10 hex
    head = extrude(RegularPolygon(af / 2 / math.cos(math.pi / 6), 6), 7, dir=(0, 0, 1))
    head = chamfer(head.edges().group_by(Axis.Z)[-1], 0.8)
    bolt = head + Pos(0, 0, 7) * threaded_rod("M10", p.length)
    nut = extrude(RegularPolygon(af / 2 / math.cos(math.pi / 6), 6), 8, dir=(0, 0, 1))
    nut = tap(nut, on(top(nut)), "M10", depth=8)
    nut = Pos(30, 0, 0) * nut
    return Scene(Body(bolt, name="bolt", color="#888888", group="bolt"),
                 Body(nut, name="nut", color="#D33A2C", group="nut"))
