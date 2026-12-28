"""Run directory layout shared by the baselines, the runner and the scorer."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]


def case_paths(cases_dir: Path, limit: int | None = None) -> list[Path]:
    paths = sorted(Path(cases_dir).glob("*.db"))
    if not paths:
        raise SystemExit(f"no case databases in {cases_dir}")
    return paths if limit is None else paths[:limit]


def write_json(path: Path, data: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
