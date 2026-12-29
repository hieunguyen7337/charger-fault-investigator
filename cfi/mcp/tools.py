"""The tool bodies. Each returns short text; bad arguments raise ToolError."""
from __future__ import annotations

import json
import math
import statistics
import threading
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from cfi.labels import CAUSES
from cfi.mcp.db import MEASURES, Busy, CaseDB, epoch, fmt_ts
from cfi.mcp.render import BUDGET, clip, num, page, short, size

INSUFFICIENT = "insufficient_evidence"
OUTCOMES = ("sessions", "zero_energy_share", "energy_kwh", "peak_kw", "duration_min", "soc_gain", "stop_reasons")
GROUPS = ("none", "connector", "vehicle_model", "hour_of_day", "neighbours_busy")
STATS = ("median", "mean", "min", "max")
DOWN = ("Faulted", "Unavailable")


def _stat(values: list[float], stat: str) -> float:
    if stat == "mean":
        return statistics.fmean(values)
    if stat == "min":
        return min(values)
    if stat == "max":
        return max(values)
    return statistics.median(values)


def _minutes(row: Any) -> float | None:
    if not row["start_ts"] or not row["end_ts"]:
        return None
    return (epoch(row["end_ts"]) - epoch(row["start_ts"])) / 60


def _session_line(s: Any) -> str:
    return (
        f"{s['session_id']} {s['station_id']} c{s['connector_id']} {s['vehicle_model']} {s['start_ts']} "
        f"{num(_minutes(s))}min {num(s['energy_kwh'])}kWh peak {num(s['peak_kw'])} "
        f"soc {num(s['soc_start'])}>{num(s['soc_end'])} stop={s['stop_reason']}"
    )


