"""A Gridfinity bin with a pocket shaped to each thing it holds, flush with the top, with a
finger notch to lift each one out. Measure your things, or drop a photo of them lying on a
sheet of printer paper onto the 3D view and LayerCAD traces them for you."""
from layercad import *

params = Params(
    labels=Param(True, help="engrave the names beside the pockets"),
    clearance=Param(0.6, min=0.2, max=2, help="gap around each thing, mm"),
)


def model(p):
    items = [
        item_box(98, 63, 16, "battery bank", corner=6),
        item_box(82, 22, 9, "tape measure"),
        item_round(28, 40, "glue stick"),
        item_round(24.3, 1.8, "quarter"),
    ]
    fit = gridfinity_fit(items, clearance=p.clearance, labels=p.labels)
    return Scene(Body(fit.bin, name="organizer", color="#2C6FD3"))
