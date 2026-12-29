"""Faults added to the minute readings of the EPFL station, and rules made for that station. Plan: docs/STATION_PLAN.md.

    uv run python -m cfi.real.station              practice weeks, 2022 only

What each fault does comes from published sources, listed in the plan. How strong it is and when it starts is our choice, drawn at random.
The rules know the exact shape of every fault, so they are a hard opponent.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Callable, Iterable

import numpy as np

from cfi.real.epfl import MODULES, RATED_KW, YEARS, Minute, by_week, held_ratios, load, lose_module, short_minutes
from cfi.real.sources import RAW
from cfi.sim.physics import share

FAULTS = ("power_module_lost", "cable_overheating", "cabinet_overheating", "sessions_cut_short")
HOURS = (12, 19)  # the cabinet's hot part of the day; worst in the middle
OTHERS = ("outlet_limited", "sharing_stuck", "dropouts")  # practice examples of faults that no rule was written for; all count as other_fault
TRUST = 1.2  # best mean of known and unforeseen faults named right in practice, out of 1 to 3
FLOOR_SHORT, FLOOR_CUTS = 20, 5  # a fault that changes less than this in the week makes no case


@dataclass(frozen=True)
class Habits:
    """How the real station behaves, from 2022, so that an added fault does not look tidier than real power."""
    held: list[float]  # power over the limit, in minutes when the full rating was the limit
    starts: list[tuple[float, float]]  # first and second minute of a session, as a share of its fifth

    @property
    def middle(self) -> float:
        return float(np.median(self.held))

    def wobble(self, rng: random.Random) -> float:
        """Around 1. A little is added, so that few values do not repeat."""
        return rng.choice(self.held) / self.middle * rng.uniform(0.995, 1.005)


def habits(minutes: list[Minute]) -> Habits:
    long = [s for s in groups(minutes, "session").values() if len(s) >= 10 and s[4].kw > 20]
    return Habits(held_ratios(minutes), [(min(1.0, s[0].kw / s[4].kw), min(1.0, s[1].kw / s[4].kw)) for s in long])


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


def cut_short(minutes: list[Minute], p: dict[str, Any], habit: Habits, rng: random.Random) -> list[Minute]:
    """The session ends by itself; two to four minutes later the same car starts a new one."""
    out: list[Minute] = []
    for name, mine in groups(minutes, "session").items():
        if mine[0].plug != p["plug"] or mine[0].at < p["onset"] or len(mine) < 14 or rng.random() > p["chance"]:
            out += mine
            continue
        at, gap = rng.randint(4, len(mine) - 9), rng.randint(2, 4)
        again = [replace(m, session=f"{name}-again") for m in mine[at + gap:]]
        for i, part in enumerate(rng.choice(habit.starts)):  # it starts up like any other session
            again[i] = replace(again[i], kw=again[i].kw * part)
        out += mine[:at] + again
    return out


def charge(before: list[Minute], after: list[Minute]) -> list[Minute]:
    """Less energy fills the battery less: every rise in the state of charge shrinks with the energy of that minute. Until a session has
    lost energy its recorded values stay. After that, a minute recorded as a whole number stays one."""
    out, now = [], {(m.at, m.plug): m for m in after}
    for mine in groups(before, "session").values():
        soc, last, lost = mine[0].soc, mine[0].soc, False
        for m in mine:
            new = now.get((m.at, m.plug))
            part = 0.0 if new is None else min(1.0, new.kw / m.kw) if m.kw > 0 else 1.0
            lost |= part < 1
            soc += (m.soc - last) * part
            last = m.soc
            if new is not None:
                out.append(replace(new, soc=m.soc if not lost else float(round(soc)) if abs(m.soc - round(m.soc)) < 0.05 else soc))
    assert len(out) == len(after)
    return sorted(out, key=lambda m: (m.at, m.plug))


def hold(minutes: list[Minute], limit: Callable[[datetime], float | None], habit: Habits, rng: random.Random) -> list[Minute]:
    """Keep the station below a limit, shared between its plugs. Each plug wobbles by itself, as the real ones do."""
    out = list(minutes)
    for at, rows in groups_at(minutes).items():
        most = limit(at)
        if most is None:
            continue
        had = [minutes[i].kw for i in rows]
        for i, a, b in zip(rows, had, share(had, most * habit.middle)):
            if b < a:
                out[i] = replace(out[i], kw=min(a, b * habit.wobble(rng)))
    return out


def add(cause: str, minutes: list[Minute], p: dict[str, Any], habit: Habits, rng: random.Random) -> list[Minute]:
    out, late = list(minutes), lambda at: at >= p["onset"]
    wobble = lambda: habit.wobble(rng)
    if cause == "power_module_lost":
        out = hold(minutes, lambda at: RATED_KW * (MODULES - 1) / MODULES if late(at) else None, habit, rng)
    elif cause == "cabinet_overheating":
        out = hold(minutes, lambda at: RATED_KW * (1 - (1 - p["left"]) * heat(at)) if late(at) and heat(at) else None, habit, rng)
    elif cause == "sessions_cut_short":
        out = cut_short(minutes, p, habit, rng)
    elif cause == "cable_overheating":
        for i, held in cable(minutes, p).items():
            out[i] = replace(out[i], kw=min(out[i].kw, held * wobble()))
    elif cause == "outlet_limited":
        out = [replace(m, kw=min(m.kw, p["kw"] * wobble())) if m.plug == p["plug"] and late(m.at) else m for m in minutes]
    elif cause == "dropouts":
        out = [replace(m, kw=0.0) if late(m.at) and rng.random() < p["chance"] else m for m in minutes]
    else:  # sharing_stuck: what the second car leaves is not given back to the first
        rows, shared = groups_at(minutes), set()
        for at in sorted(rows):
            shared |= {minutes[i].session for i in rows[at]} if len(rows[at]) == 2 and late(at) else set()
            for i in rows[at]:
                if minutes[i].session in shared:
                    out[i] = replace(out[i], kw=min(out[i].kw, RATED_KW / 2 * habit.middle * wobble()))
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


def case(cause: str, monday: datetime, minutes: list[Minute], habit: Habits, seed: str) -> tuple[list[Minute], dict[str, Any]] | None:
    """The week with the fault added, or None if it would change too little to be seen."""
    for attempt in range(20):
        rng = random.Random(f"{seed}/{monday:%F}/{cause}/{attempt}")
        p = draw(cause, monday, rng)
        new = add(cause, minutes, p, habit, rng)
        done = len(cuts(new)) - len(cuts(minutes)) if cause == "sessions_cut_short" else short_minutes(minutes, new)
        if done >= (FLOOR_CUTS if cause == "sessions_cut_short" else FLOOR_SHORT):
            return new, p | {"changed": done, "attempt": attempt}
    return None


# --- rules made for this station -------------------------------------------------------------------------------------------------

class Station:
    """Explains a week by each fault in turn and takes the one that fits clearly better than "nothing is wrong".
    Uses what the agent can see: delivered and requested power, charge, plug and time. Not the station's own set point."""

    def __init__(self, healthy: list[list[Minute]] = (), usual: float = 1.0):
        self.usual, self.trust = usual, TRUST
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

    def explain(self, week: list[Minute]) -> tuple[dict[str, float], dict[str, np.ndarray]]:
        """For each explanation: the mean miss as a share of the power that was meant, and the power it expects.
        Large single misses count at most a half."""
        e, ok, kw = self.meant(week), self.steady(week), np.array([m.kw for m in week])
        ok &= e > 20
        at = np.array([(m.at - week[0].at).total_seconds() / 86400 for m in week])
        plug, hot = np.array([m.plug for m in week]), np.array([heat(m.at) for m in week])
        miss = lambda guess: np.where(ok, np.minimum(np.abs(kw - guess) / e.clip(1), 0.5), 0) / ok.sum()
        plain, found = miss(e), {"no_fault": (float(miss(e).sum()), e)}

        def offer(name: str, guess: np.ndarray, on: np.ndarray | bool = True) -> None:
            """Try every quarter of a day as the start."""
            new = np.where(on, miss(guess), plain)
            for t in np.arange(0, 5, 0.25):
                total = float(np.where(at >= t, new, plain).sum())
                if name not in found or total < found[name][0]:
                    found[name] = total, np.where(on & (at >= t), guess, e)

        rows, asked = groups_at(week), [m.asked_kw for m in week]
        def capped(limit: np.ndarray) -> np.ndarray:
            g = e.copy()
            for mine in rows.values():
                g[mine] = np.minimum(e[mine], np.array(share([asked[i] for i in mine], float(limit[mine[0]]))) * self.usual)
            return g

        for n in (MODULES - 1, MODULES - 2):
            offer("power_module_lost", capped(np.full(len(week), RATED_KW * n / MODULES)))
        for left in (0.35, 0.45, 0.55, 0.65):
            offer("cabinet_overheating", capped(RATED_KW * (1 - (1 - left) * hot)))
        base = [replace(m, kw=float(v)) for m, v in zip(week, e)]
        for p in (1, 2):
            for above in (50, 62, 75):
                for after in (4, 7, 10):
                    where = cable(base, {"plug": p, "above_kw": above, "after_min": after, "left": 1.0, "onset": week[0].at})
                    for left in (0.5, 0.62, 0.75):
                        g = e.copy()
                        for i, v in where.items():
                            g[i] = min(g[i], v * left)
                        offer("cable_overheating", g, plug == p)
        return {k: v[0] for k, v in found.items()}, {k: v[1] for k, v in found.items()}

    def parts(self, week: list[Minute], guess: np.ndarray | None = None) -> dict[str, float]:
        """The same mean miss in parts of the week. A fault nobody described may show in one part only."""
        e, ok, kw = self.meant(week), self.steady(week), np.array([m.kw for m in week])
        ok &= e > 20
        plain = np.minimum(np.abs(kw - (e if guess is None else guess)) / e.clip(1), 0.5)
        busy = np.zeros(len(week), bool)
        for rows in groups_at(week).values():
            busy[rows] = len(rows) == 2
        plug, day = np.array([m.plug for m in week]), np.array([m.at.date().toordinal() for m in week])
        hot = np.array([heat(m.at) > 0 for m in week])
        cut = {"all": ok, "plug 1": ok & (plug == 1), "plug 2": ok & (plug == 2), "shared": ok & busy, "alone": ok & ~busy,
               "high": ok & (e > 90), "low": ok & (e <= 90), "hot hours": ok & hot, "other hours": ok & ~hot}
        out = {k: float(plain[on].mean()) for k, on in cut.items() if on.sum() >= 60}
        days = [float(plain[ok & (day == d)].mean()) for d in set(day) if (ok & (day == d)).sum() >= 60]
        return out | {"worst day": max(days, default=0.0), "near zero": float((kw[ok] < 0.2 * e[ok]).mean())}

    def look(self, week: list[Minute]) -> dict[str, Any]:
        """Everything the decision needs."""
        fits, guess = self.explain(week)
        return {"fits": fits, "best": min(fits, key=fits.get), "parts": self.parts(week), "left": {c: self.parts(week, guess[c]) for c in FAULTS[:3]}, "cuts": max(Counter(cuts(week)).values(), default=0)}

    def fit(self, healthy: list[dict[str, Any]], known: list[tuple[str, dict[str, Any]]] = ()) -> "Station":
        """Limits sit a tenth beyond the worst healthy practice week. A named fault may leave no more unexplained, in any
        part of the week, than `trust` times the worst practice case of that fault."""
        self.need = 1.1 * max(v["fits"]["no_fault"] - v["fits"][v["best"]] for v in healthy)
        self.odd = {k: 1.1 * max(v["parts"].get(k, 0.0) for v in healthy) for k in {k for v in healthy for k in v["parts"]}}
        self.min_cuts = max(3, 1 + max(v["cuts"] for v in healthy))
        kinds = {c: [v for cause, v in known if cause == c] for c in FAULTS[:3]}
        self.rest = {c: {k: self.trust * max(v["left"][c].get(k, 0.0) for v in vs) for k in vs[0]["left"][c]} for c, vs in kinds.items() if vs}
        return self

    def decide(self, seen: dict[str, Any]) -> str:
        if seen["cuts"] >= self.min_cuts:
            return "sessions_cut_short"
        fits, best = seen["fits"], seen["best"]
        if fits["no_fault"] - fits[best] > self.need:
            rest = self.rest.get(best, {})
            return "other_fault" if any(v > rest.get(k, 1.0) for k, v in seen["left"][best].items()) else best
        return "other_fault" if any(v > self.odd.get(k, 1.0) for k, v in seen["parts"].items()) else "no_fault"


