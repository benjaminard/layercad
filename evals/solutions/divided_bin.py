"""Reference: Gridfinity bin with dividers."""
from layercad import *

params = Params(x=Param(3, min=1, max=6), y=Param(2, min=1, max=6),
                units=Param(6, min=3, max=12), compartments=Param(3, min=1, max=6))


def model(p):
    part = gridfinity_bin(int(p.x), int(p.y), int(p.units), dividers=int(p.compartments) - 1)
    return Scene(Body(part, name="bin", color="#2C6FD3"))
