"""Parts that bend, flop and swivel straight off the bed.

    snake = articulate(body, at=[-40, -20, 0, 20, 40])         # flexi toy: cut into links
    ball, socket = ball_joint(d=12)                            # snap-in swivel, two pieces
    hinge = living_hinge(width=60, angle=90)                   # thin strip that folds

`articulate` turns any flat-bottomed model into a chain of captive links: at every cut a
barrel-shaped knuckle sits in a C-shaped socket. The barrel is widest half way up, so links
can't lift apart, and nothing overhangs past 45 degrees. Print it as one piece, then flex.
"""

from __future__ import annotations

import math

from build123d import (Align, Axis, Box, Cylinder, Part, Plane, Polygon, Pos, Rot, Sphere, Vector,
                       extrude, revolve)

from ..profiles import profile

_MIN = (Align.CENTER, Align.CENTER, Align.MIN)
BIG = 2000.0


def _barrel(r: float, bulge: float, z0: float, z1: float) -> Part:
    """Radius r at both ends, r + bulge half way up (slopes of 45 degrees or less)."""
    h = z1 - z0
    flat = max(0.0, (h - 2 * bulge) / 2 - 0.0)          # straight part above and below
    pts = [(0, z0), (r, z0), (r, z0 + flat), (r + bulge, z0 + h / 2), (r, z1 - flat), (r, z1),
           (0, z1)]
    if flat == 0:
        pts = [(0, z0), (r, z0), (r + bulge, z0 + h / 2), (r, z1), (0, z1)]
    return Part(revolve(Plane.XZ * Polygon(*pts, align=None), Axis.Z).wrapped)


def _wedge(sign: int, g: float, half: float, z0: float, z1: float, reach: float = BIG) -> Part:
    """Everything on the +Y (sign=1) or -Y side of a V-shaped cut through the origin whose
    faces slope away by `half` degrees, g/2 from the pivot."""
    t = math.tan(math.radians(half)) * reach
    pts = [(0, g / 2), (reach, g / 2 + t), (reach, 2 * reach), (-reach, 2 * reach),
           (-reach, g / 2 + t)]
    return Part(extrude(Polygon(*[(x, sign * y) for x, y in pts], align=None), z1 - z0,
                        dir=(0, 0, 1)).moved(Pos(0, 0, z0)).wrapped)


def _link(part: Part, angle: float, d: float | None, x: float) -> tuple[Part, Part]:
    """Cut `part` at y=0 into (the -Y piece with the socket, the +Y piece with the knuckle)."""
    prof = profile()
    g = max(prof.fit("print_in_place"), 2 * prof.layer_height)
    wall = max(1.6, prof.min_wall)
    here = part & Pos(x, 0, 0) * Box(1.0, 1.0, BIG)
    if not here or here.volume < 1e-6:
        raise ValueError(f"nothing to cut at x={x:g} there: the joint needs solid material where "
                         "it goes (pass x=... to move it)")
    bb = here.bounding_box()
    z0, z1 = bb.min.Z, bb.max.Z
    h = z1 - z0
    strip = part & Pos(0, 0, 0) * Box(BIG, 1.0, BIG)
    sb = strip.bounding_box()
    half_w = min(sb.max.X - x, x - sb.min.X)            # material either side of the joint
    if h < 4:
        raise ValueError(f"the part is only {h:.1f} mm thick at the cut; flexi joints need 4 mm "
                         "or more")
    bulge = min(1.2, h / 5)
    r = d / 2 if d else min(0.5 * half_w, 0.6 * h, 7.0) - bulge
    gs = 1.25 * g            # radial: the barrel's 45 degree faces still end up ~0.9 g apart
    ring = r + bulge + gs + wall                        # socket's outer radius
    if r < 1.8 or ring > half_w + 0.01:
        need = 2 * (1.8 + bulge + gs + wall)
        raise ValueError(f"the part is too narrow at the cut for a flexi joint: it needs about "
                         f"{need:.0f} mm of width (or a smaller d=)")
    neck = max(2 * prof.min_wall, 0.9 * r)
    # The socket must still grip: its mouth has to be clearly narrower than the knuckle.
    open_half = math.degrees(math.asin(min(1.0, (neck / 2 + g) / (r + g)))) + angle / 2
    if open_half > 75:
        raise ValueError(f"a {angle:g} degree joint this small would open the socket so far the "
                         "knuckle falls out; use a smaller angle or a bigger d")
    place = Pos(x, 0, 0)
    local = place.inverse() * part if x else part
    tall = 2 * h + 4
    housing = Pos(0, 0, z0 - 1) * Cylinder(ring, tall, align=_MIN)
    lower = (local & _wedge(-1, g, angle / 2, z0 - BIG / 4, z1 + BIG / 4)) + (local & housing)
    grown = _barrel(r + gs, bulge, z0 - 0.01, z1 + 0.01)
    over = Pos(0, 0, z1) * Cylinder(r + gs, tall, align=_MIN)        # open above and below
    under = Pos(0, 0, z0 - tall) * Cylinder(r + gs, tall, align=_MIN)
    # the mouth: the neck's path as it swings angle/2 each way
    a = math.radians(angle / 2)
    w = neck / 2 + g
    far = 4 * ring
    mouth = Polygon((-w, 0), (w, 0), (w * math.cos(a) + far * math.sin(a), far),
                    (-w * math.cos(a) - far * math.sin(a), far), align=None)
    lower = lower - grown - over - under - \
        Pos(0, 0, z0 - 1) * extrude(mouth, tall, dir=(0, 0, 1))
    upper = (local & _wedge(1, g, angle / 2, z0 - BIG / 4, z1 + BIG / 4)) - \
        Pos(0, 0, z0 - 1) * Cylinder(ring + g, tall, align=_MIN)
    stem = Pos(0, 0, z0) * Box(neck, ring + g + 1.0, h, align=(Align.CENTER, Align.MIN, Align.MIN))
    upper = upper + (_barrel(r, bulge, z0, z1) + stem)
    return Part((place * lower).wrapped), Part((place * upper).wrapped)


