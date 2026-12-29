"""Four kinds of fault for the real check, written by a separate AI session that saw no method and checked by another one.

Sources, assumptions and rejected kinds: docs/NEW_FAULTS.md. Not to be changed: the check has been built from them.
"""
from dataclasses import replace
from datetime import timedelta

from cfi.real.page_check import Kind
from cfi.real.station import groups


def onset(monday, rng):
    return monday + timedelta(days=rng.uniform(0.5, 3))


def ordered(minutes):
    return sorted(minutes, key=lambda m: (m.at, m.plug))


def sessions(minutes):
    """Each session's minutes, in the order the sessions start."""
    return sorted(groups(ordered(minutes), "session").values(), key=lambda ms: (ms[0].at, ms[0].plug))


def draw_sensor(monday, rng):
    return {"onset": onset(monday, rng), "plug": rng.choice([1, 2]), "factor": rng.uniform(0.80, 0.87)}


def add_sensor(minutes, p, habits, rng):
    """One plug's current sensor reads high, so that plug delivers the same share too little at every power level."""
    return ordered(replace(m, kw=m.kw * p["factor"]) if m.plug == p["plug"] and m.at >= p["onset"] else m
                   for m in minutes)


def draw_dead(monday, rng):
    return {"onset": onset(monday, rng), "plug": rng.choice([1, 2]), "hours": rng.uniform(36, 120)}


def add_dead(minutes, p, habits, rng):
    """One plug goes out of service for one to five days: its charge stops, and no new car can start on it."""
    end = p["onset"] + timedelta(hours=p["hours"])
    start = {s: min(m.at for m in ms) for s, ms in groups(minutes, "session").items()}
    return ordered(m for m in minutes
                   if not (m.plug == p["plug"] and m.at >= p["onset"] and start[m.session] < end))


def draw_ramp(monday, rng):
    return {"onset": onset(monday, rng), "first": rng.uniform(10, 30), "rate": rng.uniform(4, 9)}


def add_ramp(minutes, p, habits, rng):
    """A fault in the station's load control: every new session climbs slowly to full power instead of at once.

    Power starts near p["first"] kW and gains about p["rate"] kW each minute, a bit differently each session.
    """
    out = []
    for ms in sessions(minutes):
        if ms[0].at >= p["onset"]:
            first, rate = p["first"] * rng.uniform(0.7, 1.4), p["rate"] * rng.uniform(0.7, 1.4)
            start = ms[0].at
            ms = [replace(m, kw=min(m.kw, (first + rate * (m.at - start).total_seconds() / 60) * habits.wobble(rng)))
                  for m in ms]
        out += ms
    return ordered(out)


def draw_arrival(monday, rng):
    return {"onset": onset(monday, rng), "chance": rng.uniform(0.6, 0.9)}


def add_arrival(minutes, p, habits, rng):
    """A card fault: when a new driver swipes in at one plug, the charge running on the other plug often stops.

    The stopped car does not come back. A charge younger than five minutes is left alone.
    """
    kept = {ms[0].session: ms for ms in sessions(minutes)}
    for ms in list(kept.values()):
        new = ms[0]
        for name, old in kept.items():
            running = old[0].plug != new.plug and old[0].at < new.at <= old[-1].at
            if running and new.at >= p["onset"] and rng.random() < p["chance"]:
                cut = new.at - timedelta(minutes=rng.choice([0, 1]))
                before = [m for m in old if m.at <= cut]
                if len(before) >= 5:
                    kept[name] = before
    return ordered(m for ms in kept.values() for m in ms)


KINDS: dict[str, Kind] = {
    "current_sensor_gain": Kind(draw_sensor, add_sensor),
    "plug_out_of_service": Kind(draw_dead, add_dead),
    "slow_power_ramp": Kind(draw_ramp, add_ramp),
    "card_swipe_stops_other_plug": Kind(draw_arrival, add_arrival),
}
