"""A desk nameplate with the name inlaid in a second colour, flush with the surface."""
from layercad import *

params = Params(
    name=Param("LAYERCAD", help="the text on the plate"),
    size=Param(10, min=5, max=20, help="letter height in mm"),
    length=Param(120, min=60, max=220),
)

print_settings = PrintSettings("cosmetic")  # ironed top for a smooth face


def model(p):
    plate = Box(p.length, 32, 4, align=(Align.CENTER, Align.CENTER, Align.MIN))
    plate = chamfer(plate.edges().group_by(Axis.Z)[-1], 0.8)
    face_ = top(plate)
    name = on(face_) * inlay(p.name, size=p.size, depth=0.6)
    plate -= name
    return Scene(Body(plate, name="plate", color="#222222", filament=1),
                 Body(name, name="name", color="#F2B705", filament=2))
