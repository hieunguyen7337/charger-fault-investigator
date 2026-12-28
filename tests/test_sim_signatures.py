"""One test per cause: the station in question (or what the cause touches) stands out against its peers."""

import sqlite3
from statistics import mean, median

import pytest

from cfi import cases
from cfi.sim.physics import share
from cfi.sim.vehicles import CATALOGUE


@pytest.fixture
def case(request, tmp_path):
    cause = request.node.originalname.removeprefix("test_")
    record = cases.build_case("dev", cause, 0, tmp_path)
    db = sqlite3.connect(tmp_path / "cases" / "dev" / f"{record['case_id']}.db")
    start = record["windows"][0][0] if record["windows"] else "2000"
    yield Case(db, record["station"], start, record["parameters"])
    db.close()


class Case:
    def __init__(self, db, station, start, params):
        self.db, self.station, self.start, self.params = db, station, start, params
        self.stations = {r[0]: r for r in db.execute("SELECT * FROM stations")}
        self.peers = [s for s in self.stations if s != station]

    def rows(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    def samples(self, station, *measures, since=None):
        """Charging minutes as dicts of measure -> value."""
        out = {}
        for connector, ts, measure, value in self.rows(
                "SELECT connector_id, ts, measure, value FROM telemetry WHERE station_id=? AND session_id IS NOT NULL "
                "AND ts>=?", station, since or self.start):
            if measure in measures:
                out.setdefault((connector, ts), {})[measure] = value
        return [dict(v, connector=k[0], ts=k[1]) for k, v in out.items() if len(v) == len(measures)]

    def short_changed(self, station):
        """Share of charging minutes that get clearly less than the vehicle asks for."""
        minutes = {}
        for x in self.samples(station, "power_kw", "power_requested_kw"):
            if x["power_kw"] > 0:
                minutes.setdefault(x["ts"][:16], []).append(x)
        short = []
        for both in minutes.values():
            # What a healthy unit of this rating would give each connector.
            expected = share([x["power_requested_kw"] for x in both], self.stations[station][4])
            short += [x["power_kw"] < 0.9 * e for x, e in zip(both, expected)]
        return mean(short)

    def peak_load(self, station):
        """Highest station output seen, as a fraction of rating."""
        totals = {}
        for x in self.samples(station, "power_kw"):
            totals[x["ts"][:16]] = totals.get(x["ts"][:16], 0) + x["power_kw"]
        return max(totals.values()) / self.stations[station][4]

    def hottest(self, station, measure="module_temp_c"):
        values = sorted(x[measure] for x in self.samples(station, measure))
        return values[int(len(values) * 0.95)]

    def attempts(self, station, connector):
        """Sessions that delivered nothing: share of all, and the voltage each of them reached."""
        rows = self.rows("SELECT session_id, energy_kwh FROM sessions WHERE station_id=? AND connector_id=? "
                         "AND start_ts>=?", station, connector, self.start)
        volts = [self.rows("SELECT COALESCE(MAX(value), 0) FROM telemetry WHERE session_id=? AND "
                           "measure='voltage_v'", sid)[0][0] for sid, kwh in rows if kwh == 0]
        return len(volts) / len(rows), volts

    def abnormal_stops(self, station):
        """Mid-session abnormal stops per session."""
        rows = self.rows("SELECT stop_reason, energy_kwh, end_ts FROM sessions WHERE station_id=? AND start_ts>=?",
                         station, self.start)
        hits = [end for reason, kwh, end in rows if reason == "Other" and kwh > 0]
        return len(hits) / len(rows), hits

    def auth_delay(self, station):
        return [r[0] for r in self.rows(
            "SELECT (julianday(o.ts)-julianday(i.ts))*86400 FROM messages i JOIN messages o ON o.id=i.id+1 "
            "WHERE i.action='Authorize' AND i.direction='in' AND o.direction='out' AND i.station_id=? AND i.ts>=?",
            station, self.start)]

    def late_messages(self, station):
        return self.rows("SELECT COUNT(*) FROM messages WHERE station_id=? AND ts>=? AND "
                         "(julianday(received_ts)-julianday(ts))*86400 > 60", station, self.start)[0][0]


def test_cooling_degraded(case):
    assert case.hottest(case.station) > max(case.hottest(p) for p in case.peers) + 5
    assert case.short_changed(case.station) > mean(case.short_changed(p) for p in case.peers) + 0.1


def test_power_module_lost(case):
    modules = case.stations[case.station][5]
    assert case.peak_load(case.station) < (modules - 1) / modules + 0.04
    assert max(case.peak_load(p) for p in case.peers) > 0.95
    assert case.hottest(case.station) < 75


def test_ccs_comms_intermittent(case):
    bad = int(case.params["connector_id"])
    share, volts = case.attempts(case.station, bad)
    assert share > 0.25 and median(volts) == 0
    assert case.attempts(case.station, 3 - bad)[0] < 0.1
    assert max(case.attempts(p, bad)[0] for p in case.peers) < 0.1


def test_contactor_not_closing(case):
    bad = int(case.params["connector_id"])
    share, volts = case.attempts(case.station, bad)
    assert share > 0.2 and median(volts) > 250
    assert case.attempts(case.station, 3 - bad)[0] < 0.1
    assert max(case.attempts(p, bad)[0] for p in case.peers) < 0.1


def test_isolation_monitor_false_trip(case):
    rate, ends = case.abnormal_stops(case.station)
    assert rate > 0.05
    assert rate > 2.5 * max(case.abnormal_stops(p)[0] for p in case.peers)
    assert mean(not 11 <= int(end[11:13]) < 21 for end in ends) > 0.7


def test_connector_temp_sensor_drift(case):
    bad = int(case.params["connector_id"])
    samples = case.samples(case.station, "connector_temp_c")
    mine = mean(x["connector_temp_c"] for x in samples if x["connector"] == bad)
    other = mean(x["connector_temp_c"] for x in samples if x["connector"] != bad)
    assert mine > other + 15
    assert case.hottest(case.station) < 75
    assert case.short_changed(case.station) > mean(case.short_changed(p) for p in case.peers) + 0.05


def test_backend_link_flapping(case):
    assert case.late_messages(case.station) > 5 * max(1, max(case.late_messages(p) for p in case.peers))
    queued = case.rows("SELECT COUNT(*) FROM messages WHERE station_id=? AND payload LIKE '%\"offline\":true%'",
                       case.station)
    assert queued[0][0] > 10
    assert case.short_changed(case.station) < mean(case.short_changed(p) for p in case.peers) + 0.05


def test_payment_auth_timeout(case):
    assert median(case.auth_delay(case.station)) > 20
    assert max(median(case.auth_delay(p)) for p in case.peers) < 5
    given_up = case.rows(
        "SELECT COUNT(*) FROM messages a WHERE a.action='Authorize' AND a.direction='in' AND a.station_id=? "
        "AND a.ts>=?", case.station, case.start)[0][0]
    started = case.rows("SELECT COUNT(*) FROM sessions WHERE station_id=? AND start_ts>=?",
                        case.station, case.start)[0][0]
    assert started < 0.85 * given_up


def test_vehicle_side_limit(case):
    model = case.params["vehicle_model"]
    rated = next(v.max_kw for v in CATALOGUE if v.model == model)
    sql = ("SELECT MAX(t.value), COUNT(DISTINCT t.station_id) FROM telemetry t JOIN sessions s USING(session_id) "
           "WHERE t.measure='power_requested_kw' AND s.vehicle_model=? AND s.start_ts>=?")
    peak, stations = case.rows(sql, model, case.start)[0]
    assert peak <= rated * case.params["request_fraction"] * 1.01
    assert stations >= 3


def test_site_power_limit(case):
    site = case.stations[case.station][1]
    near = [p for p in case.peers if case.stations[p][1] == site]
    far = [p for p in case.peers if case.stations[p][1] != site]
    assert min(case.short_changed(p) for p in near) > max(case.short_changed(p) for p in far) + 0.1
    assert case.short_changed(case.station) > max(case.short_changed(p) for p in far) + 0.1
    assert case.hottest(case.station) < 75


def test_no_fault(case):
    peers = [case.short_changed(p) for p in case.peers]
    assert case.short_changed(case.station) <= max(peers) + 0.05
    assert case.late_messages(case.station) < 50
    assert median(case.auth_delay(case.station)) < 5
    assert case.abnormal_stops(case.station)[0] < 0.05
    for connector in (1, 2):
        assert case.attempts(case.station, connector)[0] < 0.1
