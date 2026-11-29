"""A Gridfinity bin with a custom pocket for AA batteries (fits any Gridfinity baseplate)."""
from layercad import *

params = Params(
    cells_x=Param(2, min=1, max=6), cells_y=Param(1, min=1, max=6),
    units=Param(4, min=3, max=12, help="height in 7 mm Gridfinity units"),
    batteries=Param(True, help="cut a pocket for AA batteries instead of an open bin"),
    magnets=Param(False, help="6x2 magnet pockets underneath"),
)


def model(p):
    if not p.batteries:
        return gridfinity_bin(p.cells_x, p.cells_y, p.units, magnets=p.magnets)
    b = gridfinity_bin(p.cells_x, p.cells_y, p.units, magnets=p.magnets, solid=True)
    aa = size("aa_battery")
    floor_z = 4.75 + 1.0
    depth = min(aa.length * 0.6, p.units * 7 - floor_z)
    pitch = aa.d + 2.0
    nx = int((p.cells_x * 42 - 6) // pitch)
    ny = int((p.cells_y * 42 - 6) // pitch)
    top_z = p.units * 7
    for i in range(nx):
        for j in range(ny):
            x = (i - (nx - 1) / 2) * pitch
            y = (j - (ny - 1) / 2) * pitch
            b -= Pos(x, y, top_z) * hole(d=aa.d, depth=depth, fit="loose")
    return Scene(Body(b, name="bin", color="#2C6FD3"))
