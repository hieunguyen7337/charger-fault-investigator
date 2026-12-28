"""A minute-by-minute simulation of a small fleet. Produces the messages each station would send."""

import hashlib
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from cfi.sim import faults, messages as m
from cfi.sim.physics import Weather, approach, connector_target, module_target, share
from cfi.sim.vehicles import CATALOGUE, LIMITABLE, WEIGHTS, Vehicle, curve, voltage

DAYS = 7
END_MIN = DAYS * 1440
BATCH = 10  # minutes of readings per message
HEARTBEAT_MIN = 15
MODULE_KW = 40
MAX_AMPS = 450
REGULAR_P = 0.3  # share of visits made by a station's regular model
NOT_QUEUED = ("Heartbeat", "Authorize")  # lost, not delayed, while the link is down
HOUR_WEIGHTS = (4, 3, 3, 3, 3, 4, 5, 8, 9, 7, 6, 7, 8, 7, 6, 7, 9, 10, 9, 7, 6, 5, 5, 4)


@dataclass
class Outgoing:
    station: str
    sent: datetime  # when the station produced it
    request: m.Request
    seq: int = 0
    delay_s: float = 0.2  # how long the central system takes to answer
    received: datetime | None = None


@dataclass
class Session:
    tx: str
    vehicle: Vehicle
    token: str
    soc: float
    target: float
    kind: str = "normal"  # normal | no_start | no_current
    stop_at: int | None = None  # minutes of charging after which the driver stops
    energy_wh: float = 0.0
    minutes: int = 0
    seq: int = 0
    meter: list[dict[str, Any]] = field(default_factory=list)
    readings: list[dict[str, Any]] = field(default_factory=list)
    start_min: int = 0


@dataclass
class Connector:
    evse: int
    session: Session | None = None
    free_at: int = 0
    temp: float = 18.0
    clear_temp: float = 18.0  # what `temp` would be without the fault


@dataclass
class Station:
    station_id: str
    site: str
    model: str
    firmware: str
    modules: int
    cooling_gain: float
    temp_bias: float
    connectors: list[Connector]
    rng: random.Random
    regular: str  # the vehicle model that visits this station more often
    regular_rng: random.Random
    module_temp: float = 18.0
    clear_temp: float = 18.0  # what `module_temp` would be without the fault
    arrivals: list[int] = field(default_factory=list)
    notify_seq: int = 0
    event_id: int = 0
    last_sent: int = 0

    @property
    def rated_kw(self) -> float:
        return float(self.modules * MODULE_KW)

    def next_event_id(self) -> int:
        self.event_id += 1
        return self.event_id


