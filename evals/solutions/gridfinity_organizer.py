"""Reference: a Gridfinity organizer with fitted pockets and finger notches."""
from layercad import *


def model():
    items = [item_box(98, 63, 16, "battery bank"), item_round(28, 40, "glue stick")]
    return Scene(Body(gridfinity_fit(items, clearance=0.6).bin, name="organizer"))
