"""Reference: open card box with a finger notch."""
from layercad import *

params = Params(card_w=Param(64), card_l=Param(89), deck=Param(20, min=5, max=60),
                wall=Param(2, min=1.2, max=4))


def model(p):
    iw, il = p.card_w + 2, p.card_l + 2        # room to lift the cards out
    h = p.deck + p.wall + 2
    box = Box(iw + 2 * p.wall, il + 2 * p.wall, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    box = fillet(box.edges().filter_by(Axis.Z), 3)
    box -= Pos(0, 0, p.wall) * Box(iw, il, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    notch = Pos(0, -il / 2, p.wall + 11) * Rot(90, 0, 0) * Cylinder(11, 4 * p.wall)
    notch += Pos(0, -il / 2, p.wall + 11) * Box(22, 4 * p.wall, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    box -= notch
    return Scene(Body(box, name="box", color="#2C6FD3"))
