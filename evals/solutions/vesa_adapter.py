"""Reference: VESA 75 to VESA 100 adapter plate."""
from layercad import *

params = Params(thickness=Param(5, min=4, max=8), window=Param(50, min=0, max=55))

print_settings = PrintSettings("strong")


def model(p):
    plate = Box(120, 120, p.thickness, align=(Align.CENTER, Align.CENTER, Align.MIN))
    plate = fillet(plate.edges().filter_by(Axis.Z), 8)
    if p.window:
        plate -= Box(p.window, p.window, 50)
    face_ = top(Box(120, 120, p.thickness, align=(Align.CENTER, Align.CENTER, Align.MIN)))
    for s in (75, 100):
        for x in (-s / 2, s / 2):
            for y in (-s / 2, s / 2):
                plate -= on(face_, at=(x, y)) * hole(screw="M4", through=True)
    return Scene(Body(plate, name="plate", color="#8A94A6"))
