"""Text, labels and logos that print cleanly.

    part += on(top(part)) * text("HELLO", size=8)              raised letters
    part -= on(top(part)) * engrave("HELLO", size=8)           cut into the surface
    name = on(top(part)) * inlay("HELLO", size=8)              flush, second colour:
    part -= name; Scene(Body(part, ...), Body(name, filament=2, ...))
    part += on(face) * logo("logo.svg", width=30)              raised SVG artwork

Every tool is centred on the origin in XY and sits on (or cuts below) z=0, so `on(face)`
puts it on any flat face. Letters too small for the nozzle are reported as warnings.
"""

from __future__ import annotations

import warnings
from pathlib import Path

from build123d import Align, FontStyle, Part, Pos, Text, extrude, import_svg, make_face

from ..profiles import profile

_STYLES = {"regular": FontStyle.REGULAR, "bold": FontStyle.BOLD,
           "italic": FontStyle.ITALIC, "bolditalic": FontStyle.BOLDITALIC}
_EPS = 0.01


def _sketch(content: str, size: float, font: str | None, style: str):
    if not content.strip():
        raise ValueError("text is empty")
    if style not in _STYLES:
        raise ValueError(f"style must be one of {list(_STYLES)}")
    kw = {"font_size": size, "font_style": _STYLES[style],
          "align": (Align.CENTER, Align.CENTER)}
    if font:
        kw["font"] = font
    # Stroke width of normal fonts is roughly 10% (regular) to 14% (bold) of the size.
    stroke = size * (0.14 if "bold" in style else 0.10)
    lw = profile().line_width
    if stroke < lw:
        warnings.warn(f"{size} mm {style} text has strokes of about {stroke:.2f} mm, thinner "
                      f"than one {lw} mm line; use size >= {lw / (0.14 if 'bold' in style else 0.10):.0f}"
                      " or a bolder font", stacklevel=3)
    return Text(content, **kw)


def text(content: str, size: float = 8, height: float = 0.8, *, font: str | None = None,
         style: str = "bold") -> Part:
    """Raised letters standing on z=0, `height` mm tall. `size` is the font size in mm."""
    return extrude(_sketch(content, size, font, style), height, dir=(0, 0, 1))


def engrave(content: str, size: float = 8, depth: float = 0.6, *, font: str | None = None,
            style: str = "bold") -> Part:
    """Cut tool for engraved letters: `part -= on(face) * engrave("HI")`."""
    _check_depth(depth)
    return Pos(0, 0, -depth) * extrude(_sketch(content, size, font, style), depth + _EPS,
                                       dir=(0, 0, 1))


def inlay(content: str, size: float = 8, depth: float = 0.6, *, font: str | None = None,
          style: str = "bold") -> Part:
    """Letters flush with the surface, for a second colour: cut it out of the part AND
    use it as a Body. `depth` of 0.6 mm (3 layers) gives solid colour."""
    _check_depth(depth)
    return Pos(0, 0, -depth) * extrude(_sketch(content, size, font, style), depth,
                                       dir=(0, 0, 1))


def _check_depth(depth: float) -> None:
    lh = profile().layer_height
    if depth < 2 * lh - 1e-9:
        warnings.warn(f"{depth} mm deep text is under two {lh} mm layers; it may not show",
                      stacklevel=3)


def logo(path: str | Path, width: float, height: float = 0.8) -> Part:
    """Raised artwork from an SVG file (filled shapes), scaled to `width` mm and centred.
    Use as a cut tool by moving it down: `part -= on(f) * Pos(0, 0, -0.6) * logo(...)`.
    Relative paths are relative to the model file."""
    from ..backends.build123d_backend import model_dir

    p = Path(path)
    if not p.is_absolute():
        p = model_dir() / p
    if not p.exists():
        raise FileNotFoundError(f"no SVG at {p}")
    shapes = import_svg(str(p))
    faces = []
    for s in shapes:
        if hasattr(s, "area") and s.area > 0:
            faces.append(s)
        else:
            try:
                faces.append(make_face(s))
            except Exception:
                continue
    if not faces:
        raise ValueError(f"{p.name} has no closed shapes to extrude (use filled paths)")
    sk = faces[0]
    for f in faces[1:]:
        sk = sk + f
    bb = sk.bounding_box()
    if bb.size.X <= 0:
        raise ValueError(f"{p.name} is empty")
    k = width / bb.size.X
    from build123d import scale

    # Bake the scale into the geometry (a scaled *location* is lost when the logo is
    # later placed with on()), flat first, then extrude to the requested height.
    flat = scale(sk, by=k)
    c = flat.bounding_box().center()
    solid = extrude(flat, height, dir=(0, 0, 1))
    return Pos(-c.X, -c.Y, 0) * solid


__all__ = ["text", "engrave", "inlay", "logo"]
