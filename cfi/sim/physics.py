"""Weather, thermal and power-sharing models."""

import math
import random


class Weather:
    def __init__(self, rng: random.Random, days: int) -> None:
        self.base = rng.uniform(17, 21)
        self.swing = rng.uniform(5, 7)
        self.day_temp = [rng.uniform(-3, 3) for _ in range(days + 1)]
        self.day_humidity = [rng.uniform(-6, 6) for _ in range(days + 1)]

    def ambient(self, minute: int) -> float:
        day, hour = minute // 1440, (minute % 1440) / 60
        return self.base + self.day_temp[day] + self.swing * math.cos((hour - 15) / 24 * 2 * math.pi)

    def humidity(self, minute: int) -> float:
        day, hour = minute // 1440, (minute % 1440) / 60
        value = 66 + self.day_humidity[day] + 22 * math.cos((hour - 4) / 24 * 2 * math.pi)
        return min(99.0, max(20.0, value))


def approach(value: float, target: float, tau_min: float) -> float:
    """One minute of first-order thermal response."""
    return value + (target - value) * (1 - math.exp(-1 / tau_min))


def module_target(ambient: float, load: float, flow: float, gain: float) -> float:
    """Steady converter temperature for a load fraction and a relative heat removal rate."""
    return ambient + 5 * min(load * 4, 1) + gain * load / flow


def connector_target(ambient: float, amps: float) -> float:
    return ambient + 25 * (amps / 400) ** 2


def share(demands: list[float], cap: float) -> list[float]:
    """Max-min fair split of a cap among demands."""
    out = [0.0] * len(demands)
    left = cap
    order = sorted(range(len(demands)), key=lambda i: demands[i])
    for n, i in enumerate(order):
        out[i] = min(demands[i], left / (len(demands) - n))
        left -= out[i]
    return out
