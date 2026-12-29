"""Faults added to the minute readings of the EPFL station, and rules made for that station. Plan: docs/STATION_PLAN.md.

    uv run python -m cfi.real.station              practice weeks, 2022 only

What each fault does comes from published sources, listed in the plan. How strong it is and when it starts is our choice, drawn at random.
The rules know the exact shape of every fault, so they are a hard opponent.
"""
from __future__ import annotations

import argparse
import random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, Iterable

import numpy as np

from cfi.real.epfl import MODULES, RATED_KW, YEARS, Minute, by_week, held_ratios, load, lose_module, short_minutes
from cfi.sim.physics import share

FAULTS = ("power_module_lost", "cable_overheating", "cabinet_overheating", "sessions_cut_short")
HOURS = (12, 19)  # the cabinet's hot part of the day; worst in the middle
OTHERS = ("outlet_limited", "sharing_stuck", "dropouts")  # practice examples of faults that no rule was written for; all count as other_fault
FLOOR_SHORT, FLOOR_CUTS = 20, 5  # a fault that changes less than this in the week makes no case


def lift(a: float, b: float, rng: random.Random) -> float:
    return a + (b - a) * rng.random()


def heat(at: datetime) -> float:
    """0 outside the hot hours, 1 at their middle."""
    x = (at.hour + at.minute / 60 - HOURS[0]) / (HOURS[1] - HOURS[0])
    return max(0.0, 1 - abs(2 * x - 1))


def draw(cause: str, monday: datetime, rng: random.Random) -> dict[str, Any]:
    p: dict[str, Any] = {"onset": monday + timedelta(minutes=round(lift(0.5, 3.0, rng) * 1440))}
    if cause == "cable_overheating":
        p |= {"plug": rng.choice((1, 2)), "above_kw": lift(50, 75, rng), "after_min": rng.randint(4, 10), "left": lift(0.5, 0.75, rng)}
    elif cause == "cabinet_overheating":
        p |= {"left": lift(0.4, 0.65, rng)}
    elif cause == "outlet_limited":
        p |= {"plug": rng.choice((1, 2)), "kw": lift(45, 70, rng)}
    elif cause == "dropouts":
        p |= {"chance": lift(0.03, 0.08, rng)}
    elif cause == "sessions_cut_short":
        p |= {"plug": rng.choice((1, 2)), "chance": lift(0.3, 0.6, rng)}
    return p


def groups(minutes: Iterable[Minute], key: str) -> dict[Any, list[Minute]]:
    out: dict[Any, list[Minute]] = defaultdict(list)
    for m in minutes:
        out[getattr(m, key)].append(m)
    return out


def cable(minutes: list[Minute], p: dict[str, Any]) -> dict[int, float]:
    """Row -> the power the outlet is held to: once it has run hot for some minutes, a share of what it gave then, until the car leaves."""
    out: dict[int, float] = {}
    rows: dict[str, list[int]] = defaultdict(list)
    for i, m in enumerate(minutes):
        if m.plug == p["plug"] and m.at >= p["onset"]:
            rows[m.session].append(i)
    for mine in rows.values():
        hot, held = 0, None
        for i in mine:
            if held is not None:
                out[i] = held
            else:
                hot = hot + 1 if minutes[i].kw > p["above_kw"] else 0
                if hot >= p["after_min"]:
                    held = minutes[i].kw * p["left"]
    return out


def cut_short(minutes: list[Minute], p: dict[str, Any], rng: random.Random) -> list[Minute]:
    """The session ends by itself; two to four minutes later the same car starts a new one."""
    out: list[Minute] = []
    for name, mine in groups(minutes, "session").items():
        if mine[0].plug != p["plug"] or mine[0].at < p["onset"] or len(mine) < 14 or rng.random() > p["chance"]:
            out += mine
            continue
        at, gap = rng.randint(4, len(mine) - 9), rng.randint(2, 4)
        out += mine[:at] + [replace(m, session=f"{name}-again") for m in mine[at + gap:]]
    return out


