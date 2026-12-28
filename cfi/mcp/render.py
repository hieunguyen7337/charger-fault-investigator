"""Keeps every answer under the size limit and says what was left out."""
from __future__ import annotations

from typing import Iterable

LIMIT_BYTES = 4096
BUDGET = 3700


def size(text: str) -> int:
    return len(text.encode("utf-8"))


def clip(text: str, limit: int = LIMIT_BYTES) -> str:
    if size(text) <= limit:
        return text
    note = " ...[cut: answer too long; narrow the query]"
    head = text.encode("utf-8")[: limit - len(note)].decode("utf-8", "ignore")
    return head + note


def short(value: object, width: int = 80) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= width else text[: width - 3] + "..."


def num(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.0f}" if abs(value) >= 100 else f"{value:.1f}"


def page(header: list[str], rows: Iterable[str], total: int, offset: int) -> str:
    """`rows` are the rows starting at `offset`, already limited to the page size."""
    out = list(header)
    used = size("\n".join(out))
    shown = 0
    for row in rows:
        row = clip(row, 600)
        if used + size(row) + 1 > BUDGET:
            break
        out.append(row)
        used += size(row) + 1
        shown += 1
    if total == 0:
        out.append("no matching rows")
    elif offset >= total:
        out.append(f"offset {offset} is past the end; {total} rows in all")
    else:
        end = offset + shown
        note = f"rows {offset + 1}-{end} of {total}"
        if end < total:
            note += f"; {total - end} more not shown, use offset={end}"
        out.append(note)
    return "\n".join(out)
