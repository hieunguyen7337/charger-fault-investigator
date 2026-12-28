"""For the person: shows what the AI wants to do to the charger, and allows or refuses it.

    python -m cfi.live.approve            list
    python -m cfi.live.approve --yes 3    allow proposal 3 once, for ten minutes
    python -m cfi.live.approve --no 3     refuse it
"""
from __future__ import annotations

import argparse
from pathlib import Path

from cfi.live.__main__ import STORE
from cfi.live.desk import Proposals


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.live.approve")
    parser.add_argument("--store", type=Path, default=STORE)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--yes", type=int)
    choice.add_argument("--no", type=int)
    args = parser.parse_args()
    proposals = Proposals(args.store)
    number = args.yes if args.yes is not None else args.no
    if number is not None:
        print("recorded" if proposals.decide(number, args.yes is not None) else f"proposal {number} is not waiting")
        return
    for r in proposals.waiting():
        print(f"{r['id']}  {r['charger']}  {r['action']}\n   {r['reason']}")
    if not proposals.waiting():
        print("nothing is waiting")


if __name__ == "__main__":
    main()