def charge(before: list[Minute], after: list[Minute]) -> list[Minute]:
    """Less energy fills the battery less: every rise in the state of charge shrinks with the energy of that minute."""
    old, out = {(m.at, m.plug): m for m in before}, []
    now = {(m.at, m.plug): m for m in after}
    for mine in groups(before, "session").values():
        soc, last = mine[0].soc, mine[0].soc
        for m in mine:
            new = now.get((m.at, m.plug))
            part = 0.0 if new is None else min(1.0, new.kw / m.kw) if m.kw > 0 else 1.0
            soc += (m.soc - last) * part
            last = m.soc
            if new is not None:
                out.append(replace(new, soc=float(round(soc))))
    assert len(out) == len(after) and len(old) == len(before)
    return sorted(out, key=lambda m: (m.at, m.plug))


def add(cause: str, minutes: list[Minute], p: dict[str, Any], ratios: list[float], rng: random.Random) -> list[Minute]:
    if cause == "power_module_lost":
        return charge(minutes, lose_module(minutes, p["onset"], ratios, rng))
    if cause == "sessions_cut_short":
        return charge(minutes, cut_short(minutes, p, rng))
    out = list(minutes)
    if cause == "outlet_limited":
        out = [replace(m, kw=min(m.kw, p["kw"] * rng.choice(ratios))) if m.plug == p["plug"] and m.at >= p["onset"] else m for m in minutes]
    elif cause == "dropouts":
        out = [replace(m, kw=0.0) if m.at >= p["onset"] and rng.random() < p["chance"] else m for m in minutes]
    elif cause == "sharing_stuck":  # what the second car leaves is not given back to the first
        rows, shared = groups_at(minutes), set()
        for at in sorted(rows):
            shared |= {minutes[i].session for i in rows[at]} if len(rows[at]) == 2 and at >= p["onset"] else set()
            for i in rows[at]:
                if minutes[i].session in shared:
                    out[i] = replace(out[i], kw=min(out[i].kw, RATED_KW / 2 * rng.choice(ratios)))
    elif cause == "cable_overheating":
        for i, held in cable(minutes, p).items():
            out[i] = replace(out[i], kw=min(out[i].kw, held * rng.choice(ratios)))
    else:
        for at, rows in groups_at(minutes).items():
            if at >= p["onset"] and heat(at):
                limit = RATED_KW * (1 - (1 - p["left"]) * heat(at)) * rng.choice(ratios)
                for i, kw in zip(rows, share([minutes[i].kw for i in rows], limit)):
                    out[i] = replace(out[i], kw=kw)
    return charge(minutes, out)


def groups_at(minutes: list[Minute]) -> dict[datetime, list[int]]:
    out: dict[datetime, list[int]] = defaultdict(list)
    for i, m in enumerate(minutes):
        out[m.at].append(i)
    return out


def cuts(minutes: list[Minute]) -> list[int]:
    """Plugs on which a car ended and a car with the same charge started again within five minutes."""
    out, last = [], {}
    for mine in sorted(groups(minutes, "session").values(), key=lambda s: s[0].at):
        old = last.get(mine[0].plug)
        if old and mine[0].at - old.at <= timedelta(minutes=5) and abs(mine[0].soc - old.soc) <= 2:
            out.append(mine[0].plug)
        last[mine[0].plug] = mine[-1]
    return out


def case(cause: str, monday: datetime, minutes: list[Minute], ratios: list[float], seed: str) -> tuple[list[Minute], dict[str, Any]] | None:
    """The week with the fault added, or None if it would change too little to be seen."""
    for attempt in range(20):
        rng = random.Random(f"{seed}/{monday:%F}/{cause}/{attempt}")
        p = draw(cause, monday, rng)
        new = add(cause, minutes, p, ratios, rng)
        done = len(cuts(new)) - len(cuts(minutes)) if cause == "sessions_cut_short" else short_minutes(minutes, new)
        if done >= (FLOOR_CUTS if cause == "sessions_cut_short" else FLOOR_SHORT):
            return new, p | {"changed": done, "attempt": attempt}
    return None


