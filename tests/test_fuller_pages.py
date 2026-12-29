from collections import Counter

import pytest

pytest.importorskip("numpy")
from cfi.eval.common import write_json  # noqa: E402
from cfi.real import fuller_pages as fp  # noqa: E402


def test_the_mix_is_70_cases_and_the_kinds_take_turns():
    first = [ks[0] for n in range(14) for ks in fp.kinds_for(n).values()]
    n = Counter(first)
    assert len(first) == 70 and n["no_fault"] == 14 and all(n[k] == 14 for k in fp.MISSED) and all(n[k] == 7 for k in fp.OTHER_NEW)
    assert sorted(n[k] for k in fp.FAULTS) == [3, 3, 4, 4]


def run(tmp_path, monkeypatch, wrong):
    """`wrong` holds the pairs of week and group in which the AI errs. The rules are always right."""
    monkeypatch.setattr(fp, "ROOT", tmp_path)
    cases = []
    for n in range(14):
        for g, (kind, *_) in fp.kinds_for(n).items():
            cause = kind if kind in (*fp.FAULTS, "no_fault") else "other_fault"
            cid = f"{n}-{g}"
            cases.append({"id": cid, "monday": str(n), "kind": kind, "group": g.split(" ")[0] if "missed" in g else g, "cause": cause, "rule": cause, "old_rule": cause, "page": ""})
            (tmp_path / "answers" / cid).mkdir(parents=True, exist_ok=True)
            write_json(tmp_path / "answers" / cid / "result.json", {"status": "ok", "spent_usd": 0.01})
            write_json(tmp_path / "answers" / cid / "diagnosis.json", {"cause": "nonsense" if (n, g) in wrong else cause})
    return cases


@pytest.mark.parametrize("group, errors", [("healthy", 2), ("missed 1", 4), ("missed 2", 4), ("known", 2)])
def test_each_condition_fails_one_error_past_its_limit(tmp_path, monkeypatch, group, errors):
    cases = run(tmp_path, monkeypatch, {(n, group) for n in range(errors)})
    assert fp.score(cases)["holds"]
    cases = run(tmp_path, monkeypatch, {(n, group) for n in range(errors + 1)})
    report = fp.score(cases)
    assert not report["holds"] and sum(report["conditions"].values()) == 2


def test_nothing_is_scored_before_every_page_was_asked(tmp_path, monkeypatch):
    cases = run(tmp_path, monkeypatch, set())
    (tmp_path / "answers" / cases[0]["id"] / "result.json").unlink()
    with pytest.raises(SystemExit, match="1 pages"):
        fp.score(cases)
