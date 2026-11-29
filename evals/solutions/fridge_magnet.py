"""A fridge magnet tag with two magnets sealed inside: the print pauses to drop them in."""
from layercad import *

params = Params(
    label=Param("MILK", help="text on the tag"),
    magnet=Param("8x2", options=["6x2", "6x3", "8x2", "8x3", "10x2", "10x3"]),
)


def model(p):
    d = int(p.magnet.split("x")[0])
    tag = Box(70, 26, 4.4, align=(Align.CENTER, Align.CENTER, Align.MIN))
    tag = chamfer(tag.edges().group_by(Axis.Z)[-1], 0.6)
    for x in (-24, 24):
        tag -= Pos(x, 0, 0.6) * magnet_pocket(p.magnet, captive=True)  # 3 layers under it
    tag += on(top(tag), at=(0, 0)) * text(p.label, size=10, height=0.8)
    return Scene(Body(tag, name="tag", color="#2C6FD3"))
