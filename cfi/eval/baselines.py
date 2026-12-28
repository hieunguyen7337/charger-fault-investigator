"""The baselines the agent is compared with. They read case databases only."""
from __future__ import annotations

import argparse
import json
import statistics
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from cfi.eval.common import REPO, case_paths, write_json
from cfi.labels import CAUSES
from cfi.mcp.db import Busy, CaseDB, epoch

# Starting values, to be tuned on the dev split only.
THRESHOLDS: dict[str, Any] = {
    "uptime_floor": 0.97,
    "energised_kwh": 0.2,
    "shortfall_tolerance": 0.10,
    "taper_soc": 80.0,
    "settle_min": 2.0,
    "late_min": 20.0,
    "delay_s": 60.0,
    "link_share": 0.02,
    "link_peer_ratio": 3.0,
    "auth_match_s": 300.0,
    "auth_min_count": 4,
    "auth_share": 0.10,
    "auth_peer_ratio": 2.5,
    "contactor_volts": 50.0,
    "contactor_amps": 2.0,
    "contactor_min_count": 3,
    "contactor_peer_ratio": 3.0,
    "ccs_min_count": 4,
    "ccs_share": 0.15,
    "ccs_other_ratio": 3.0,
    "normal_stops": ("Local", "EVDisconnected", "SOCLimitReached", "Remote", "StoppedByEV"),
    "isolation_min_count": 3,
    "isolation_peer_ratio": 3.0,
    "isolation_humidity": 75.0,
    "isolation_night": (22, 8),
    "isolation_night_share": 0.6,
    "site_busy": 2,
    "site_station_rise": 0.25,
    "site_peer_rise": 0.15,
    "module_min_sessions": 4,
    "module_demand_over_cap": 1.08,
    "module_cap_slack": 1.04,
    "module_capped_share": 0.85,
    "drift_temp_excess_c": 6.0,
    "drift_module_excess_c": 5.0,
    "drift_shortfall": 0.05,
    "cooling_late_rise": 0.15,
    "cooling_temp_excess_c": 6.0,
    "vehicle_low_fraction": 0.45,
    "vehicle_session_share": 0.30,
}

UPTIME_DOWN = ("Faulted", "Unavailable")


@dataclass
class Sample:
    elapsed_min: float
    busy: int
    short: bool
    message_id: int


@dataclass
class Session:
    row: Any
    start: float
    end: float
    energy: float
    values: dict[str, list[tuple[float, float, int]]] = field(default_factory=lambda: defaultdict(list))
    samples: list[Sample] = field(default_factory=list)

    def max(self, measure: str) -> float:
        return max((v for _, v, _ in self.values.get(measure, [])), default=0.0)


@dataclass
class Case:
    station: str
    stations: dict[str, Any]
    sessions: dict[str, list[Session]]
    readings: dict[str, dict[str, list[tuple[float, float, int]]]]
    messages: dict[str, list[Any]]
    status: list[Any]
    window: tuple[float, float]
    t: dict[str, Any]

    def peers(self) -> list[str]:
        return [s for s in self.stations if s != self.station]

    def mine(self) -> list[Session]:
        return self.sessions.get(self.station, [])

    def theirs(self) -> list[Session]:
        return [s for p in self.peers() for s in self.sessions.get(p, [])]


def load(path: Path, t: dict[str, Any] = THRESHOLDS) -> Case:
    db = CaseDB(path)
    stations = db.stations()
    rows = db.sessions()
    busy = Busy(stations, rows)
    readings: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    tagged: dict[str, list] = defaultdict(list)
    for r in db.rows("SELECT * FROM telemetry ORDER BY julianday(ts), message_id"):
        point = (epoch(r["ts"]), r["value"], r["message_id"])
        readings[r["station_id"]][r["measure"]].append(point)
        if r["session_id"] is not None:
            tagged[r["session_id"]].append((r["measure"], point))
    sessions: dict[str, list[Session]] = defaultdict(list)
    for r in rows:
        start = epoch(r["start_ts"])
        s = Session(r, start, epoch(r["end_ts"]) if r["end_ts"] else start, r["energy_kwh"] or 0.0)
        for measure, point in tagged.get(r["session_id"], []):
            s.values[measure].append(point)
        sessions[r["station_id"]].append(s)

    peak_by_model: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        if r["peak_kw"]:
            peak_by_model[r["vehicle_model"]].append(r["peak_kw"])
    for sid, group in sessions.items():
        for s in group:
            requested = {at: v for at, v, _ in s.values.get("power_requested_kw", [])}
            soc = {at: v for at, v, _ in s.values.get("soc_pct", [])}
            typical = sorted(peak_by_model.get(s.row["vehicle_model"], [0.0]))
            fallback = typical[int(0.75 * (len(typical) - 1))]
            for at, power, mid in s.values.get("power_kw", []):
                demand = requested.get(at, fallback)
                elapsed = (at - s.start) / 60
                if elapsed < t["settle_min"] or soc.get(at, 0.0) >= t["taper_soc"] or demand < 5 or s.energy <= 0:
                    continue
                short = power < demand * (1 - t["shortfall_tolerance"])
                s.samples.append(Sample(elapsed, busy.count(sid, at), short, mid))

    messages: dict[str, list] = defaultdict(list)
    for r in db.rows("SELECT * FROM messages ORDER BY julianday(ts), id"):
        messages[r["station_id"]].append(r)
    return Case(db.meta()["station_in_question"], stations, sessions, readings, messages,
                db.rows("SELECT * FROM status ORDER BY julianday(ts), message_id"), db.window(), t)


