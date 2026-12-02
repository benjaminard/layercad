"""Reference: key tag with a flush second-colour name."""
from layercad import *

params = Params(name=Param("GARAGE"), length=Param(62, min=40, max=90))


def model(p):
    tag = extrude(SlotOverall(p.length, 20), 3, dir=(0, 0, 1))
    tag = chamfer(tag.edges().group_by(Axis.Z)[-1], 0.6)
    tag -= Pos(-p.length / 2 + 8, 0, 3) * hole(d=5, through=True)
    name = Pos(5, 0, 3) * inlay(p.name, size=8, depth=0.6)
    tag -= name
    return Scene(Body(tag, name="tag", color="#222222", filament=1),
                 Body(name, name="name", color="#F2B705", filament=2))
