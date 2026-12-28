"""Read-only access to one case database."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MEASURES = (
    "power_kw", "power_requested_kw", "voltage_v", "current_a", "soc_pct",
    "module_temp_c", "connector_temp_c", "ambient_temp_c", "humidity_pct",
)


def parse_ts(text: str) -> datetime:
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def epoch(text: str) -> float:
    return parse_ts(text).timestamp()


def fmt_ts(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class CaseDB:
    def __init__(self, path: Path) -> None:
        path = Path(path).resolve()
        lowered = [part.lower() for part in path.parts]
        if any(a == "data" and b == "truth" for a, b in zip(lowered, lowered[1:])):
            raise ValueError("this path may not be opened")
        if not path.is_file():
            raise FileNotFoundError("case database not found")
        self.uri = path.as_uri() + "?mode=ro"

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.uri, uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    def rows(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[sqlite3.Row]:
        with closing(self.connect()) as conn:
            return conn.execute(sql, params).fetchall()

    def meta(self) -> dict[str, str]:
        return {r["key"]: r["value"] for r in self.rows("SELECT key, value FROM meta")}

    def stations(self) -> dict[str, sqlite3.Row]:
        return {r["station_id"]: r for r in self.rows("SELECT * FROM stations ORDER BY station_id")}

    def sessions(self) -> list[sqlite3.Row]:
        return self.rows("SELECT * FROM sessions ORDER BY julianday(start_ts), session_id")

    def window(self) -> tuple[float, float]:
        meta = self.meta()
        return epoch(meta["window_start"]), epoch(meta["window_end"])


class Busy:
    """How many other stations on the same site have a session in progress at a given time."""

    def __init__(self, stations: dict[str, sqlite3.Row], sessions: list[sqlite3.Row]) -> None:
        self.site = {sid: row["site_id"] for sid, row in stations.items()}
        self.spans: dict[str, list[tuple[float, float]]] = {sid: [] for sid in stations}
        for s in sessions:
            if s["start_ts"] and s["end_ts"]:
                self.spans.setdefault(s["station_id"], []).append((epoch(s["start_ts"]), epoch(s["end_ts"])))

    def count(self, station_id: str, at: float) -> int:
        return sum(
            1
            for other, site in self.site.items()
            if other != station_id and site == self.site.get(station_id)
            and any(a <= at < b for a, b in self.spans[other])
        )