# -- features: each returns evidence message ids when it fires, else None --

def _share(items: list, test: Callable[[Any], bool]) -> float:
    return sum(map(test, items)) / len(items) if items else 0.0


def _short_share(sessions: list[Session], keep: Callable[[Sample], bool] = lambda _: True) -> float | None:
    samples = [x for s in sessions for x in s.samples if keep(x)]
    return _share(samples, lambda x: x.short) if len(samples) >= 20 else None


def _short_ids(sessions: list[Session], keep: Callable[[Sample], bool] = lambda _: True) -> list[int]:
    return [x.message_id for s in sessions for x in s.samples if x.short and keep(x)][:5]


def backend_link_flapping(c: Case) -> list[int] | None:
    def late(m: Any) -> bool:
        return epoch(m["received_ts"]) - epoch(m["ts"]) > c.t["delay_s"]

    mine = c.messages.get(c.station, [])
    peers = [m for p in c.peers() for m in c.messages.get(p, [])]
    share = _share(mine, late)
    if share > c.t["link_share"] and share > c.t["link_peer_ratio"] * _share(peers, late):
        return [m["id"] for m in mine if late(m)][:5]
    return None


def _abandoned(c: Case, station: str) -> tuple[list[int], int]:
    asked = [m for m in c.messages.get(station, []) if m["action"] == "Authorize" and '"idToken"' in m["payload"]]
    starts = sorted(s.start for s in c.sessions.get(station, []))
    ids = []
    for m in asked:
        at = epoch(m["ts"])
        i = bisect_left(starts, at - 60)
        if i >= len(starts) or starts[i] > at + c.t["auth_match_s"]:
            ids.append(m["id"])
    return ids, len(asked)


def payment_auth_timeout(c: Case) -> list[int] | None:
    ids, asked = _abandoned(c, c.station)
    others = [_abandoned(c, p) for p in c.peers()]
    peer_share = sum(len(i) for i, _ in others) / max(sum(n for _, n in others), 1)
    share = len(ids) / max(asked, 1)
    if len(ids) >= c.t["auth_min_count"] and share >= c.t["auth_share"] and share > c.t["auth_peer_ratio"] * peer_share:
        return ids[:5]
    return None


def _ramp_without_current(c: Case, s: Session) -> bool:
    return (s.energy < c.t["energised_kwh"] and s.max("voltage_v") > c.t["contactor_volts"]
            and s.max("current_a") < c.t["contactor_amps"])


def contactor_not_closing(c: Case) -> list[int] | None:
    hits = [s for s in c.mine() if _ramp_without_current(c, s)]
    peer_share = _share(c.theirs(), lambda s: _ramp_without_current(c, s))
    if (len(hits) >= c.t["contactor_min_count"]
            and len(hits) / len(c.mine()) > c.t["contactor_peer_ratio"] * peer_share):
        return [s.row["last_message_id"] for s in hits][:5]
    return None


def ccs_comms_intermittent(c: Case) -> list[int] | None:
    by_connector: dict[int, list[Session]] = defaultdict(list)
    for s in c.mine():
        by_connector[s.row["connector_id"]].append(s)

    def dead(s: Session) -> bool:
        return s.energy < c.t["energised_kwh"] and not _ramp_without_current(c, s)

    for connector, group in by_connector.items():
        hits = [s for s in group if dead(s)]
        rest = [s for k, g in by_connector.items() if k != connector for s in g]
        share = _share(group, dead)
        if (len(hits) >= c.t["ccs_min_count"] and share >= c.t["ccs_share"]
                and share > c.t["ccs_other_ratio"] * _share(rest, dead)):
            return [s.row["last_message_id"] for s in hits][:5]
    return None


