"""Printer + nozzle + material profiles. Everything print-related reads from the active
profile: overhang limits, minimum walls, fit clearances, build volume."""

from __future__ import annotations

import contextvars
import tomllib
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path
from typing import Any

FITS = ("press", "snug", "sliding", "loose", "print_in_place")


@dataclass(frozen=True)
class Printer:
    id: str
    name: str
    vendor: str
    build_volume: tuple[float, float, float]
    nozzles: tuple[float, ...]
    default_nozzle: float
    slicer: str
    slicer_printer: str
    slicer_suffix: str = ""
    # areas of the bed nothing may be placed on (x0, y0, x1, y1), as the slicer defines them
    bed_exclude: tuple[tuple[float, float, float, float], ...] = ()


@dataclass(frozen=True)
class Material:
    id: str
    name: str
    max_overhang_deg: float
    max_bridge_mm: float
    hole_shrink_mm: float
    fits: dict[str, float] = field(default_factory=dict)
    slicer_filament: str = ""
    slicer_type: str = ""
    # other preset names to try when a printer has no `slicer_filament` preset
    slicer_filament_alt: tuple[str, ...] = ()
    # how far a thin printed strip can bend again and again (living hinges, roll-up doors)
    max_flex_strain: float = 0.025
    # typical printed stiffness and tensile strength (MPa), along and across the layers
    modulus_mpa: float = 2000.0
    strength_mpa: float = 30.0
    strength_z_mpa: float = 18.0


@dataclass(frozen=True)
class Profile:
    printer: Printer
    material: Material
    nozzle: float
    layer_height: float = 0.2
    support_free: bool = False  # overhangs that need support become errors
    # this printer's measured fits (layercad calibrate), used instead of the defaults
    calibrated: dict[str, float] | None = None
    calibrated_on: str = ""

    @property
    def line_width(self) -> float:
        """Extrusion width the slicer uses by default (Bambu/Orca: ~1.05 x nozzle)."""
        return round(self.nozzle * 1.05, 3)

    @property
    def min_wall(self) -> float:
        """Thinnest wall that prints solid: two perimeters."""
        return round(2 * self.line_width, 3)

    @property
    def min_feature(self) -> float:
        """Anything thinner than one line width won't print at all."""
        return self.line_width

    def fit(self, name: str) -> float:
        """Radial clearance (gap per side, mm) for a named fit, scaled to the nozzle."""
        if self.calibrated and name in self.calibrated:
            return round(float(self.calibrated[name]), 3)   # measured on this printer
        if name not in self.material.fits:
            raise ValueError(f"unknown fit '{name}'; choose one of {list(self.material.fits)}")
        # Presets are measured at a 0.4 mm nozzle; bigger nozzles need a bit more room.
        return round(self.material.fits[name] * max(1.0, self.nozzle / 0.4) ** 0.5, 3)

    def describe(self) -> dict[str, Any]:
        return {
            "printer": self.printer.id,
            "printer_name": self.printer.name,
            "material": self.material.id,
            "nozzle": self.nozzle,
            "layer_height": self.layer_height,
            "build_volume": list(self.printer.build_volume),
            "line_width": self.line_width,
            "min_wall": self.min_wall,
            "max_overhang_deg": self.material.max_overhang_deg,
            "max_bridge_mm": self.material.max_bridge_mm,
            "fits": {k: self.fit(k) for k in self.material.fits},
            "fits_calibrated": self.calibrated_on or None,
            "support_free": self.support_free,
        }


def _load_dir(kind: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    pkg = resources.files(__package__) / "data" / kind
    for entry in pkg.iterdir():
        if entry.name.endswith(".toml"):
            d = tomllib.loads(entry.read_text())
            out[d["id"]] = d
    from ..config import home

    user = home() / "profiles" / kind
    if user.is_dir():  # user files override or add to the built-ins
        for f in sorted(user.glob("*.toml")):
            d = tomllib.loads(f.read_text())
            out[d["id"]] = {**out.get(d["id"], {}), **d}
    return out


def printers() -> dict[str, Printer]:
    return {
        k: Printer(
            id=d["id"], name=d["name"], vendor=d.get("vendor", ""),
            build_volume=tuple(d["build_volume"]), nozzles=tuple(d["nozzles"]),
            default_nozzle=d["default_nozzle"], slicer=d.get("slicer", "orca"),
            slicer_printer=d.get("slicer_printer", ""),
            slicer_suffix=d.get("slicer_suffix", ""),
            bed_exclude=tuple(tuple(r) for r in d.get("bed_exclude", ())),
        )
        for k, d in _load_dir("printers").items()
    }


def materials() -> dict[str, Material]:
    return {
        k: Material(
            id=d["id"], name=d["name"], max_overhang_deg=d["max_overhang_deg"],
            max_bridge_mm=d["max_bridge_mm"], hole_shrink_mm=d["hole_shrink_mm"],
            fits=dict(d["fits"]),
            slicer_filament=d.get("slicer_filament", ""), slicer_type=d.get("slicer_type", ""),
            slicer_filament_alt=tuple(d.get("slicer_filament_alt", ())),
            max_flex_strain=d.get("max_flex_strain", 0.025),
            modulus_mpa=d.get("modulus_mpa", 2000.0), strength_mpa=d.get("strength_mpa", 30.0),
            strength_z_mpa=d.get("strength_z_mpa", 18.0),
        )
        for k, d in _load_dir("materials").items()
    }


def make_profile(
    printer: str = "bambu_p1s", material: str = "pla", nozzle: float | None = None,
    layer_height: float = 0.2, support_free: bool = False,
) -> Profile:
    ps, ms = printers(), materials()
    if printer not in ps:
        raise ValueError(f"unknown printer '{printer}'; known: {sorted(ps)}")
    if material not in ms:
        raise ValueError(f"unknown material '{material}'; known: {sorted(ms)}")
    p = ps[printer]
    n = nozzle if nozzle is not None else p.default_nozzle
    if n not in p.nozzles:
        raise ValueError(f"{p.name} takes nozzles {list(p.nozzles)}, not {n}")
    from ..calibration import get as calibration

    cal = calibration(printer, material, n)
    return Profile(printer=p, material=ms[material], nozzle=n, layer_height=layer_height,
                   support_free=support_free,
                   calibrated={k: cal[k] for k in FITS if k in cal} if cal else None,
                   calibrated_on=cal.get("measured", "") if cal else "")


_active: contextvars.ContextVar[Profile | None] = contextvars.ContextVar("profile", default=None)


def profile() -> Profile:
    """The profile the current model is being built for."""
    p = _active.get()
    if p is None:
        p = make_profile()
        _active.set(p)
    return p


def use_profile(p: Profile) -> contextvars.Token:
    return _active.set(p)


def fit(name: str) -> float:
    """Radial clearance for a named fit on the active profile, e.g. fit("sliding") -> 0.2."""
    return profile().fit(name)


__all__ = [
    "FITS", "Printer", "Material", "Profile", "printers", "materials", "make_profile",
    "profile", "use_profile", "fit", "replace",
]
