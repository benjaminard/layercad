"""Reference: Gridfinity bin fitted to an object measured from three scan-rig photos."""
from layercad import *


def model():
    s = scan_photos(["imports/meter_top.jpg", "imports/meter_front.jpg", "imports/meter_side.jpg"])
    fit = gridfinity_fit(s.items, clearance=0.6)
    return Scene(Body(fit.bin, name="meter_bin", color="#2C6FD3"))
