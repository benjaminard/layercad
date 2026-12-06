"""Reference: three-colour sign: base, raised border, raised letters."""
from layercad import *


def model():
    base = Box(150, 60, 3, align=(Align.CENTER, Align.CENTER, Align.MIN))
    base = fillet(base.edges().filter_by(Axis.Z), 6)
    border = Pos(0, 0, 3) * (Box(142, 52, 1.2, align=(Align.CENTER, Align.CENTER, Align.MIN))
                             - Box(134, 44, 3, align=(Align.CENTER, Align.CENTER, Align.MIN)))
    letters = on(top(base)) * text("WORKSHOP", size=14, height=1.2)
    return Scene(Body(base, name="base", color="#222222", filament=1),
                 Body(border, name="border", color="#EEEEEE", filament=2),
                 Body(letters, name="letters", color="#D33A2C", filament=3))
