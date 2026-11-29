"""A sign longer than the printer: split_to_fit cuts it into pieces joined by a sliding
dovetail (slide them together from the top; they lock and line up by themselves)."""
from layercad import *

params = Params(
    words=Param("WORKSHOP", help="text on the sign"),
    length=Param(420, min=150, max=800, help="longer than the bed? it gets split"),
)

print_settings = PrintSettings("cosmetic")


def model(p):
    sign = extrude(SlotOverall(p.length, 70), 8, dir=(0, 0, 1))
    sign = chamfer(sign.edges().group_by(Axis.Z)[-1], 1)
    sign += on(top(sign)) * text(p.words, size=40, height=2)
    return Scene(*split_to_fit(sign).bodies("sign", color="#2C6FD3"))