def _odd_stop(c: Case, s: Session) -> bool:
    return s.energy >= c.t["energised_kwh"] and s.row["stop_reason"] not in c.t["normal_stops"]


def _night_or_humid(c: Case, s: Session) -> bool:
    evening, morning = c.t["isolation_night"]
    hour = int(s.end // 3600) % 24
    if hour >= evening or hour < morning:
        return True
    near = [v for at, v, _ in c.readings.get(s.row["station_id"], {}).get("humidity_pct", [])
            if abs(at - s.end) <= 1800]
    return bool(near) and statistics.fmean(near) >= c.t["isolation_humidity"]


def isolation_monitor_false_trip(c: Case) -> list[int] | None:
    hits = [s for s in c.mine() if _odd_stop(c, s)]
    peer_share = _share(c.theirs(), lambda s: _odd_stop(c, s))
    if (len(hits) >= c.t["isolation_min_count"]
            and len(hits) / len(c.mine()) > c.t["isolation_peer_ratio"] * peer_share
            and _share(hits, lambda s: _night_or_humid(c, s)) >= c.t["isolation_night_share"]):
        return [s.row["last_message_id"] for s in hits][:5]
    return None


def site_power_limit(c: Case) -> list[int] | None:
    def rise(sessions: list[Session]) -> float | None:
        busy = _short_share(sessions, lambda x: x.busy >= c.t["site_busy"])
        idle = _short_share(sessions, lambda x: x.busy == 0)
        return None if busy is None or idle is None else busy - idle

    site = c.stations[c.station]["site_id"]
    neighbours = [s for p in c.peers() if c.stations[p]["site_id"] == site for s in c.sessions.get(p, [])]
    mine, theirs = rise(c.mine()), rise(neighbours)
    if mine is not None and theirs is not None and mine > c.t["site_station_rise"] and theirs > c.t["site_peer_rise"]:
        return _short_ids(c.mine(), lambda x: x.busy >= c.t["site_busy"])
    return None


def power_module_lost(c: Case) -> list[int] | None:
    station = c.stations[c.station]
    modules = station["module_count"]
    if not modules or modules < 2:
        return None
    cap = station["rated_kw"] * (modules - 1) / modules
    demanding = [s for s in c.mine() if s.energy > 0 and
                 max(s.max("power_requested_kw"), 0.0) > cap * c.t["module_demand_over_cap"]]
    if len(demanding) < c.t["module_min_sessions"]:
        return None
    capped = [s for s in demanding if s.max("power_kw") <= cap * c.t["module_cap_slack"]]
    at_cap = statistics.median(s.max("power_kw") for s in demanding) >= cap * 0.9
    if at_cap and len(capped) / len(demanding) >= c.t["module_capped_share"]:
        return _short_ids(capped) or [s.row["last_message_id"] for s in capped][:5]
    return None


def _loaded_temp(c: Case, station: str, measure: str) -> float | None:
    values = []
    for s in c.sessions.get(station, []):
        if s.energy > 0:
            readings = c.readings.get(station, {}).get(measure, [])
            i = bisect_left(readings, (s.start,))
            while i < len(readings) and readings[i][0] <= s.end:
                values.append(readings[i][1])
                i += 1
    if not values:
        return None
    values.sort()
    return values[int(0.9 * (len(values) - 1))]


def _temp_excess(c: Case, measure: str) -> float:
    mine = _loaded_temp(c, c.station, measure)
    peers = [v for p in c.peers() if (v := _loaded_temp(c, p, measure)) is not None]
    return 0.0 if mine is None or not peers else mine - statistics.median(peers)


def connector_temp_sensor_drift(c: Case) -> list[int] | None:
    share = _short_share(c.mine())
    if (share is not None and share > c.t["drift_shortfall"]
            and _temp_excess(c, "connector_temp_c") > c.t["drift_temp_excess_c"]
            and _temp_excess(c, "module_temp_c") < c.t["drift_module_excess_c"]):
        return _short_ids(c.mine())
    return None


def cooling_degraded(c: Case) -> list[int] | None:
    late = _short_share(c.mine(), lambda x: x.elapsed_min >= c.t["late_min"])
    early = _short_share(c.mine(), lambda x: x.elapsed_min < c.t["late_min"])
    if (late is not None and early is not None and late - early > c.t["cooling_late_rise"]
            and _temp_excess(c, "module_temp_c") > c.t["cooling_temp_excess_c"]):
        return _short_ids(c.mine(), lambda x: x.elapsed_min >= c.t["late_min"])
    return None


def vehicle_side_limit(c: Case) -> list[int] | None:
    rated = c.stations[c.station]["rated_kw"]
    peaks: dict[str, list[float]] = defaultdict(list)
    for group in c.sessions.values():
        for s in group:
            if s.energy >= c.t["energised_kwh"]:
                peaks[s.row["vehicle_model"]].append(s.row["peak_kw"] or 0.0)
    slow = {m for m, v in peaks.items() if statistics.median(v) < rated * c.t["vehicle_low_fraction"]}
    energised = [s for s in c.mine() if s.energy >= c.t["energised_kwh"]]
    for model in slow:
        hits = [s for s in energised if s.row["vehicle_model"] == model]
        if energised and len(hits) / len(energised) >= c.t["vehicle_session_share"]:
            return [s.row["last_message_id"] for s in hits][:5]
    return None


# Most distinctive signatures first, so a vaguer power rule cannot claim them.
DECISION_ORDER = (
    backend_link_flapping, payment_auth_timeout, contactor_not_closing, ccs_comms_intermittent,
    isolation_monitor_false_trip, site_power_limit, power_module_lost, connector_temp_sensor_drift,
    cooling_degraded, vehicle_side_limit,
)


def rules(path: Path, t: dict[str, Any] = THRESHOLDS) -> tuple[str, list[int]]:
    case = load(path, t)
    for feature in DECISION_ORDER:
        evidence = feature(case)
        if evidence is not None:
            return feature.__name__, [i for i in evidence if i is not None]
    return "no_fault", []


def uptime_only(path: Path, t: dict[str, Any] = THRESHOLDS) -> tuple[str, list[int]]:
    """Sees status messages only. A station above the uptime floor looks fine to it."""
    db = CaseDB(path)
    station = db.meta()["station_in_question"]
    start, end = db.window()
    connectors = db.stations()[station]["connectors"]
    down, since = 0.0, {}
    for r in db.rows("SELECT * FROM status WHERE station_id = ? ORDER BY julianday(ts), message_id", (station,)):
        at, key = epoch(r["ts"]), r["connector_id"]
        if r["status"] in UPTIME_DOWN:
            since.setdefault(key, at)
        elif key in since:
            down += at - since.pop(key)
    down += sum(end - at for at in since.values())
    uptime = 1 - down / max((end - start) * connectors, 1)
    return ("no_fault" if uptime >= t["uptime_floor"] else "insufficient_evidence"), []


def run(name: str, predict: Callable[[Path], tuple[str, list[int]]], cases_dir: Path, runs_dir: Path,
        limit: int | None = None) -> None:
    for path in case_paths(cases_dir, limit):
        out = runs_dir / name / path.stem
        out.mkdir(parents=True, exist_ok=True)
        cause, evidence = predict(path)
        write_json(out / "diagnosis.json", {
            "cause": cause, "confidence": 0.5, "evidence_message_ids": evidence, "reasoning": name,
            "peers_compared": sorted(CaseDB(path).stations()),
        })
        write_json(out / "result.json", {"case_id": path.stem, "status": "ok"})


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="cfi.eval.baselines")
    parser.add_argument("--split", required=True, choices=("dev", "test"))
    parser.add_argument("--cases-dir", type=Path)
    parser.add_argument("--runs-dir", type=Path, default=REPO / "runs")
    parser.add_argument("--which", choices=("uptime", "rules", "majority", "all"), default="all")
    parser.add_argument("--label", default="no_fault", choices=CAUSES, help="label the majority baseline returns")
    parser.add_argument("--thresholds", type=json.loads, default={}, help="JSON overrides (tuning, dev only)")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args(argv)
    if args.thresholds and args.split != "dev":
        parser.error("thresholds are tuned on dev only")
    unknown = set(args.thresholds) - set(THRESHOLDS)
    if unknown:
        parser.error(f"unknown thresholds: {', '.join(sorted(unknown))}")
    t = THRESHOLDS | args.thresholds
    cases_dir = args.cases_dir or REPO / "data" / "cases" / args.split
    predictors = {
        "uptime": lambda p: uptime_only(p, t),
        "rules": lambda p: rules(p, t),
        "majority": lambda p: (args.label, []),
    }
    for which, predict in predictors.items():
        if args.which in (which, "all"):
            run(f"baseline-{which}-{args.split}", predict, cases_dir, args.runs_dir, args.limit)
            print(f"wrote {args.runs_dir / f'baseline-{which}-{args.split}'}")


if __name__ == "__main__":
    main()
