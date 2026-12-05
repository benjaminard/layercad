"""The LayerCAD scan rig: a photo stage with markers and phone docks, for fitted bins made
from 2-3 phone photos with nothing to measure (docs/scan-rig.md).

111 pieces in two colours, laid out one colour per plate so no AMS is needed; every piece
is under 170 mm (fits an A1 mini), prints without supports and slides or presses
together. Shown assembled; "printed" view and export lay the pieces out as they print."""
from layercad import *
from layercad.lib.scanrig import scan_rig_bodies

params = Params(
    clamp_width=Param(80, min=60, max=100, help="your phone's width in its case, mm (sets "
                      "where the sliding jaw is shown; the clamp adjusts anyway)"),
)


def model(p):
    return Scene(*scan_rig_bodies(clamp_width=p.clamp_width), one_color_per_plate=True)