class Toolbox:
    def __init__(self, db_path: Path, out_path: Path, labels: tuple[str, ...] = CAUSES) -> None:
        self.db = CaseDB(db_path)
        self.out = Path(out_path)
        self.labels = labels
        self.peers_compared: set[str] = set()
        self._lock = threading.Lock()

    # -- argument checks -------------------------------------------------

    def _station(self, station_id: str | None, required: bool = False) -> str | None:
        if station_id is None and not required:
            return None
        known = self.db.stations()
        if station_id not in known:
            raise ToolError(f"unknown station_id {short(station_id, 40)!r}; known: {', '.join(known)}")
        return station_id

    def _connector(self, connector_id: int | None) -> int | None:
        if connector_id is None:
            return None
        most = max(r["connectors"] for r in self.db.stations().values())
        if not 1 <= connector_id <= most:
            raise ToolError(f"connector_id must be between 1 and {most}")
        return connector_id

    @staticmethod
    def _time(name: str, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return fmt_ts(epoch(value))
        except (ValueError, OverflowError, OSError):
            raise ToolError(f"{name} must be an ISO 8601 time such as 2026-01-05T14:00:00Z") from None

    @staticmethod
    def _paging(offset: int, limit: int) -> None:
        if offset < 0:
            raise ToolError("offset must be 0 or more")
        if not 1 <= limit <= 100:
            raise ToolError("limit must be between 1 and 100")

    def _where(self, column: str, station_id: str | None, start: str | None, end: str | None) -> tuple[list[str], list[Any]]:
        clauses, params = [], []
        if self._station(station_id):
            clauses.append("station_id = ?")
            params.append(station_id)
        for name, value, op in (("start", start, ">="), ("end", end, "<=")):
            if self._time(name, value):
                clauses.append(f"julianday({column}) {op} julianday(?)")
                params.append(self._time(name, value))
        return clauses, params

    def _paged(self, header: list[str], table: str, columns: str, clauses: list[str], params: list[Any],
               order: str, offset: int, limit: int, line: Any) -> str:
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        total = self.db.rows(f"SELECT COUNT(*) FROM {table}{where}", params)[0][0]
        rows = self.db.rows(f"SELECT {columns} FROM {table}{where} ORDER BY {order} LIMIT ? OFFSET ?",
                            [*params, limit, offset])
        return page(header, (line(r) for r in rows), total, offset)

    # -- tools -----------------------------------------------------------

    def fleet_overview(self) -> str:
        meta = self.db.meta()
        counts = {r[0]: r[1] for r in self.db.rows("SELECT station_id, COUNT(*) FROM sessions GROUP BY station_id")}
        models = self.db.rows("SELECT vehicle_model, COUNT(*) FROM sessions GROUP BY vehicle_model ORDER BY 2 DESC")
        head = [f"{key}: {short(meta.get(key, '-'), 300)}" for key in
                ("case_id", "station_in_question", "window_start", "window_end", "complaint")]
        head.append("station site model firmware rated_kw modules connectors sessions")
        rows = [
            f"{sid} {s['site_id']} {s['model']} {s['firmware']} {num(s['rated_kw'])} {s['module_count']} "
            f"{s['connectors']} {counts.get(sid, 0)}"
            for sid, s in self.db.stations().items()
        ]
        rows.append("vehicle models (sessions): " + ", ".join(f"{m[0]} ({m[1]})" for m in models[:20]))
        return clip("\n".join(head + rows))

    def uptime_report(self, station_id: str | None = None, offset: int = 0) -> str:
        self._station(station_id)
        self._paging(offset, 1)
        start, end = self.db.window()
        history: dict[tuple[str, int], list[Any]] = defaultdict(list)
        for r in self.db.rows("SELECT * FROM status ORDER BY julianday(ts), message_id"):
            history[(r["station_id"], r["connector_id"])].append(r)
        header = ["uptime = share of the window not Faulted or Unavailable, per connector",
                  "station connector uptime_pct down_spells"]
        spells: list[str] = []
        for sid, station in self.db.stations().items():
            if station_id and sid != station_id:
                continue
            for connector in range(1, station["connectors"] + 1):
                rows = history.get((sid, connector), [])
                down_s, count, since = 0.0, 0, None
                for r in [*rows, None]:
                    at = end if r is None else min(max(epoch(r["ts"]), start), end)
                    is_down = r is not None and r["status"] in DOWN
                    if since is not None and not is_down:
                        down_s += at - since[0]
                        spells.append(f"{sid} c{connector} {since[1]} from {fmt_ts(since[0])} "
                                      f"{(at - since[0]) / 60:.1f}min msg {since[2]}")
                        since = None
                    elif since is None and is_down:
                        since, count = (at, r["status"], r["message_id"]), count + 1
                header.append(f"{sid} c{connector} {100 * (1 - down_s / max(end - start, 1)):.2f} {count}")
        if not station_id:
            header.append("give station_id to list that station's down spells")
            return clip("\n".join(header))
        header.append("down spells:")
        return page(header, spells[offset:], len(spells), offset)

    def list_sessions(self, station_id: str | None = None, connector_id: int | None = None,
                      vehicle_model: str | None = None, stop_reason: str | None = None,
                      max_energy_kwh: float | None = None, start: str | None = None, end: str | None = None,
                      offset: int = 0, limit: int = 30) -> str:
        self._paging(offset, limit)
        clauses, params = self._where("start_ts", station_id, start, end)
        if self._connector(connector_id) is not None:
            clauses.append("connector_id = ?")
            params.append(connector_id)
        for column, value in (("vehicle_model", vehicle_model), ("stop_reason", stop_reason)):
            if value is None:
                continue
            known = [r[0] for r in self.db.rows(f"SELECT DISTINCT {column} FROM sessions ORDER BY 1") if r[0] is not None]
            if value not in known:
                raise ToolError(short(f"unknown {column}; known: {', '.join(known)}", 500))
            clauses.append(f"{column} = ?")
            params.append(value)
        if max_energy_kwh is not None:
            clauses.append("energy_kwh <= ?")
            params.append(max_energy_kwh)
        header = ["session_id station connector vehicle start duration energy peak_kw soc stop_reason"]
        return self._paged(header, "sessions", "*", clauses, params, "julianday(start_ts), session_id",
                           offset, limit, _session_line)

    def _session(self, session_id: str) -> Any:
        rows = self.db.rows("SELECT * FROM sessions WHERE session_id = ?", (session_id,))
        if not rows:
            raise ToolError(f"unknown session_id {short(session_id, 60)!r}; get ids from list_sessions")
        return rows[0]

    def _session_samples(self, s: Any) -> list[Any]:
        """Readings tagged with the session, plus station readings taken while it ran."""
        return self.db.rows(
            "SELECT * FROM telemetry WHERE station_id = ? AND (session_id = ? OR (session_id IS NULL"
            " AND (connector_id IS NULL OR connector_id IN (0, ?))"
            " AND julianday(ts) BETWEEN julianday(?) AND julianday(?))) ORDER BY julianday(ts), message_id",
            (s["station_id"], s["session_id"], s["connector_id"], s["start_ts"], s["end_ts"] or s["start_ts"]),
        )

    def session_detail(self, session_id: str) -> str:
        s = self._session(session_id)
        samples = self._session_samples(s)
        out = [_session_line(s), f"end {s['end_ts']}; message ids {s['first_message_id']}..{s['last_message_id']}"]
        by_measure: dict[str, list[float]] = defaultdict(list)
        by_time: dict[str, dict[str, Any]] = defaultdict(dict)
        for r in samples:
            by_measure[r["measure"]].append(r["value"])
            by_time[r["ts"]][r["measure"]] = (r["value"], r["message_id"])
        out.append("measure n min median max")
        out += [f"{m} {len(v)} {num(min(v))} {num(statistics.median(v))} {num(max(v))}" for m, v in by_measure.items()]
        times = sorted(by_time, key=epoch)
        columns = [m for m in MEASURES if m in by_measure]
        if times:
            picks = sorted({round(i * (len(times) - 1) / 11) for i in range(12)})
            out.append(f"{len(picks)} of {len(times)} reading times (use telemetry_summary for more):")
            out.append("time msg_id " + " ".join(columns))
            for i in picks:
                cell = by_time[times[i]]
                first = min(v[1] for v in cell.values())
                out.append(f"{times[i]} {first} " + " ".join(num(cell[m][0]) if m in cell else "-" for m in columns))
        lo, hi = fmt_ts(epoch(s["start_ts"]) - 300), fmt_ts(epoch(s["end_ts"] or s["start_ts"]) + 300)
        between = " AND station_id = ? AND julianday(ts) BETWEEN julianday(?) AND julianday(?) ORDER BY julianday(ts)"
        extra = [f"status {r['ts']} c{r['connector_id']} {r['status']} msg {r['message_id']}" for r in
                 self.db.rows("SELECT * FROM status WHERE connector_id = ?" + between,
                              (s["connector_id"], s["station_id"], lo, hi))]
        extra += [f"event {r['ts']} {r['component']}/{r['variable']}={short(r['value'], 30)} sev {r['severity']} "
                  f"msg {r['message_id']}" for r in
                  self.db.rows("SELECT * FROM events WHERE 1" + between, (s["station_id"], lo, hi))]
        out.append("status changes and events from 5 min before to 5 min after:")
        used = size("\n".join(out))
        shown = 0
        for line in extra:
            used += size(line) + 1
            if used > BUDGET:
                break
            out.append(line)
            shown += 1
        if shown < len(extra):
            out.append(f"{len(extra) - shown} more cut; use list_events or search_messages")
        return clip("\n".join(out))

    def telemetry_summary(self, station_id: str, measure: str, connector_id: int | None = None,
                          session_id: str | None = None, start: str | None = None, end: str | None = None,
                          bins: int = 24) -> str:
        self._station(station_id, required=True)
        self._connector(connector_id)
        if measure not in MEASURES:
            raise ToolError(f"unknown measure; use one of: {', '.join(MEASURES)}")
        if not 1 <= bins <= 60:
            raise ToolError("bins must be between 1 and 60")
        start, end = self._time("start", start), self._time("end", end)
        if session_id is not None:
            session = self._session(session_id)
            if session["station_id"] != station_id:
                raise ToolError("that session is on another station")
            rows = [r for r in self._session_samples(session) if r["measure"] == measure]
        else:
            rows = self.db.rows("SELECT * FROM telemetry WHERE station_id = ? AND measure = ? "
                                "ORDER BY julianday(ts), message_id", (station_id, measure))
        points = [
            (epoch(r["ts"]), r["value"], r["message_id"]) for r in rows
            if (connector_id is None or r["connector_id"] in (None, 0, connector_id))
            and (start is None or epoch(r["ts"]) >= epoch(start))
            and (end is None or epoch(r["ts"]) <= epoch(end))
        ]
        if not points:
            return "no readings match"
        values = [p[1] for p in points]
        lo, hi = points[0][0], points[-1][0]
        width = max((hi - lo) / bins, 1.0)
        grouped: dict[int, list[tuple[float, float, int]]] = defaultdict(list)
        for p in points:
            grouped[min(int((p[0] - lo) / width), bins - 1)].append(p)
        header = [f"{station_id} {measure} ({rows[0]['unit']}): n {len(values)} min {num(min(values))} "
                  f"median {num(statistics.median(values))} max {num(max(values))}",
                  "empty time bins are left out. first_reading_in_bin n min mean max msg_id_of_max"]
        lines = []
        for i in sorted(grouped):
            vals = [p[1] for p in grouped[i]]
            top = max(grouped[i], key=lambda p: p[1])
            lines.append(f"{fmt_ts(grouped[i][0][0])} {len(vals)} {num(min(vals))} {num(statistics.fmean(vals))} "
                         f"{num(max(vals))} {top[2]}")
        return page(header, lines, len(lines), 0)

    def compare_with_peers(self, metric: str, group_by: str = "none", stat: str = "median",
                           start: str | None = None, end: str | None = None) -> str:
        if metric not in MEASURES and metric not in OUTCOMES:
            raise ToolError(f"unknown metric; use a measure ({', '.join(MEASURES)}) or a session outcome "
                            f"({', '.join(OUTCOMES)})")
        if group_by not in GROUPS:
            raise ToolError(f"group_by must be one of: {', '.join(GROUPS)}")
        if stat not in STATS:
            raise ToolError(f"stat must be one of: {', '.join(STATS)}")
        if metric == "stop_reasons" and group_by != "none":
            raise ToolError("stop_reasons cannot be grouped")
        lo = epoch(self._time("start", start)) if start else -math.inf
        hi = epoch(self._time("end", end)) if end else math.inf
        stations = self.db.stations()
        sessions = self.db.sessions()
        busy = Busy(stations, sessions)
        cells: dict[tuple[Any, str], list[float]] = defaultdict(list)

        def key(station_id: str, connector: int | None, vehicle: str | None, at: float) -> Any:
            if group_by == "connector":
                return f"c{connector}" if connector else "station-wide"
            if group_by == "vehicle_model":
                return vehicle or "(no session)"
            if group_by == "hour_of_day":
                return f"{int(at // 3600) % 24:02d}h"
            if group_by == "neighbours_busy":
                return f"busy={busy.count(station_id, at)}"
            return "all"

        if metric in MEASURES:
            by_station: dict[str, list[tuple[float, float, int, str]]] = defaultdict(list)
            vehicles = {}
            for s in sessions:
                vehicles[s["session_id"]] = s["vehicle_model"]
                if s["start_ts"] and s["end_ts"]:
                    by_station[s["station_id"]].append(
                        (epoch(s["start_ts"]), epoch(s["end_ts"]), s["connector_id"], s["vehicle_model"]))
            for r in self.db.rows("SELECT * FROM telemetry WHERE measure = ?", (metric,)):
                at = epoch(r["ts"])
                if not lo <= at <= hi:
                    continue
                vehicle = vehicles.get(r["session_id"])
                if vehicle is None and group_by == "vehicle_model":
                    vehicle = next((v for a, b, c, v in by_station[r["station_id"]]
                                    if a <= at <= b and r["connector_id"] in (None, 0, c)), None)
                cells[key(r["station_id"], r["connector_id"], vehicle, at), r["station_id"]].append(r["value"])
        else:
            for s in sessions:
                at = epoch(s["start_ts"])
                if not lo <= at <= hi:
                    continue
                if metric == "stop_reasons":
                    cells[str(s["stop_reason"]), s["station_id"]].append(1.0)
                    continue
                if metric == "sessions":
                    value: float | None = 1.0
                elif metric == "zero_energy_share":
                    value = 1.0 if not s["energy_kwh"] else 0.0
                elif metric == "duration_min":
                    value = _minutes(s)
                elif metric == "soc_gain":
                    both = s["soc_start"] is not None and s["soc_end"] is not None
                    value = s["soc_end"] - s["soc_start"] if both else None
                else:
                    value = s[metric]
                if value is not None:
                    cells[key(s["station_id"], s["connector_id"], s["vehicle_model"], at), s["station_id"]].append(value)

        self.peers_compared.update(stations)
        if metric in ("sessions", "stop_reasons"):
            what, render = "count of sessions", lambda v: str(len(v))
        elif metric == "zero_energy_share":
            what, render = "share of sessions with no energy (n)", lambda v: f"{statistics.fmean(v):.2f}({len(v)})"
        else:
            what, render = f"{stat} (n)", lambda v: f"{num(_stat(v, stat))}({len(v)})"
        header = [f"{metric}: {what}, grouped by {group_by}; one column per station",
                  "site " + " ".join(s["site_id"] for s in stations.values()),
                  "group " + " ".join(stations)]
        lines = [
            f"{group} " + " ".join(render(cells[group, sid]) if (group, sid) in cells else "-" for sid in stations)
            for group in sorted({g for g, _ in cells})
        ]
        return page(header, lines, len(lines), 0)

    def list_events(self, station_id: str | None = None, component: str | None = None, min_severity: int | None = None,
                    max_severity: int | None = None, start: str | None = None, end: str | None = None,
                    offset: int = 0, limit: int = 30) -> str:
        self._paging(offset, limit)
        clauses, params = self._where("ts", station_id, start, end)
        if component is not None:
            known = [r[0] for r in self.db.rows("SELECT DISTINCT component FROM events ORDER BY 1")]
            if component not in known:
                raise ToolError(short(f"unknown component; known: {', '.join(map(str, known))}", 500))
            clauses.append("component = ?")
            params.append(component)
        for value, op in ((min_severity, ">="), (max_severity, "<=")):
            if value is not None:
                clauses.append(f"severity {op} ?")
                params.append(value)
        kinds = self.db.rows("SELECT component, variable, COUNT(*) FROM events "
                             + (f"WHERE {' AND '.join(clauses)} " if clauses else "")
                             + "GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 15", params)
        header = ["kinds matching: " + ", ".join(f"{k[0]}/{k[1]} x{k[2]}" for k in kinds),
                  "ts station component/variable=value severity (0 is most severe) msg_id"]
        return self._paged(
            header, "events", "*", clauses, params, "julianday(ts), message_id", offset, limit,
            lambda r: f"{r['ts']} {r['station_id']} {r['component']}/{r['variable']}={short(r['value'], 40)} "
                      f"{r['severity']} {r['message_id']}",
        )

    def search_messages(self, station_id: str | None = None, action: str | None = None, text: str | None = None,
                        start: str | None = None, end: str | None = None, min_delay_s: float | None = None,
                        message_id: int | None = None, payload_offset: int = 0, offset: int = 0,
                        limit: int = 15) -> str:
        self._paging(offset, limit)
        if payload_offset < 0:
            raise ToolError("payload_offset must be 0 or more")
        delay = "(julianday(received_ts) - julianday(ts)) * 86400"
        if message_id is not None:
            rows = self.db.rows("SELECT * FROM messages WHERE id = ?", (message_id,))
            if not rows:
                raise ToolError(f"no message with id {message_id}")
            r = rows[0]
            body = r["payload"][payload_offset:payload_offset + 3000]
            left = len(r["payload"]) - payload_offset - len(body)
            note = f"\n{left} characters cut; use payload_offset={payload_offset + len(body)}" if left > 0 else ""
            return clip(f"id {r['id']} {r['station_id']} ts {r['ts']} received {r['received_ts']} "
                        f"{r['direction']} {r['action']}\n{body}{note}")
        clauses, params = self._where("ts", station_id, start, end)
        if action is not None:
            known = [r[0] for r in self.db.rows("SELECT DISTINCT action FROM messages ORDER BY 1")]
            if action not in known:
                raise ToolError(short(f"unknown action; known: {', '.join(known)}", 500))
            clauses.append("action = ?")
            params.append(action)
        if text is not None:
            if not 1 <= len(text) <= 100:
                raise ToolError("text must be 1 to 100 characters")
            clauses.append("instr(payload, ?) > 0")
            params.append(text)
        if min_delay_s is not None:
            clauses.append(f"{delay} >= ?")
            params.append(min_delay_s)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        stats = self.db.rows(
            f"SELECT MAX(d), MAX(gap) FROM (SELECT {delay} AS d, (julianday(ts) - julianday(LAG(ts) OVER "
            f"(PARTITION BY station_id ORDER BY julianday(ts)))) * 86400 AS gap FROM messages{where})", params)[0]
        header = [f"largest delay from ts to receipt {num(stats[0])}s; longest time between consecutive matches "
                  f"on one station {num(stats[1])}s",
                  "id station ts delay_s direction action payload (give message_id for a whole payload)"]
        return self._paged(
            header, "messages", f"*, {delay} AS delay", clauses, params, "julianday(ts), id", offset, limit,
            lambda r: f"{r['id']} {r['station_id']} {r['ts']} {num(r['delay'])} {r['direction']} {r['action']} "
                      f"{short(r['payload'], 150)}",
        )

    def submit_diagnosis(self, cause: str, confidence: float, evidence_message_ids: list[int], reasoning: str) -> str:
        allowed = (*self.labels, INSUFFICIENT)
        if cause not in allowed:
            raise ToolError(f"unknown cause; use one of: {', '.join(allowed)}")
        if not 0.0 <= confidence <= 1.0:
            raise ToolError("confidence must be between 0 and 1")
        if len(evidence_message_ids) > 50:
            raise ToolError("cite at most 50 message ids")
        if not 1 <= len(reasoning.strip()) <= 4000:
            raise ToolError("reasoning must be 1 to 4000 characters")
        ids = list(dict.fromkeys(evidence_message_ids))
        if ids:
            if any(not 0 <= i < 2**62 for i in ids):
                raise ToolError("unknown message ids: ids are positive integers from the other tools")
            marks = ",".join("?" * len(ids))
            found = {r[0] for r in self.db.rows(f"SELECT id FROM messages WHERE id IN ({marks})", ids)}
            missing = [i for i in ids if i not in found]
            if missing:
                raise ToolError(f"unknown message ids: {', '.join(map(str, missing[:10]))}; nothing was submitted")
        record = {"cause": cause, "confidence": confidence, "evidence_message_ids": ids,
                  "reasoning": reasoning.strip(), "peers_compared": sorted(self.peers_compared)}
        with self._lock:
            try:
                with self.out.open("x", encoding="utf-8") as handle:
                    handle.write(json.dumps(record))
            except FileExistsError:
                raise ToolError("a diagnosis was already submitted; only one is accepted") from None
            except OSError:
                raise ToolError("the diagnosis could not be saved") from None
        return "Diagnosis recorded. No further submissions are accepted."
