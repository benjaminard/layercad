"""Calibration prints.

    fit_gauge()     11 holes for one peg, gaps 0.00-0.50 mm, each labelled in hundredths
                    of a mm (0, 5, 10 ... 50). Report what you feel with `layercad
                    calibrate --press N --sliding N --loose N` (see calibration.py).

The holes go through hole(d, fit=<gap>), the same code every model uses, so the gauge
measures exactly what models will get: the printer, the material, the nozzle and
LayerCAD's own shrink compensation together.
"""

from __future__ import annotations

from build123d import Align, Box, Part, Pos, chamfer

from ..calibration import GAUGE_GAPS
from .holes import hole
from .joints import peg
from .text import engrave

_BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)


def fit_gauge(peg_d: float = 6.0) -> tuple[Part, Part]:
    """(plate, peg): the plate has one hole per gap in GAUGE_GAPS in two rows, with the
    label engraved under each; the peg has a grip to hold it by."""
    pitch = peg_d + 7
    per_row = 6
    rows = [GAUGE_GAPS[:per_row], GAUGE_GAPS[per_row:]]
    w = pitch * per_row + 4
    row_h = peg_d + 12
    plate = Box(w, row_h * 2 + 4, 4, align=_BOTTOM)
    plate = chamfer(plate.edges().group_by()[-1], 0.6)
    for r, gaps in enumerate(rows):
        y = (0.5 - r) * row_h + 2
        for i, gap in enumerate(gaps):
            x = (i - (per_row - 1) / 2) * pitch
            plate -= Pos(x, y + 2.5, 4) * hole(d=peg_d, through=True, fit=gap)
            plate -= Pos(x, y - peg_d / 2 - 1.5, 4) * engrave(f"{round(gap * 100)}", size=5,
                                                            depth=0.6)
    grip = Box(peg_d + 8, peg_d + 8, 3, align=_BOTTOM)
    grip = chamfer(grip.edges().group_by()[-1], 0.8)
    pin = grip + Pos(0, 0, 3) * peg(d=peg_d, h=10)
    return plate, pin


__all__ = ["fit_gauge"]