# --- rules made for this station -------------------------------------------------------------------------------------------------

class Station:
    """Explains a week by each fault in turn and takes the one that fits clearly better than "nothing is wrong".
    Uses what the agent can see: delivered and requested power, charge, plug and time. Not the station's own set point."""

    def __init__(self, healthy: list[list[Minute]] = (), usual: float = 1.0):
        self.usual = usual
        parts = [m.kw / e for week in healthy for m, e, ok in zip(week, self.meant(week), self.steady(week)) if ok and e > 30]
        self.usual = float(np.median(parts)) if parts else usual
        self.need, self.odd, self.min_cuts, self.rest = 0.0, {}, FLOOR_CUTS, {}

    def meant(self, week: list[Minute], limit: float = RATED_KW) -> np.ndarray:
        out = np.zeros(len(week))
        for rows in groups_at(week).values():
            out[rows] = share([week[i].asked_kw for i in rows], limit)
        return out * self.usual

    @staticmethod
    def steady(week: list[Minute]) -> np.ndarray:
        """Not the first or last two minutes of a session, when power rises and falls by itself."""
        out, rows = np.zeros(len(week), bool), defaultdict(list)
        for i, m in enumerate(week):
            rows[m.session].append(i)
        for mine in rows.values():
            out[mine[2:-2]] = True
        return out

    def losses(self, week: list[Minute]) -> dict[str, float]:
        """Mean miss, as a share of the power that was meant, for each explanation. Large single misses count at most a half."""
        e, ok, kw = self.meant(week), self.steady(week), np.array([m.kw for m in week])
        ok &= e > 20
        at = np.array([(m.at - week[0].at).total_seconds() / 86400 for m in week])
        plug, hot = np.array([m.plug for m in week]), np.array([heat(m.at) for m in week])
        miss = lambda guess: np.minimum(np.abs(kw - guess) / e.clip(1), 0.5)
        plain = miss(e)
        out = {"no_fault": float(plain[ok].mean())}

        def best(guess: np.ndarray, on: np.ndarray | None = None) -> float:
            """Best onset for a guess, trying every quarter of a day."""
            new = np.where(ok if on is None else ok & on, miss(guess), np.where(ok, plain, 0))
            old = np.where(ok, plain, 0)
            return min(float((np.where(at >= t, new, old)).sum() / ok.sum()) for t in np.arange(0, 5, 0.25))

        rows = groups_at(week)
        def capped(limit: np.ndarray) -> np.ndarray:
            g = e.copy()
            for mine in rows.values():
                g[mine] = share(list(e[mine]), float(limit[mine[0]]))
            return g

        out["power_module_lost"] = min(best(capped(np.full(len(week), RATED_KW * n / MODULES))) for n in (MODULES - 1, MODULES - 2))
        out["cabinet_overheating"] = min(best(capped(RATED_KW * (1 - (1 - left) * hot))) for left in (0.35, 0.45, 0.55, 0.65))
        held = []
        for p in (1, 2):
            for above in (50, 62, 75):
                for after in (4, 7, 10):
                    base = [replace(m, kw=float(v)) for m, v in zip(week, e)]
                    where = cable(base, {"plug": p, "above_kw": above, "after_min": after, "left": 1.0, "onset": week[0].at})
                    for left in (0.5, 0.62, 0.75):
                        g = e.copy()
                        for i, v in where.items():
                            g[i] = min(g[i], v * left)
                        held.append(best(g, plug == p))
        out["cable_overheating"] = min(held)
        return out

    def parts(self, week: list[Minute]) -> dict[str, float]:
        """The same mean miss in parts of the week. A fault nobody described may show in one part only."""
        e, ok, kw = self.meant(week), self.steady(week), np.array([m.kw for m in week])
        ok &= e > 20
        plain = np.minimum(np.abs(kw - e) / e.clip(1), 0.5)
        busy = np.zeros(len(week), bool)
        for rows in groups_at(week).values():
            busy[rows] = len(rows) == 2
        plug, day = np.array([m.plug for m in week]), np.array([m.at.date().toordinal() for m in week])
        cut = {"all": ok, "plug 1": ok & (plug == 1), "plug 2": ok & (plug == 2), "shared": ok & busy, "alone": ok & ~busy,
               "high": ok & (e > 90), "low": ok & (e <= 90)}
        out = {k: float(plain[on].mean()) for k, on in cut.items() if on.sum() >= 60}
        days = [float(plain[ok & (day == d)].mean()) for d in set(day) if (ok & (day == d)).sum() >= 60]
        return out | {"worst day": max(days, default=0.0), "near zero": float((kw[ok] < 0.2 * e[ok]).mean())}

    def look(self, week: list[Minute]) -> dict[str, Any]:
        """Everything the decision needs."""
        fits = self.losses(week)
        return {"fits": fits, "best": min(fits, key=fits.get), "parts": self.parts(week), "cuts": max(Counter(cuts(week)).values(), default=0)}

    def fit(self, healthy: list[dict[str, Any]], known: list[tuple[str, dict[str, Any]]] = ()) -> "Station":
        """Limits sit a tenth beyond the worst healthy practice week. A named fault may leave no more unexplained than 95% of the
        practice cases of that fault do."""
        self.need = 1.1 * max(v["fits"]["no_fault"] - v["fits"][v["best"]] for v in healthy)
        self.odd = {k: 1.1 * max(v["parts"].get(k, 0.0) for v in healthy) for k in {k for v in healthy for k in v["parts"]}}
        self.min_cuts = max(3, 1 + max(v["cuts"] for v in healthy))
        self.rest = {c: float(np.quantile([v["fits"][c] for cause, v in known if cause == c], 0.95)) for c in {c for c, _ in known} & set(FAULTS[:3])}
        return self

    def decide(self, seen: dict[str, Any]) -> str:
        if seen["cuts"] >= self.min_cuts:
            return "sessions_cut_short"
        fits, best = seen["fits"], seen["best"]
        if fits["no_fault"] - fits[best] > self.need:
            return best if fits[best] <= self.rest.get(best, 1.0) else "other_fault"
        return "other_fault" if any(v > self.odd.get(k, 1.0) for k, v in seen["parts"].items()) else "no_fault"


