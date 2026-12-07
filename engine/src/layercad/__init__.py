"""LayerCAD: CAD for 3D printing, written as code, built to work with AI.

A model file is plain Python:

    from layercad import *

    params = Params(width=Param(40, min=10, max=120))

    def model(p):
        part = Box(p.width, 20, 5)
        part = fillet(part.edges().filter_by(Axis.Z), 3)
        part -= on(top(part)) * hole(screw="M3", through=True)
        return Scene(Body(part, name="base", color="#d33", filament=1))

`from layercad import *` gives you all of build123d plus the print layer below.
"""

from build123d import *  # noqa: F401,F403  (the modeling language)

from .api import API_VERSION, Body, Load, Param, Params, PrintSettings, Scene, Swing
from .lib import (
    Split, split_part, split_to_fit,
    french_cleat, honeycomb, keyhole, knurl,
    Enclosure, enclosure, port, standoffs, vents,
    articulate, ball_joint, living_hinge, living_hinge_length,
    gear, gear_distance, gear_pair, planet_counts, planetary, rack, ring_gear,
    GF_PITCH, GF_UNIT_H, gridfinity_baseplate, gridfinity_bin, gridfinity_drawer, skadis_mount,
    SKADIS_BOARD, SKADIS_PITCH, SKADIS_ROW, SKADIS_SLOT,
    MeshPart, ThreadInfo, as_mesh, remix, remix_parts,
    MAGNETS, captive_nut, magnet_pocket,
    Item, gridfinity_fit, item_box, item_outline, item_round, scan_photos, trace_photo, traced,
    rollup_door, rollup_strain, rollup_track, rollup_width,
    engrave, inlay, logo, text,
    ISO_COARSE, SCREWS, THROUGH, bottom, face, hole, insert_hole, nut_trap, on, peg,
    hinge_swing, pin_hinge, snap_hook, tap, teardrop, thread_socket, thread_stud, threaded_rod,
    top,
)
from .profiles import fit, profile
from .reference import find as find_size
from .reference import size

__version__ = "0.1.10"