class World:
    def __init__(self, seed: str, split: str, cause: str) -> None:
        self.rng = random.Random(f"{seed}/world")
        self.weather = Weather(random.Random(f"{seed}/weather"), DAYS)
        self.start = datetime(2026, 6, 1, tzinfo=timezone.utc) + timedelta(weeks=self.rng.randrange(12))
        self.fault = faults.draw(random.Random(f"{seed}/fault"), cause, split)
        self.stations = self._fleet(seed, split)
        self.target = self.rng.choice(self.stations)
        if cause == "vehicle_side_limit":
            self.target.regular = self.fault.vehicle
        # What the fault really changed; for the truth record only, never for a database.
        self.effects = dict.fromkeys(faults.FLOORS[cause], 0)
        self._short = dict.fromkeys((s.station_id for s in self.stations), 0)
        self.out: list[Outgoing] = []
        self._seed = seed
        self._tx = 0

    def _fleet(self, seed: str, split: str) -> list[Station]:
        stations = []
        for n in range(6):
            sid = f"CH-{n + 101}"
            rng = random.Random(f"{seed}/{sid}")
            regular_rng = random.Random(f"{seed}/{sid}/regular")
            modules = rng.choice(faults.MODULE_CHOICES[split])
            stations.append(Station(
                station_id=sid, site="SITE-1" if n < 3 else "SITE-2",
                model=f"Voltaris HP{modules * MODULE_KW}", firmware=rng.choice(("4.1.7", "4.2.0", "4.2.3")),
                modules=modules, cooling_gain=rng.uniform(29, 33), temp_bias=rng.uniform(-1.5, 1.5),
                connectors=[Connector(1), Connector(2)], rng=rng,
                regular=regular_rng.choice(LIMITABLE), regular_rng=regular_rng,
            ))
        return stations

    def when(self, minute: int, second: float = 0) -> datetime:
        return self.start + timedelta(minutes=minute, seconds=second)

    def send(self, station: Station, minute: int, second: float, request: m.Request, delay_s: float = 0.2) -> None:
        station.last_sent = minute
        station_seq = len(self.out)
        self.out.append(Outgoing(station.station_id, self.when(minute, second), request, station_seq, delay_s))

    # ---- main loop

    def run(self) -> list[Outgoing]:
        for n, st in enumerate(self.stations):
            self.send(st, 0, n, m.boot(st.model, st.firmware, f"VT{st.rng.randrange(10**8):08d}"))
            for c in st.connectors:
                self.send(st, 0, 10 + n + c.evse, m.status(self.when(0, 10 + n + c.evse), c.evse, "Available"))
        for minute in range(1, END_MIN):
            if (minute - 1) % 1440 == 0:
                self._plan_day(minute // 1440)
            for st in self.stations:
                self._arrive(st, minute)
            self._charge(minute)
            for st in self.stations:
                self._housekeeping(st, minute)
        if "short_minutes" in self.effects:
            self.effects["short_minutes"] = self._short[self.target.station_id]
        if "neighbour_short_minutes" in self.effects:
            self.effects["neighbour_short_minutes"] = max(
                self._short[s.station_id] for s in self.stations
                if s.site == self.target.site and s is not self.target)
        return self.out

    def _plan_day(self, day: int) -> None:
        for st in self.stations:
            count = st.rng.randint(6, 11)
            hours = st.rng.choices(range(24), weights=HOUR_WEIGHTS, k=count)
            times = [day * 1440 + h * 60 + st.rng.randrange(60) for h in hours]
            st.arrivals = sorted(st.arrivals + [t for t in times if 2 <= t < END_MIN - 180])

    def _housekeeping(self, st: Station, minute: int) -> None:
        offset = self.stations.index(st)
        if (minute + offset * 3) % 30 == 0:
            ts = self.when(minute, 40)
            ambient = self.weather.ambient(minute) + st.temp_bias + st.rng.gauss(0, 0.4)
            humidity = min(100.0, self.weather.humidity(minute) + st.rng.gauss(0, 2.0))
            st.notify_seq += 1
            self.send(st, minute, 40, m.notify(ts, st.notify_seq, [
                m.reading(st.next_event_id(), ts, "ambient_temp_c", ambient),
                m.reading(st.next_event_id(), ts, "humidity_pct", humidity),
            ]))
        elif minute - st.last_sent >= HEARTBEAT_MIN:
            self.send(st, minute, 50, m.heartbeat())

    # ---- arrivals and session start

    def _arrive(self, st: Station, minute: int) -> None:
        if not st.arrivals or st.arrivals[0] > minute:
            return
        free = [c for c in st.connectors if c.session is None and c.free_at <= minute]
        if not free:
            if minute - st.arrivals[0] > 45:
                st.arrivals.pop(0)
            return
        st.arrivals.pop(0)
        self._plug_in(st, st.rng.choice(free), minute)

    def _pick_vehicle(self, st: Station) -> Vehicle:
        # Every station has a regular, so an unusual vehicle mix never points to a cause.
        passer_by = st.rng.choices(CATALOGUE, weights=WEIGHTS)[0]
        if st.regular_rng.random() < REGULAR_P:
            return next(v for v in CATALOGUE if v.model == st.regular)
        return passer_by

    def _plug_in(self, st: Station, c: Connector, minute: int) -> None:
        rng = st.rng
        fault = self.fault
        here = st is self.target and c.evse == fault.connector
        second = rng.uniform(1, 30)
        token = f"{rng.getrandbits(56):014X}"
        self._tx += 1
        tx = hashlib.sha256(f"{self._seed}/tx/{self._tx}".encode()).hexdigest()[:16]
        self.send(st, minute, second, m.status(self.when(minute, second), c.evse, "Occupied"))

        delay = ordinary_delay = rng.uniform(0.6, 3.0) if rng.random() > 0.01 else rng.uniform(8, 25)
        if st is self.target and fault.on("payment_auth_timeout", minute):
            delay = fault.params["delay_s"] * rng.uniform(0.4, 1.5)
        patience = rng.uniform(30, 100) if rng.random() > 0.01 else rng.uniform(1, 4)
        auth_at = second + 6
        self.send(st, minute, auth_at, m.authorize(token), delay_s=min(delay, patience))
        if delay > patience:
            if ordinary_delay <= patience:
                self.effects["drivers_left"] += 1
            gone = auth_at + patience + 8
            self.send(st, minute, gone, m.status(self.when(minute, gone), c.evse, "Available"))
            c.free_at = minute + int(gone // 60) + 2
            return

        vehicle = self._pick_vehicle(st)
        start_soc = rng.uniform(0.08, 0.55)
        session = Session(tx, vehicle, token, start_soc, max(start_soc + 0.2, rng.uniform(0.7, 0.93)))
        if rng.random() < 0.09:
            session.stop_at = rng.randint(3, 25)
        roll = rng.random()
        if roll < 0.007:
            session.kind = "no_start"
        elif roll < 0.012:
            session.kind = "no_current"
        ordinary_kind = session.kind
        if here and fault.on("ccs_comms_intermittent", minute) and rng.random() < fault.params["fail_p"]:
            session.kind = "no_start"
        if here and fault.on("contactor_not_closing", minute) and rng.random() < fault.params["fail_p"]:
            session.kind = "no_current"
        if ordinary_kind == "normal" and session.kind != "normal":
            self.effects["failed_sessions"] += 1
        if session.kind == "normal" and fault.on("vehicle_side_limit", minute) and vehicle.model == fault.vehicle:
            self.effects["limited_sessions" if st is self.target else "peer_limited_sessions"] += 1
        self._start(st, c, session, minute, auth_at + delay + 3)

    def _start(self, st: Station, c: Connector, s: Session, minute: int, at: float) -> None:
        rng = st.rng
        ts = self.when(minute, at)
        self.send(st, minute, at, m.transaction(
            "Started", ts, "Authorized", s.seq, s.tx, "EVConnected", c.evse, token=s.token,
            meter=[m.meter_value(ts, {}, 0)],
        ))
        s.seq += 1
        if s.kind == "no_start":
            end = at + rng.uniform(45, 170)
            self._finish(st, c, s, minute, end, rng.choice(("EVDisconnected", "Other")), "AbnormalCondition")
            return
        st.notify_seq += 1
        self.send(st, minute, at + 8, m.notify(self.when(minute, at + 8), st.notify_seq, [
            m.event(st.next_event_id(), self.when(minute, at + 8), "ConnectedEV", "Model", s.vehicle.model,
                    evse=c.evse, tx=s.tx),
        ]))
        # Voltage ramp before the output is connected to the battery; the same for good and bad starts.
        full = voltage(s.vehicle, s.soc)
        for step, fraction in enumerate((0.3, 0.7, 0.99)):
            when = self.when(minute, at + 12 + step * 6)
            values = {"power_kw": 0.0, "current_a": 0.0, "voltage_v": full * fraction, "soc_pct": s.soc * 100}
            s.meter.append(m.meter_value(when, values, 0))
            s.readings.append(m.reading(st.next_event_id(), when, "power_requested_kw",
                                        self._demand(s, minute), c.evse, s.tx))
        self._flush(st, c, s, minute, at + 30, "ChargingStateChanged",
                    "Charging" if s.kind == "normal" else "SuspendedEVSE")
        if s.kind == "no_current":
            self._finish(st, c, s, minute, at + rng.uniform(40, 90), "Other", "AbnormalCondition")
            return
        s.start_min = minute + 1 + int((at + 30) // 60)
        c.session = s

    # ---- charging

    def _demand(self, s: Session, minute: int) -> float:
        kw = s.vehicle.max_kw
        if self.fault.on("vehicle_side_limit", minute) and s.vehicle.model == self.fault.vehicle:
            kw *= self.fault.params["request_fraction"]
        kw = min(kw * curve(s.vehicle, s.soc), s.vehicle.max_kw)
        return min(kw, MAX_AMPS * voltage(s.vehicle, s.soc) / 1000)

    def _available(self, st: Station, minute: int, clear: bool) -> float:
        kw = st.rated_kw
        temp = st.clear_temp if clear else st.module_temp
        if not clear and st is self.target and self.fault.on("power_module_lost", minute):
            kw *= (st.modules - 1) / st.modules
        if temp > 70:
            kw *= max(0.35, 1 - (temp - 70) * 0.04)
        return kw

    def _connector_reading(self, st: Station, c: Connector, minute: int) -> float:
        value = c.temp
        fault = self.fault
        if st is self.target and c.evse == fault.connector and fault.on("connector_temp_sensor_drift", minute):
            value += fault.params["offset_c"] * fault.ramp(minute)
        return value

    def _power(self, active: list[tuple[Station, Connector]], minute: int,
               clear: bool = False) -> dict[tuple[str, int], float]:
        """Power per connector this minute; with `clear`, what the same sessions would get without the fault."""
        power: dict[tuple[str, int], float] = {}
        for st in self.stations:
            mine = [c for s, c in active if s is st]
            caps = []
            for c in mine:
                reading = c.clear_temp if clear else self._connector_reading(st, c, minute)
                factor = max(0.3, 1 - (reading - 62) * 0.035) if reading > 62 else 1.0
                caps.append(min(self._demand(c.session, minute), st.rated_kw * factor))
            for c, kw in zip(mine, share(caps, self._available(st, minute, clear))):
                power[st.station_id, c.evse] = kw
        if not clear and self.fault.on("site_power_limit", minute):
            keys = [(s.station_id, c.evse) for s, c in active if s.site == self.target.site]
            for key, kw in zip(keys, share([power[k] for k in keys], self.fault.params["cap_kw"])):
                power[key] = kw
        return power

    def _heat(self, minute: int, power: dict[tuple[str, int], float], clear: bool = False) -> None:
        for st in self.stations:
            ambient = self.weather.ambient(minute) + st.temp_bias
            load = sum(power.get((st.station_id, c.evse), 0.0) for c in st.connectors) / st.rated_kw
            flow = 1.0
            if not clear and st is self.target and self.fault.on("cooling_degraded", minute):
                flow -= self.fault.params["flow_loss"] * self.fault.ramp(minute)
            goal = module_target(ambient, load, flow, st.cooling_gain)
            if clear:
                st.clear_temp = approach(st.clear_temp, goal, 10)
            else:
                st.module_temp = approach(st.module_temp, goal, 10)
            for c in st.connectors:
                kw = power.get((st.station_id, c.evse), 0.0)
                amps = kw * 1000 / voltage(c.session.vehicle, c.session.soc) if kw else 0.0
                if clear:
                    c.clear_temp = approach(c.clear_temp, connector_target(ambient, amps), 8)
                else:
                    c.temp = approach(c.temp, connector_target(ambient, amps), 8)

    def _count_short(self, active: list[tuple[Station, Connector]], minute: int,
                     power: dict[tuple[str, int], float]) -> None:
        """Compare this minute with its fault-free self: same sessions and charge, temperatures as they would be."""
        if minute == self.fault.onset_min:
            for st in self.stations:
                st.clear_temp = st.module_temp
                for c in st.connectors:
                    c.clear_temp = c.temp
        clear = self._power(active, minute, clear=True)
        for key, kw in clear.items():
            self._short[key[0]] += power[key] <= faults.SHORT * kw
        self._heat(minute, clear, clear=True)

    def _charge(self, minute: int) -> None:
        active = [(st, c) for st in self.stations for c in st.connectors
                  if c.session and c.session.start_min <= minute]
        power = self._power(active, minute)
        if "short_minutes" in self.effects and minute >= self.fault.onset_min:
            self._count_short(active, minute, power)
        self._heat(minute, power)
        for st, c in active:
            self._sample(st, c, minute, power[st.station_id, c.evse])

    def _sample(self, st: Station, c: Connector, minute: int, kw: float) -> None:
        s, rng = c.session, st.rng
        s.minutes += 1
        requested = self._demand(s, minute)
        measured = max(0.0, kw * rng.gauss(1, 0.008))
        volts = voltage(s.vehicle, s.soc) + rng.gauss(0, 1.5)
        s.energy_wh += kw * 1000 / 60
        s.soc = min(1.0, s.soc + kw / 60 * 0.95 / s.vehicle.capacity_kwh)
        ts = self.when(minute, c.evse * 2)
        s.meter.append(m.meter_value(ts, {
            "power_kw": measured, "current_a": measured * 1000 / volts, "voltage_v": volts, "soc_pct": s.soc * 100,
        }, s.energy_wh))
        for measure, value in (
            ("power_requested_kw", requested),
            ("module_temp_c", st.module_temp + rng.gauss(0, 0.6)),
            ("connector_temp_c", self._connector_reading(st, c, minute) + rng.gauss(0, 0.6)),
        ):
            s.readings.append(m.reading(st.next_event_id(), ts, measure, value, c.evse, s.tx))

        second = 20 + c.evse
        abnormal = ordinary = rng.random() < 0.0003
        if st is self.target and self.fault.on("isolation_monitor_false_trip", minute):
            excess = self.weather.humidity(minute) - self.fault.params["humidity_threshold"]
            if excess > 0:
                abnormal |= rng.random() < self.fault.params["trip_per_min"] * min(1.0, excess / 8)
        over = (s.soc >= s.target or (s.stop_at is not None and s.minutes >= s.stop_at)
                or s.minutes >= 90 or minute >= END_MIN - 5)
        if abnormal and not ordinary and not over:
            self.effects["false_stops"] += 1
        if abnormal:
            self._finish(st, c, s, minute, second, "Other", "AbnormalCondition", alert=True)
        elif s.soc >= s.target:
            self._finish(st, c, s, minute, second, rng.choice(("SOCLimitReached", "StoppedByEV")), "StopAuthorized")
        elif s.stop_at is not None and s.minutes >= s.stop_at:
            self._finish(st, c, s, minute, second, "Local", "StopAuthorized")
        elif s.minutes >= 90 or minute >= END_MIN - 5:
            self._finish(st, c, s, minute, second, "Local", "StopAuthorized")
        elif s.minutes % BATCH == 0:
            self._flush(st, c, s, minute, second, "MeterValuePeriodic", "Charging")

    def _flush(self, st: Station, c: Connector, s: Session, minute: int, second: float, trigger: str,
               state: str) -> None:
        ts = self.when(minute, second)
        if s.meter:
            self.send(st, minute, second, m.transaction(
                "Updated", ts, trigger, s.seq, s.tx, state, c.evse, meter=s.meter))
            s.seq += 1
            s.meter = []
        self._flush_readings(st, s, minute, second)

    def _flush_readings(self, st: Station, s: Session, minute: int, second: float) -> None:
        if s.readings:
            st.notify_seq += 1
            self.send(st, minute, second + 0.3, m.notify(self.when(minute, second + 0.3), st.notify_seq, s.readings))
            s.readings = []

    def _finish(self, st: Station, c: Connector, s: Session, minute: int, second: float, reason: str,
                trigger: str, alert: bool = False) -> None:
        ts = self.when(minute, second)
        meter = s.meter or [m.meter_value(ts, {}, s.energy_wh)]
        self.send(st, minute, second, m.transaction(
            "Ended", ts, trigger, s.seq, s.tx, "Idle", c.evse, reason=reason, meter=meter))
        s.meter = []
        self._flush_readings(st, s, minute, second)
        unplug = second + st.rng.uniform(40, 240)
        if alert or (s.kind != "normal" and st.rng.random() < 0.3):
            self._spell(st, c, minute, second + 2, unplug)
        self.send(st, minute, unplug, m.status(self.when(minute, unplug), c.evse, "Available"))
        c.session = None
        c.free_at = minute + int(unplug // 60) + 1

    def _spell(self, st: Station, c: Connector, minute: int, begin: float, end: float) -> None:
        """A short Faulted spell with its generic event."""
        end = min(end - 1, begin + st.rng.uniform(30, 150))
        ts = self.when(minute, begin)
        self.send(st, minute, begin, m.status(ts, c.evse, "Faulted"))
        st.notify_seq += 1
        self.send(st, minute, begin + 1, m.notify(ts, st.notify_seq, [
            m.event(st.next_event_id(), ts, "EVSE", "Problem", "true", evse=c.evse, alert=True)]))
        self.send(st, minute, end, m.status(self.when(minute, end), c.evse, "Occupied"))


Drops = dict[str, list[tuple[datetime, datetime]]]


def outages(world: World, seed: str, clear: bool = False) -> Drops:
    """Network drops per station: rare everywhere, frequent for a flapping link. `clear` leaves the fault's out."""
    result = {}
    fault = world.fault
    for st in world.stations:
        rng = random.Random(f"{seed}/net/{st.station_id}")
        spans = [(rng.randrange(1, END_MIN - 30), rng.uniform(1, 8)) for _ in range(rng.randint(0, 3))]
        if not clear and st is world.target and fault.cause == "backend_link_flapping":
            count = int(fault.params["drops_per_day"] * (END_MIN - fault.onset_min) / 1440)
            spans += [(rng.randrange(fault.onset_min, END_MIN - 40),
                       fault.params["drop_min"] * rng.uniform(0.3, 1.7)) for _ in range(count)]
        merged: list[tuple[datetime, datetime]] = []
        for begin, length in sorted(spans):
            a, b = world.when(begin), world.when(begin, length * 60)
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        result[st.station_id] = merged
    return result


def delaying_drops(world: World, drops: Drops, ordinary: Drops) -> int:
    """Drops at the station in question that held back a message which no ordinary drop would have."""
    station = world.target.station_id
    queued = [i.sent for i in world.out if i.station == station and i.request[0] not in NOT_QUEUED
              and not any(a <= i.sent < b for a, b in ordinary[station])]
    return sum(any(a <= sent < b for sent in queued) for a, b in drops[station])


def simulate(seed: str, split: str, cause: str) -> tuple[World, list[Outgoing]]:
    """One draw: the finished world with its effects, and its messages in arrival order."""
    world = World(seed, split, cause)
    sent = world.run()
    drops = outages(world, seed)
    if "delaying_drops" in world.effects:
        world.effects["delaying_drops"] = delaying_drops(world, drops, outages(world, seed, clear=True))
    return world, deliver(sent, drops)


def deliver(sent: list[Outgoing], drops: Drops) -> list[Outgoing]:
    """Arrival order at the central system. Queued events arrive late with offline=true."""
    arrived = []
    for item in sent:
        received = item.sent + timedelta(milliseconds=150)
        span = next((s for s in drops[item.station] if s[0] <= item.sent < s[1]), None)
        if span:
            # Keep-alives and authorisations are not queued.
            action, payload = item.request
            if action in NOT_QUEUED:
                continue
            received = span[1] + timedelta(milliseconds=200)
            if action == "TransactionEvent":
                item.request = action, {**payload, "offline": True}
        item.received = received
        arrived.append(item)
    arrived.sort(key=lambda i: (i.received, i.sent, i.seq))
    return arrived