def _job(item: tuple[str, str, datetime, list[Minute], Habits, float]) -> tuple[str, datetime, dict[str, Any] | None]:
    cause, seed, monday, week, habit, usual = item
    made = (week, {}) if cause == "no_fault" else case(cause, monday, week, habit, seed)
    return cause, monday, Station(usual=usual).look(made[0]) if made else None


def look_back(rules: Station, habit: Habits, everything: list[Minute]) -> None:
    """The 31 EPFL cases of the first test again. They were scored before, so this corrects a comparison and tests nothing."""
    base, counts = by_week(everything, YEARS["test"]), Counter()
    for line in (RAW / "truth" / "epfl-test.jsonl").read_text(encoding="utf-8").splitlines():
        truth = json.loads(line)
        monday = date.fromisoformat(truth["monday"])
        week = base[monday]
        if truth["cause"] != "no_fault":  # exactly as `epfl.build` made it
            week = lose_module(week, datetime.combine(monday, datetime.min.time()) + timedelta(days=1), habit.held, random.Random(f"wobble/{monday}"))
        seen = rules.look(week)
        only = "power_module_lost" if seen["fits"]["no_fault"] - seen["fits"]["power_module_lost"] > rules.need else "no_fault"
        counts[truth["cause"], "with the labels of that test", only] += 1
        counts[truth["cause"], "with all six labels", rules.decide(seen)] += 1
    for (cause, how, answer), n in sorted(counts.items()):
        print(f"{how}: {cause} -> {answer}: {n}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.station", description="Practice weeks, 2022 only.")
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--look-back", action="store_true", help="then judge the 31 cases of the first test, from 2023")
    parser.add_argument("--seed", default="practice")
    parser.add_argument("--trust", type=float, nargs="+", default=[TRUST], help="see `Station.fit`")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    everything = [m for m in load() if m.at.year == YEARS["dev"]]
    habit, base = habits(everything), {datetime.combine(k, datetime.min.time()): v for k, v in by_week(everything, YEARS["dev"]).items()}
    usual = {k: Station([w for o, w in base.items() if o != k]).usual for k in base}
    todo = [("no_fault", "", k, w, habit, usual[k]) for k, w in base.items()]
    todo += [(c, f"{args.seed}-{s}", k, w, habit, usual[k]) for c in FAULTS + OTHERS for k, w in base.items() for s in range(args.seeds)]
    with ProcessPoolExecutor(args.jobs) as pool:
        seen = list(pool.map(_job, todo, chunksize=4))
    for trust in args.trust:
        counts: Counter = Counter()
        for monday in base:  # each week is judged by limits that never saw it
            others = [(c, v) for c, k, v in seen if k != monday and v]
            rules = Station()
            rules.trust = trust
            rules.fit([v for c, v in others if c == "no_fault"], [(c, v) for c, v in others if c in FAULTS])
            counts.update((c, rules.decide(v) if v else "no case") for c, k, v in seen if k == monday)
        right = lambda causes, want: (sum(counts[c, want or c] for c in causes), sum(n for (c, a), n in counts.items() if c in causes and a != "no case"))
        print(f"trust {trust}: known", right(FAULTS, None), "unforeseen", right(OTHERS, "other_fault"), "healthy", right(("no_fault",), None))
    for cause in ("no_fault", *FAULTS, *OTHERS):
        print(cause, {a: n for (c, a), n in sorted(counts.items()) if c == cause})
    if args.look_back:
        rules = Station(list(base.values()))
        rules.fit([v for c, _, v in seen if c == "no_fault"], [(c, v) for c, _, v in seen if v and c in FAULTS])
        look_back(rules, habit, load())


if __name__ == "__main__":
    main()