def articulate(part: Part, at: list[float] | float, axis: str = "Y", *, angle: float = 30,
               d: float | None = None, x: float = 0.0) -> Part:
    """Cut a flat-bottomed part into links that flex sideways, printed in place.

    at: where to cut along `axis` ("X" or "Y"); angle: how far each joint bends in total;
    d: knuckle diameter (default: as big as fits); x: sideways position of the joints.
    The part should be solid and at least 4 mm thick at each cut, with cuts far enough apart
    for the sockets (about 12-18 mm). Returns one Part with len(at) + 1 separate solids.
    """
    cuts = sorted([at] if isinstance(at, (int, float)) else list(at))
    if not cuts:
        raise ValueError("give at least one cut position in at=[...]")
    if axis not in ("X", "Y"):
        raise ValueError("axis must be 'X' or 'Y' (links bend sideways on the bed)")
    if not 5 <= angle <= 60:
        raise ValueError("angle must be 5 to 60 degrees per joint")
    turn = Rot(0, 0, 90) if axis == "X" else Rot(0, 0, 0)
    rest = turn * part
    links = []
    for y in cuts:
        try:
            low, high = _link(Pos(0, -y, 0) * rest, angle, d, x)
        except ValueError as e:
            raise ValueError(f"cut at {axis}={y:g}: {e}") from None
        low, high = Pos(0, y, 0) * low, Pos(0, y, 0) * high
        if len(low.solids()) != 1 or not high.solids():
            raise ValueError(f"cut at {axis}={y:g}: the pieces don't stay whole there; move the "
                             "cut, space the cuts further apart or use a smaller d")
        links.append(low)
        rest = high
    links.append(rest)
    if len(rest.solids()) != 1:
        raise ValueError(f"cut at {axis}={cuts[-1]:g}: the last piece falls apart there; move it")
    from .joints import _compound

    return turn.inverse() * _compound(*links)


