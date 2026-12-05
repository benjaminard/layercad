"""Gridfinity baseplates that fill a drawer: measure the inside of the drawer, and LayerCAD
fits as many 42 mm cells as it can, adds a border that takes up the slack (so nothing
slides), and cuts it into pieces that fit your printer. Switch to Print plate to see them."""
from layercad import *

params = Params(
    width=Param(380, min=50, max=1200, help="inside width of the drawer, mm"),
    depth=Param(505, min=50, max=1200, help="inside depth of the drawer, mm"),
    magnets=Param(False, help="a floor with press-fit 6x2 magnet holes (heavier, 8.4 mm)"),
)


def model(p):
    d = gridfinity_drawer(p.width, p.depth, magnets="press" if p.magnets else False)
    return Scene(*d.bodies("baseplate"))
