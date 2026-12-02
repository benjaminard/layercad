"""A case for a Raspberry Pi: snap or screw lid, standoffs, ports and vents that fit."""
from layercad import *

params = Params(
    lid=Param("snap", options=["snap", "screws"]),
    height=Param(29, min=28, max=50, help="inside height; the USB ports need 28"),
    vents_on=Param(True, help="cooling slots in the lid"),
)


def model(p):
    pi = size("raspberry_pi_4")
    case = enclosure(pi.width + 3, pi.height + 3, p.height, lid=p.lid)
    case.box += case.floor * standoffs("raspberry_pi_4", height=4)
    up = case.wall + 4 + 1.4 + 3 - case.outside[2] / 2 + case.wall / 2    # plug height on the board
    case.box -= on(face(case.box, "-Y"), at=(-31, up)) * port(10, 5)      # USB-C power
    case.box -= on(face(case.box, "-Y"), at=(-10, up)) * port(22, 6)      # two micro HDMI
    case.box -= on(face(case.box, "+X"), at=(0, up + 5)) * port(52, 15)   # USB and Ethernet
    if p.vents_on:
        case.lid -= on(top(case.lid)) * vents(50, 30)
    return Scene(*case.bodies(color="#2C6FD3", lid_color="#E8E8E8"))
