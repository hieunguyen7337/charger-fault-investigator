"""The baselines the agent is compared with. They read case databases only."""
from __future__ import annotations

import argparse
import json
import statistics
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from cfi.eval.common import REPO, case_paths, write_json
from cfi.labels import CAUSES
from cfi.mcp.db import Busy, CaseDB, epoch

# Where the dev tuner (--tune) starts from. THRESHOLDS below holds what it chose.
START: dict[str, Any] = {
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
    "site_busy": 1,
    "site_station_rise": 0.25,
    "site_peer_rise": 0.15,
    "module_min_sessions": 8,
    "module_demand_over_cap": 1.08,
    "module_cap_slack": 1.04,
    "module_cap_floor": 0.90,
    "drift_temp_excess_c": 6.0,
    "drift_module_excess_c": 5.0,
    "drift_shortfall": 0.05,
    "cooling_temp_excess_c": 6.0,
    "cooling_shortfall": 0.10,
    "vehicle_low_fraction": 0.45,
    "vehicle_session_share": 0.30,
    "vehicle_fresh_soc": 60.0,
    "vehicle_low_request": 0.60,
    "vehicle_low_share": 0.15,
    "vehicle_elsewhere_min": 3,
}
THRESHOLDS: dict[str, Any] = START | {
    "link_share": 0.0075,
    "site_station_rise": 0.125,
    "drift_temp_excess_c": 15.0,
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


# A fault that has started is still there at the end of the week, so every rule cites its latest signs.
def _short_ids(sessions: list[Session], keep: Callable[[Sample], bool] = lambda _: True) -> list[int]:
    return [x.message_id for s in sessions for x in s.samples if x.short and keep(x)][-5:]


def backend_link_flapping(c: Case) -> list[int] | None:
    # A dropping network link holds messages back, so they arrive well after the time they carry.
    def late(m: Any) -> bool:
        return epoch(m["received_ts"]) - epoch(m["ts"]) > c.t["delay_s"]

    mine = c.messages.get(c.station, [])
    peers = [m for p in c.peers() for m in c.messages.get(p, [])]
    share = _share(mine, late)
    if share > c.t["link_share"] and share > c.t["link_peer_ratio"] * _share(peers, late):
        return [m["id"] for m in mine if late(m)][-5:]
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
    # A slow authorisation makes drivers leave: an id is presented and no transaction follows.
    ids, asked = _abandoned(c, c.station)
    others = [_abandoned(c, p) for p in c.peers()]
    peer_share = sum(len(i) for i, _ in others) / max(sum(n for _, n in others), 1)
    share = len(ids) / max(asked, 1)
    if len(ids) >= c.t["auth_min_count"] and share >= c.t["auth_share"] and share > c.t["auth_peer_ratio"] * peer_share:
        return ids[-5:]
    return None


def _ramp_without_current(c: Case, s: Session) -> bool:
    return (s.energy < c.t["energised_kwh"] and s.max("voltage_v") > c.t["contactor_volts"]
            and s.max("current_a") < c.t["contactor_amps"])


def contactor_not_closing(c: Case) -> list[int] | None:
    # An open contactor lets voltage ramp on the charger side while no current can reach the battery.
    hits = [s for s in c.mine() if _ramp_without_current(c, s)]
    peer_share = _share(c.theirs(), lambda s: _ramp_without_current(c, s))
    if (len(hits) >= c.t["contactor_min_count"]
            and len(hits) / len(c.mine()) > c.t["contactor_peer_ratio"] * peer_share):
        return [s.row["last_message_id"] for s in hits][-5:]
    return None


def ccs_comms_intermittent(c: Case) -> list[int] | None:
    # A noisy signal line breaks the handshake on its own connector, before any voltage or energy.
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
            return [s.row["last_message_id"] for s in hits][-5:]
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
    # Damp air raises leakage, so an over-sensitive monitor stops sessions mid-way at night or in humid hours.
    hits = [s for s in c.mine() if _odd_stop(c, s)]
    peer_share = _share(c.theirs(), lambda s: _odd_stop(c, s))
    if (len(hits) >= c.t["isolation_min_count"]
            and len(hits) / len(c.mine()) > c.t["isolation_peer_ratio"] * peer_share
            and _share(hits, lambda s: _night_or_humid(c, s)) >= c.t["isolation_night_share"]):
        return [s.row["last_message_id"] for s in hits][-5:]
    return None


def site_power_limit(c: Case) -> list[int] | None:
    # A shared grid connection has less to give each station when others on the site draw, so all of them fall short together.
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
    # A dead module stays dead: from some moment on no session ever passes (N-1)/N of rated power, however much it asks.
    station = c.stations[c.station]
    modules = station["module_count"]
    if not modules or modules < 2:
        return None
    cap = station["rated_kw"] * (modules - 1) / modules
    demanding = sorted((s for s in c.mine() if s.energy > 0 and
                        s.max("power_requested_kw") > cap * c.t["module_demand_over_cap"]), key=lambda s: s.start)
    since: list[Session] = []
    for s in reversed(demanding):
        if s.max("power_kw") > cap * c.t["module_cap_slack"]:
            break
        since.append(s)
    since.reverse()
    if (len(since) >= c.t["module_min_sessions"]
            and statistics.median(s.max("power_kw") for s in since) >= cap * c.t["module_cap_floor"]):
        return _short_ids(since) or [s.row["last_message_id"] for s in since][-5:]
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
    # A sensor reading high derates power while the connector reads far hotter than peers and the modules do not.
    share = _short_share(c.mine())
    if (share is not None and share > c.t["drift_shortfall"]
            and _temp_excess(c, "connector_temp_c") > c.t["drift_temp_excess_c"]
            and _temp_excess(c, "module_temp_c") < c.t["drift_module_excess_c"]):
        return _short_ids(c.mine())
    return None


def cooling_degraded(c: Case) -> list[int] | None:
    # Less coolant flow makes this station's modules run far hotter than its peers', and heat forces the power down.
    share = _short_share(c.mine())
    if (share is not None and share > c.t["cooling_shortfall"]
            and _temp_excess(c, "module_temp_c") > c.t["cooling_temp_excess_c"]):
        return _short_ids(c.mine(), lambda x: x.elapsed_min >= c.t["late_min"]) or _short_ids(c.mine())
    return None


def _asked_kw(s: Session) -> float:
    return s.max("power_requested_kw")


def _low_requests(c: Case) -> list[Session] | None:
    """Sessions here in which one model asked far less than the same model asks in its best sessions."""
    by_model: dict[str, list[Session]] = defaultdict(list)
    for group in c.sessions.values():
        for s in group:
            soc = s.row["soc_start"]
            # A nearly full battery asks for little anyway, so only sessions that start low are compared.
            if s.energy >= c.t["energised_kwh"] and soc is not None and soc < c.t["vehicle_fresh_soc"]:
                by_model[s.row["vehicle_model"]].append(s)
    energised = sum(s.energy >= c.t["energised_kwh"] for s in c.mine())
    for group in by_model.values():
        asked = sorted(map(_asked_kw, group))
        usual = asked[int(0.9 * (len(asked) - 1))]
        low = [s for s in group if _asked_kw(s) < usual * c.t["vehicle_low_request"]]
        here = [s for s in low if s.row["station_id"] == c.station]
        if here and len(here) >= energised * c.t["vehicle_low_share"] and len(low) - len(here) >= c.t["vehicle_elsewhere_min"]:
            return here
    return None


def vehicle_side_limit(c: Case) -> list[int] | None:
    # The car sets what it asks for, so a limit in the car goes with it to every station.
    rated = c.stations[c.station]["rated_kw"]
    peaks: dict[str, list[float]] = defaultdict(list)
    for group in c.sessions.values():
        for s in group:
            if s.energy >= c.t["energised_kwh"]:
                peaks[s.row["vehicle_model"]].append(s.row["peak_kw"] or 0.0)
    slow = {m for m, v in peaks.items() if statistics.median(v) < rated * c.t["vehicle_low_fraction"]}
    energised = [s for s in c.mine() if s.energy >= c.t["energised_kwh"]]
    for model in sorted(slow):
        hits = [s for s in energised if s.row["vehicle_model"] == model]
        if energised and len(hits) / len(energised) >= c.t["vehicle_session_share"]:
            return [s.row["last_message_id"] for s in hits][-5:]
    low = _low_requests(c)
    return [s.row["last_message_id"] for s in low][-5:] if low else None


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


# What the dev tuner may try, per rule. Settings that change how samples are cut (settle_min, taper_soc,
# shortfall_tolerance) stay fixed.
GRID: dict[Callable, dict[str, list[float]]] = {
    backend_link_flapping: {"delay_s": [30.0, 60.0, 120.0], "link_share": [0.005, 0.0075, 0.01, 0.0125, 0.02],
                            "link_peer_ratio": [2.0, 3.0, 5.0]},
    payment_auth_timeout: {"auth_match_s": [180.0, 300.0, 600.0], "auth_min_count": [3, 4, 6],
                           "auth_share": [0.05, 0.10, 0.15], "auth_peer_ratio": [2.0, 2.5, 3.5]},
    contactor_not_closing: {"contactor_min_count": [2, 3, 4], "contactor_peer_ratio": [2.0, 3.0, 5.0]},
    ccs_comms_intermittent: {"ccs_min_count": [3, 4, 5], "ccs_share": [0.10, 0.15, 0.20],
                             "ccs_other_ratio": [2.0, 3.0, 4.0]},
    isolation_monitor_false_trip: {"isolation_min_count": [2, 3, 4], "isolation_peer_ratio": [2.0, 3.0, 5.0],
                                   "isolation_night_share": [0.4, 0.6, 0.8]},
    site_power_limit: {"site_busy": [1, 2], "site_station_rise": [0.10, 0.125, 0.15, 0.175, 0.20, 0.25, 0.30],
                       "site_peer_rise": [0.08, 0.10, 0.15, 0.20, 0.25, 0.30]},
    power_module_lost: {"module_min_sessions": [4, 6, 8, 10, 12], "module_cap_slack": [1.02, 1.03, 1.04, 1.06],
                        "module_cap_floor": [0.85, 0.90, 0.95]},
    connector_temp_sensor_drift: {"drift_temp_excess_c": [6.0, 8.0, 10.0, 15.0, 20.0, 25.0],
                                  "drift_module_excess_c": [5.0, 8.0, 12.0], "drift_shortfall": [0.05, 0.10, 0.15]},
    cooling_degraded: {"cooling_temp_excess_c": [6.0, 10.0, 12.0, 15.0, 18.0, 20.0],
                       "cooling_shortfall": [0.05, 0.10, 0.15, 0.20]},
    vehicle_side_limit: {"vehicle_low_fraction": [0.40, 0.45, 0.50], "vehicle_session_share": [0.25, 0.30, 0.35],
                         "vehicle_low_request": [0.50, 0.60, 0.70], "vehicle_low_share": [0.10, 0.15, 0.20, 0.25],
                         "vehicle_elsewhere_min": [1, 3, 5]},
}


def fit(correct: Callable[[dict[str, Any]], int], start: dict[str, Any] = START, passes: int = 4) -> dict[str, Any]:
    """Coordinate search. A value stays if nothing beats it; otherwise the middle of the best run of grid values wins."""
    t = dict(start)
    for _ in range(passes):
        before = dict(t)
        for grid in GRID.values():
            for name, values in grid.items():
                scores = [correct(t | {name: v}) for v in values]
                if max(scores) <= correct(t):
                    continue
                first = scores.index(max(scores))
                last = first
                while last + 1 < len(values) and scores[last + 1] == scores[first]:
                    last += 1
                t[name] = values[(first + last) // 2]
        if t == before:
            break
    return t


def tune(cases_dir: Path, score_path: Path) -> None:
    """Choose thresholds on dev, then again with each case index held out. Labels come from score.py's report."""
    from cfi.cases import case_id_for

    report = json.loads(score_path.read_text(encoding="utf-8"))
    if report["split"] != "dev":
        raise SystemExit("thresholds are tuned on dev only")
    truth = {c["case_id"]: c["truth"] for c in report["cases"]}
    index = {case_id_for("dev", cause, i): i for cause in CAUSES for i in range(8)}
    cases = {p.stem: load(p, START) for p in case_paths(cases_dir)}
    cache: dict[tuple, bool] = {}

    def predict(case_id: str, t: dict[str, Any]) -> str:
        for feature in DECISION_ORDER:
            key = (case_id, feature, *(t[name] for name in GRID[feature]))
            if key not in cache:
                cases[case_id].t = t
                cache[key] = feature(cases[case_id]) is not None
            if cache[key]:
                return feature.__name__
        return "no_fault"

    def fitted(ids: list[str]) -> dict[str, Any]:
        return fit(lambda t: sum(predict(i, t) == truth[i] for i in ids))

    chosen = fitted(list(truth))
    print("chosen on all dev cases:", json.dumps({k: v for k, v in chosen.items() if v != START[k]}))
    print("correct with them:", sum(predict(i, chosen) == truth[i] for i in truth), "of", len(truth))
    held: dict[str, str] = {}
    for fold in range(8):
        t = fitted([i for i in truth if index[i] != fold])
        out = [i for i in truth if index[i] == fold]
        held.update({i: predict(i, t) for i in out})
        print(f"index {fold}: held out {sum(held[i] == truth[i] for i in out)}/{len(out)}; changed from chosen:",
              json.dumps({k: v for k, v in t.items() if v != chosen[k]}))
    print("leave-one-index-out:", sum(held[i] == truth[i] for i in truth), "of", len(truth))
    for cause in CAUSES:
        ids = [i for i in truth if truth[i] == cause]
        print(f"  {cause}: {sum(held[i] == cause for i in ids)}/{len(ids)}",
              dict(Counter(held[i] for i in ids if held[i] != cause)) or "")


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
    parser.add_argument("--tune", action="store_true",
                        help="fit thresholds on dev and report leave-one-index-out; needs a scored baseline-rules-dev run")
    args = parser.parse_args(argv)
    if args.thresholds and args.split != "dev":
        parser.error("thresholds are tuned on dev only")
    unknown = set(args.thresholds) - set(THRESHOLDS)
    if unknown:
        parser.error(f"unknown thresholds: {', '.join(sorted(unknown))}")
    t = THRESHOLDS | args.thresholds
    cases_dir = args.cases_dir or REPO / "data" / "cases" / args.split
    if args.tune:
        if args.split != "dev":
            parser.error("thresholds are tuned on dev only")
        tune(cases_dir, args.runs_dir / "baseline-rules-dev" / "score.json")
        return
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
