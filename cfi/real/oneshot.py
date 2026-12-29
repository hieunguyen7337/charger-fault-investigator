"""Asks a language model once, with the whole case as text and no tools. Every model gets the same words.

    python -m cfi.real.oneshot --split dev --who sonnet --limit 6
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from cfi.eval.common import REPO, read_json, write_json
from cfi.eval.run_agent import agent_env
from cfi.eval.score import INSUFFICIENT, load_truth
from cfi.real.casefile import case_id
from cfi.real.features import shape
from cfi.real.sources import read
from cfi.real.suite import _END, _START, PROMPTS, run_dir, truth_path
from cfi.real.weeks import LABELS, Week, weeks

SETS = ("jeju", "jiaxing")
ATTEMPTS = 3  # only for status "error"; a wrong or unreadable answer is never asked again
CLAUDE = ["claude", "-p", "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
          "--no-session-persistence", "--max-turns", "1", "--output-format", "json", "--model"]
GEMINI = ["agy", "--output-format", "json", "--no-server", "--sandbox", "--disable-slash-commands", "--print-timeout", "300s",
          "--model"]
WHO = {
    "haiku": [*CLAUDE, "claude-haiku-5-5"], "sonnet": [*CLAUDE, "claude-sonnet-5-6"], "opus": [*CLAUDE, "claude-opus-5-6"],
    "gemini-neon": [*GEMINI, "gemini-4-neon-high"], "gemini-helium": [*GEMINI, "gemini-helium-high"],
}
COLUMNS = ("sessions", "dead", "empty", "under_1_min", "retries", "streak", "dead_days", "kwh", "minutes", "kw")

# Figures from both dev periods together (`shape` on 6,042 labelled weeks), so a model need not guess them.
KNOWN = """What earlier weeks of such chargers looked like, with the operator's reasons known:
- charger_fault weeks: the middle half had a dead share of 0.14 to 0.47, and one in ten was under 0.08.
- no_fault weeks: half had no dead session at all, and nine in ten had a dead share of 0.10 or less.
- About 3 in 10 sessions ended by a charger fault were not dead: they had already delivered energy. So the dead share is
  usually lower than the share of sessions ended by a fault. Do not wait for one dead session in five."""


def text(week: Week, score: float | None = None, informed: bool = False) -> str:
    body = PROMPTS["sessions"].replace(_START, "").replace(_END, "").strip()
    lines = [
        "You are investigating one EV fast charger after a complaint. Below is one week of recorded data from it and five",
        "others for comparison. Answer from this text alone. Do not use any tool and do not look at any file.", "", body,
        f"{INSUFFICIENT} is only for when no label is more likely than another.", "",
        "dead: share of sessions under 1 kWh or 3 minutes. empty: under 0.1 kWh. retries: share of sessions that were dead and",
        "followed by another within 10 minutes. streak: most dead sessions in a row. dead_days: share of days with one.",
        "kwh, minutes, kw: medians.", "", "charger " + " ".join(COLUMNS)]
    for name, records in (("THIS", week.records), *((f"other{i}", p) for i, p in enumerate(week.peers, 1))):
        s = shape(records)
        lines.append(f"{name} " + " ".join(f"{s[c]:.2f}" for c in COLUMNS))
    lines += ["", "Every session of THIS charger: day and start, minutes, kWh"]
    lines += [f"{r.start:%a %H:%M} {r.minutes:.1f} {r.kwh:.2f}" for r in week.records]
    if informed:
        lines += ["", KNOWN]
    if score is not None:
        lines += ["", f"A model trained on earlier weeks of real chargers puts the chance of charger_fault at {score:.2f}, where 0.5",
                  "means undecided. It can be wrong. Weigh it with what you see."]
    return "\n".join([*lines, "", 'Reply with one JSON object and nothing else: {"cause": "<label>", "confidence": <0 to 1>, '
                                  '"reasoning": "<two sentences>"}'])


def parse(reply: str) -> dict[str, Any] | None:
    for found in reversed(re.findall(r"\{[^{}]*\}", reply, re.S)):
        try:
            value = json.loads(found)
        except ValueError:
            continue
        if value.get("cause") in (*LABELS, INSUFFICIENT):
            return value
    return None


def ask(command: list[str], prompt: str, out: Path, timeout: float = 360, read: Callable[[str], dict[str, Any] | None] = parse) -> str:
    out.mkdir(parents=True, exist_ok=True)
    before = read_json(out / "result.json") or {}
    attempts = (before.get("attempts") or 0) + 1
    work = Path(tempfile.mkdtemp(prefix="cfi-one-"))
    gemini = command[0] == "agy"
    argv = [shutil.which(command[0]) or command[0], *command[1:], *(["-p", prompt] if gemini else [])]
    began, reply, usage, turns = time.monotonic(), "", {}, None
    try:
        # agy signs in through the desktop session, so it keeps the normal environment; claude gets the short list.
        done = subprocess.run(argv, input=None if gemini else prompt, stdin=subprocess.DEVNULL if gemini else None, cwd=work,
                              env=None if gemini else agent_env(), capture_output=True, text=True, timeout=timeout)
        raw = json.loads(done.stdout)
        reply, usage, turns = raw.get("response") or raw.get("result") or "", raw.get("usage") or {}, raw.get("num_turns")
        cost, failed = raw.get("total_cost_usd"), bool(raw.get("is_error")) or raw.get("status", "SUCCESS") != "SUCCESS"
        status = "error" if failed else "ok"
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        cost, status, reply = None, "error", f"{type(exc).__name__}"
    finally:
        shutil.rmtree(work, ignore_errors=True)
    answer = read(reply) if status == "ok" else None
    if status == "ok" and answer is None:
        status = "no_answer"
    if answer:
        write_json(out / "diagnosis.json", answer)
    write_json(out / "result.json", {"status": status, "attempts": attempts, "turns": turns, "cost_usd": cost,
                                     "spent_usd": (before.get("spent_usd") or 0) + (cost or 0), "usage": usage,
                                     "wall_s": round(time.monotonic() - began, 1), "reply": reply[:3000]})
    return status


def chosen_weeks(name: str, split: str) -> dict[str, Week]:
    """The cases of the split, rebuilt from the records."""
    wanted = {t["case_id"] for t in load_truth(truth_path(name, split))}
    return {cid: w for w in weeks(name, read(name, split)) if w.label and (cid := case_id(w)) in wanted}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.oneshot")
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--who", choices=WHO, required=True)
    parser.add_argument("--with-score", action="store_true", help="add the trained model's score from runs/real-ml-<split>.json")
    parser.add_argument("--informed", action="store_true", help="add what the dev periods looked like")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    who = args.who + ("-informed" if args.informed else "") + ("-ml" if args.with_score else "")
    todo = []
    given = read_json(REPO / "runs" / f"real-ml-{args.split}.json") if args.with_score else {}
    for name in SETS:
        root = run_dir(who, name, args.split)
        for cid, week in sorted(chosen_weeks(name, args.split).items())[:args.limit]:
            before = read_json(root / cid / "result.json")
            if before is None or before["status"] == "error" and before.get("attempts", 1) < ATTEMPTS:
                todo.append((root / cid, text(week, given[cid]["boosting-history"] if args.with_score else None, args.informed)))
    with ThreadPoolExecutor(args.jobs) as pool:
        got = list(pool.map(lambda t: ask(WHO[args.who], t[1], t[0]), todo))
    print(who, args.split, {s: got.count(s) for s in sorted(set(got))})


if __name__ == "__main__":
    main()