def _job(item: tuple[str, str, datetime, list[Minute], list[float], float]) -> tuple[str, datetime, dict[str, Any] | None]:
    cause, seed, monday, week, ratios, usual = item
    made = (week, {}) if cause == "no_fault" else case(cause, monday, week, ratios, seed)
    return cause, monday, Station(usual=usual).look(made[0]) if made else None


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.station", description="Practice weeks, 2022 only.")
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    everything = [m for m in load() if m.at.year == YEARS["dev"]]
    ratios, base = held_ratios(everything), {datetime.combine(k, datetime.min.time()): v for k, v in by_week(everything, YEARS["dev"]).items()}
    usual = Station(list(base.values())).usual
    todo = [("no_fault", "", k, w, ratios, usual) for k, w in base.items()]
    todo += [(c, f"practice-{s}", k, w, ratios, usual) for c in FAULTS + OTHERS for k, w in base.items() for s in range(args.seeds)]
    with ProcessPoolExecutor(args.jobs) as pool:
        seen = list(pool.map(_job, todo, chunksize=4))
    counts: Counter = Counter()
    for monday in base:  # each week is judged by limits that never saw it
        others = [(c, v) for c, k, v in seen if k != monday and v]
        rules = Station(usual=usual).fit([v for c, v in others if c == "no_fault"], [(c, v) for c, v in others if c in FAULTS])
        counts.update((c, rules.decide(v) if v else "no case") for c, k, v in seen if k == monday)
    for cause in ("no_fault", *FAULTS, *OTHERS):
        print(cause, {a: n for (c, a), n in sorted(counts.items()) if c == cause})


if __name__ == "__main__":
    main()