def ball_joint(d: float = 12, *, stem: float = 0, angle: float = 30, grip: float = 0.35,
               wall: float = 2.0) -> tuple[Part, Part]:
    """A snap-in ball joint as two pieces: (ball on a stem, socket), each standing on z=0.

    The ball stands on its stem (a flat on top keeps it printable); the socket is a slotted
    cup whose lip is `grip` mm narrower than the ball per side, so the ball clicks in and
    swivels `angle` degrees each way. Add them to your parts: part += on(top(part)) * ball.
    Press the ball into the socket after printing; PETG lasts longer than PLA.
    """
    if d < 8:
        raise ValueError("ball joints under 8 mm don't print round enough; use d=8 or more")
    r = d / 2
    stem_r = stem / 2 if stem else 0.5 * r
    if stem_r > 0.72 * r:
        raise ValueError("the stem must be under 70% of the ball's diameter")
    # how low the ball's surface may start: where it leaves the 45 degree cone under it
    neck = 0.6 * r + 2
    cz = neck + r * math.cos(math.asin(stem_r / r))
    ball = Pos(0, 0, cz) * Sphere(r)
    ball += Cylinder(stem_r, cz, align=_MIN)
    # 45 degree cone so the underside of the ball never overhangs more
    k = r / math.sqrt(2)
    cone = Plane.XZ * Polygon((0, cz - r * math.sqrt(2)), (k, cz - k), (0, cz - k), align=None)
    ball += Part(revolve(cone, Axis.Z).wrapped) & Pos(0, 0, cz - 2 * r) * Cylinder(
        r, 2 * r, align=_MIN)
    ball -= Pos(0, 0, cz + 0.9 * r) * Box(2 * d, 2 * d, d, align=_MIN)
    # socket: opening up; the cup covers the ball past its equator
    g = profile().fit("snug")
    ri = r + g
    lip_r = r - grip
    over = math.sqrt(max(0.0, ri ** 2 - lip_r ** 2))     # how far above the centre the lip is
    sc = wall + ri * 0.94
    height = sc + over
    cup = Cylinder(ri + wall, height, align=_MIN)
    cup -= Pos(0, 0, sc) * Sphere(ri)
    cup -= Pos(0, 0, wall + ri * 0.0) * Cylinder(0.34 * ri, sc, align=_MIN)
    # lead-in so the ball finds its way, and room for the stem to lean
    lean = Plane.XZ * Polygon((0, height - 0.6), (lip_r, height - 0.6), (lip_r + 0.6, height),
                              (lip_r + 0.6, height + 1), (0, height + 1), align=None)
    cup -= Part(revolve(lean, Axis.Z).wrapped)
    slot = Pos(0, 0, sc - 0.45 * ri) * Box(4 * d, 1.2, height, align=_MIN)
    for a in (0, 60, 120):                                # six fingers that flex open
        cup -= Rot(0, 0, a) * slot
    reach = math.degrees(math.acos(min(1.0, over / ri))) - math.degrees(math.asin(stem_r / r))
    if reach < angle:
        raise ValueError(f"this joint only swivels {max(reach, 0):.0f} degrees before the stem "
                         "hits the socket; use a thinner stem or a bigger d")
    return Part(ball.wrapped), Part(cup.wrapped)


def living_hinge(width: float, angle: float = 90, *, thickness: float | None = None,
                 tab: float = 4.0, plate: float = 2.0) -> Part:
    """A thin strip that folds, with a `tab` mm plate along each side to join to your parts.

    It folds about X; the strip is flat on z=0, `width` along X and centred on the origin.
    The strip's length comes from the material: bending `angle` degrees stays within what it
    survives again and again (PLA needs a long strip and still tires; PETG, PCTG and TPU last).
    """
    prof = profile()
    t = thickness if thickness is not None else 2 * prof.layer_height
    if t < 2 * prof.layer_height - 1e-6:
        raise ValueError(f"a hinge needs at least 2 layers ({2 * prof.layer_height:.1f} mm)")
    if not 0 < angle <= 180:
        raise ValueError("angle must be 1 to 180 degrees")
    length = living_hinge_length(angle, t)
    strip = Box(width, length + 0.4, t, align=_MIN)
    for s in (-1, 1):
        # a 45 degree ramp into the plate spreads the bend instead of cracking at a corner
        y = length / 2
        ramp = Polygon((y, 0), (y + tab + plate, 0), (y + tab + plate, plate), (y + plate - t, plate),
                       (y, t), align=None)
        side = extrude(Plane.YZ * ramp, width / 2, both=True)
        strip += side if s > 0 else Rot(0, 0, 180) * side
    return Part(strip.wrapped)


def living_hinge_length(angle: float = 90, thickness: float = 0.4) -> float:
    """How long a strip must be to bend `angle` degrees within the material's limit."""
    strain = profile().material.max_flex_strain
    return max(1.0, round(thickness * math.radians(angle) / (2 * strain), 2))


__all__ = ["articulate", "ball_joint", "living_hinge", "living_hinge_length"]
