"""Honesty rules 6 and 7: every station has a regular model, and every fault really changes something."""

from functools import cache

import pytest

from cfi import cases
from cfi.labels import CAUSES
from cfi.sim.faults import FLOORS
from cfi.sim.vehicles import CATALOGUE, LIMITABLE, WEIGHTS

WEIGHT = {v.model: w for v, w in zip(CATALOGUE, WEIGHTS)}
FAULTS = [c for c in CAUSES if c != "no_fault"]
# The floors as agreed, written out again so that a change in cfi/sim/faults.py cannot go unnoticed.
AGREED = {
    "cooling_degraded": {"short_minutes": 60},
    "power_module_lost": {"short_minutes": 60},
    "connector_temp_sensor_drift": {"short_minutes": 60},
    "site_power_limit": {"short_minutes": 60, "neighbour_short_minutes": 30},
    "ccs_comms_intermittent": {"failed_sessions": 4},
    "contactor_not_closing": {"failed_sessions": 4},
    "isolation_monitor_false_trip": {"false_stops": 3},
    "payment_auth_timeout": {"drivers_left": 4},
    "backend_link_flapping": {"delaying_drops": 5},
    "vehicle_side_limit": {"limited_sessions": 4, "peer_limited_sessions": 3},
    "no_fault": {},
}

draw = cache(cases.draw_case)  # worlds are shared by the tests of one process


def visits(world):
    """Station -> models of the vehicles that identified themselves there."""
    seen = {s.station_id: [] for s in world.stations}
    for item in world.out:
        if item.request[0] == "NotifyEvent":
            seen[item.station] += [e["actualValue"] for e in item.request[1]["eventData"]
                                   if (e["component"]["name"], e["variable"]["name"]) == ("ConnectedEV", "Model")]
    return seen


def test_floors_are_the_agreed_ones():
    assert FLOORS == AGREED


@pytest.mark.parametrize("split", ["dev", "test"])
@pytest.mark.parametrize("cause", FAULTS)
def test_effects_meet_the_floor(cause, split):
    world, _, redraws = draw(split, cause, 0)
    assert set(world.effects) == set(AGREED[cause])
    for name, floor in AGREED[cause].items():
        assert world.effects[name] >= floor, name
    assert 0 <= redraws <= cases.MAX_REDRAWS


def test_no_fault_changes_nothing_and_is_never_redrawn():
    world, _, redraws = draw("dev", "no_fault", 0)
    assert (world.effects, redraws) == ({}, 0)


@pytest.mark.parametrize("cause", ["no_fault", "vehicle_side_limit"])
def test_every_station_has_a_regular_model(cause):
    world, _, _ = draw("dev", cause, 0)
    seen = visits(world)
    assert len(seen) == 6
    for station in world.stations:
        models = seen[station.station_id]
        assert station.regular in LIMITABLE
        share = models.count(station.regular) / len(models)
        assert share > WEIGHT[station.regular] + 0.08, station.station_id


@pytest.mark.parametrize("split", ["dev", "test"])
def test_the_affected_model_is_the_regular_at_the_station_in_question(split):
    world, _, _ = draw(split, "vehicle_side_limit", 0)
    assert world.target.regular == world.fault.vehicle


def test_a_draw_below_its_floor_is_redrawn_the_same_way_each_time():
    first, items, redraws = draw("test", "cooling_degraded", 0)
    assert redraws > 0  # this case is known to need one
    again, same, count = cases.draw_case("test", "cooling_degraded", 0)
    assert (again.effects, count) == (first.effects, redraws)
    assert [(i.station, i.sent, i.received, i.request) for i in same] == [
        (i.station, i.sent, i.received, i.request) for i in items]


def test_drawing_gives_up_with_an_error(monkeypatch):
    monkeypatch.setitem(FLOORS, "payment_auth_timeout", {"drivers_left": 10**6})
    monkeypatch.setattr(cases, "MAX_REDRAWS", 1)
    with pytest.raises(RuntimeError, match="after 1 redraws"):
        cases.draw_case("dev", "payment_auth_timeout", 0)
