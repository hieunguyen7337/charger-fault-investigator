"""Per-cause parameter ranges and visibility floors. `test` shifts both severity and onset away from `dev`."""

import random
from dataclasses import dataclass, field

from cfi.labels import CAUSES
from cfi.sim.vehicles import LIMITABLE

ONSET_DAYS = {"dev": (0.3, 2.5), "test": (2.0, 4.0)}
MODULE_CHOICES = {"dev": (4, 5), "test": (5, 6)}

# (low, high) per split
RANGES: dict[str, dict[str, dict[str, tuple[float, float]]]] = {
    "cooling_degraded": {
        "dev": {"flow_loss": (0.55, 0.70), "ramp_days": (0.5, 1.5)},
        "test": {"flow_loss": (0.53, 0.60), "ramp_days": (1.0, 2.0)},
    },
    "power_module_lost": {"dev": {}, "test": {}},
    "ccs_comms_intermittent": {"dev": {"fail_p": (0.40, 0.65)}, "test": {"fail_p": (0.25, 0.42)}},
    "contactor_not_closing": {"dev": {"fail_p": (0.35, 0.55)}, "test": {"fail_p": (0.22, 0.38)}},
    "isolation_monitor_false_trip": {
        "dev": {"humidity_threshold": (66, 72), "trip_per_min": (0.05, 0.08)},
        "test": {"humidity_threshold": (73, 76), "trip_per_min": (0.035, 0.055)},
    },
    "connector_temp_sensor_drift": {
        "dev": {"offset_c": (41, 50), "ramp_days": (0.3, 1.0)},
        "test": {"offset_c": (34, 40), "ramp_days": (0.5, 1.5)},
    },
    "backend_link_flapping": {
        "dev": {"drops_per_day": (5, 10), "drop_min": (5, 30)},
        "test": {"drops_per_day": (3.5, 6), "drop_min": (4, 20)},
    },
    "payment_auth_timeout": {"dev": {"delay_s": (45, 100)}, "test": {"delay_s": (30, 60)}},
    "vehicle_side_limit": {"dev": {"request_fraction": (0.35, 0.50)}, "test": {"request_fraction": (0.52, 0.66)}},
    "site_power_limit": {"dev": {"cap_kw": (170, 230)}, "test": {"cap_kw": (240, 290)}},
    "no_fault": {"dev": {}, "test": {}},
}

# The least a fault must really change after its onset (DESIGN.md, honesty rule 7). Counted by the simulator itself.
FLOORS: dict[str, dict[str, int]] = {
    # Session-minutes that got 10 percent or more below the power they would have had without the fault.
    "cooling_degraded": {"short_minutes": 60},
    "power_module_lost": {"short_minutes": 60},
    "connector_temp_sensor_drift": {"short_minutes": 60},
    "site_power_limit": {"short_minutes": 60, "neighbour_short_minutes": 30},  # the worst hit single neighbour
    # Sessions that would have started normally.
    "ccs_comms_intermittent": {"failed_sessions": 4},
    "contactor_not_closing": {"failed_sessions": 4},
    # Stops in a minute in which the session would have gone on.
    "isolation_monitor_false_trip": {"false_stops": 3},
    # Drivers who would have waited for the ordinary answer.
    "payment_auth_timeout": {"drivers_left": 4},
    # Separate drops that held back a message no ordinary drop would have.
    "backend_link_flapping": {"delaying_drops": 5},
    # Sessions of the affected model that began to charge after onset; peers are counted together.
    "vehicle_side_limit": {"limited_sessions": 4, "peer_limited_sessions": 3},
    "no_fault": {},
}
SHORT = 0.9  # delivered power at or below this fraction of the fault-free power counts as short


def visible(cause: str, effects: dict[str, int]) -> bool:
    return all(effects[name] >= floor for name, floor in FLOORS[cause].items())


@dataclass
class Fault:
    cause: str
    onset_min: int
    connector: int  # only meaningful for connector-level causes
    params: dict[str, float] = field(default_factory=dict)
    vehicle: str = ""

    def on(self, cause: str, minute: int) -> bool:
        return self.cause == cause and minute >= self.onset_min

    def ramp(self, minute: int) -> float:
        span = self.params["ramp_days"] * 1440
        return min(1.0, max(0.0, (minute - self.onset_min) / span))


def draw(rng: random.Random, cause: str, split: str) -> Fault:
    assert cause in CAUSES
    low, high = ONSET_DAYS[split]
    onset = int(rng.uniform(low, high) * 1440)
    params = {k: round(rng.uniform(*v), 3) for k, v in RANGES[cause][split].items()}
    return Fault(cause, onset, rng.choice((1, 2)), params, rng.choice(LIMITABLE))
