"""Invented vehicle catalogue and charge curve."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Vehicle:
    model: str
    capacity_kwh: float
    pack_volts: float
    max_kw: float
    knee: float  # state of charge where the curve leaves full power


CATALOGUE: tuple[Vehicle, ...] = (
    Vehicle("Aster E1", 40, 360, 60, 0.55),
    Vehicle("Borealis 5", 58, 400, 120, 0.50),
    Vehicle("Cumulus GT", 77, 800, 220, 0.45),
    Vehicle("Dunlin Van", 68, 400, 100, 0.60),
    Vehicle("Ember S", 82, 400, 180, 0.40),
    Vehicle("Fjord X", 95, 800, 250, 0.45),
    Vehicle("Gannet City", 46, 400, 85, 0.55),
    Vehicle("Heron LR", 100, 400, 200, 0.45),
)
WEIGHTS: tuple[float, ...] = (0.08, 0.14, 0.15, 0.10, 0.16, 0.13, 0.08, 0.16)
# Models whose request is high enough for a lowered one to be visible.
LIMITABLE: tuple[str, ...] = ("Cumulus GT", "Ember S", "Fjord X", "Heron LR", "Borealis 5")


def curve(vehicle: Vehicle, soc: float) -> float:
    """Fraction of maximum power requested: flat, gentle fall to 80 percent, steep taper above."""
    if soc <= vehicle.knee:
        return 1.0
    if soc <= 0.8:
        return 1.0 - 0.45 * (soc - vehicle.knee) / (0.8 - vehicle.knee)
    return max(0.08, 0.55 - 0.47 * (soc - 0.8) / 0.18)


def voltage(vehicle: Vehicle, soc: float) -> float:
    return vehicle.pack_volts * (0.88 + 0.2 * soc)
