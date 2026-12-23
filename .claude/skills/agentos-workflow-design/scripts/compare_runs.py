#!/usr/bin/env python3
"""What the draft changes on real rows: two runs with the same inputs, one of the running
version and one of the draft, compared step by step (spec agentos-process-design-skill R-23).
Read-only: GET calls only.

    compare_runs.py --old run_… --new run_… --step s05_derive [--step …] [--key <column>]
                    [--show <column>] [--output <name>] [--work <dir>] [--profile ci]

Rows are paired by ``--key`` (a column that identifies a row), else by order when both runs
have as many rows. Prints counts and column names only, because rows may hold personal data.
``--show`` also prints how the values of ONE named column moved (``"" → "GH": 2``): name only
columns without personal data. ``--work`` saves the answer as ``runs-compare.json`` for the
plan page.

Exit 0 compared (``same`` says whether anything differs) · 4 bad input, API refused, no rows.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _stdio  # noqa: E402,F401  (UTF-8 output on Windows)
from _api import ApiError, call  # noqa: E402
from _rule_cases import same, step_rows  # noqa: E402

RUNS_COMPARE = "runs-compare.json"


def _keyed(rows: list[dict], key: str | None) -> dict:
    if key is None:
        return dict(enumerate(rows))
    if any(key not in r for r in rows):
        raise ValueError(f"không có cột {key} ở mọi dòng")
    nth: Counter = Counter()
    out = {}
    for r in rows:
        k = json.dumps(r[key], ensure_ascii=False)
        out[(k, nth[k])] = r
        nth[k] += 1
    return out


def compare(old: list[dict], new: list[dict], key: str | None, show: list[str]) -> dict:
    if key is None and len(old) != len(new):
        raise ValueError(f"số dòng khác nhau ({len(old)} và {len(new)}): cần --key để ghép dòng")
    a, b = _keyed(old, key), _keyed(new, key)
    both = [k for k in a if k in b]
    cols_a, cols_b = {c for r in old for c in r}, {c for r in new for c in r}
    if lost := [c for c in show if c not in cols_a | cols_b]:
        raise ValueError(f"không có cột {', '.join(lost)}")
    changed: Counter = Counter()
    moves: dict[str, Counter] = {c: Counter() for c in show}
    for k in both:
        for c in cols_a & cols_b:
            x, y = a[k].get(c), b[k].get(c)
            if same(x, y):
                continue
            changed[c] += 1
            if c in moves:
                moves[c][
                    f"{json.dumps(x, ensure_ascii=False)} → {json.dumps(y, ensure_ascii=False)}"
                ] += 1
    doc = {
        "rows_old": len(old),
        "rows_new": len(new),
        "only_old": len(a) - len(both),
        "only_new": len(b) - len(both),
        # a table without rows has no columns: nothing to say about columns then
        "columns_added": sorted(cols_b - cols_a) if old and new else [],
        "columns_removed": sorted(cols_a - cols_b) if old and new else [],
        "columns_changed": dict(sorted(changed.items())),
        "moves": {c: dict(m) for c, m in moves.items()},
    }
    doc["same"] = not any(
        doc[k]
        for k in ("only_old", "only_new", "columns_added", "columns_removed", "columns_changed")
    )
    return doc


def _inputs(run: dict) -> dict:
    return {k: v for k, v in (run.get("inputs") or {}).items() if not k.startswith("_")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--old", required=True, help="run of the running version")
    ap.add_argument("--new", required=True, help="run of the draft")
    ap.add_argument("--step", action="append", required=True)
    ap.add_argument("--key", help="column that identifies a row")
    ap.add_argument("--show", action="append", default=[], help="column without personal data")
    ap.add_argument("--output", help="output of the step (default: its longest table)")
    ap.add_argument("--work", type=Path)
    ap.add_argument("--profile")
    a = ap.parse_args(argv)
    try:
        old, new = (call("GET", f"/runs/{r}", profile=a.profile) for r in (a.old, a.new))
        if old.get("workflow_id") != new.get("workflow_id"):
            raise ValueError("hai lượt chạy của hai quy trình khác nhau")
        steps = {}
        for s in a.step:
            rows = [step_rows(r, s, a.output) for r in (old, new)]
            if None in rows:
                where = a.old if rows[0] is None else a.new
                raise ValueError(f"bước {s} không có bảng dòng ở lượt {where}")
            try:
                steps[s] = compare(rows[0], rows[1], a.key, a.show)
            except ValueError as exc:
                raise ValueError(f"bước {s}: {exc}") from exc
    except (ApiError, ValueError) as exc:
        print(f"compare_runs: {exc}", file=sys.stderr)
        return 4
    x, y = _inputs(old), _inputs(new)
    doc = {
        "old": {"run_id": a.old, "version_id": old.get("workflow_version_id")},
        "new": {"run_id": a.new, "version_id": new.get("workflow_version_id")},
        "inputs_differ": sorted(k for k in {*x, *y} if x.get(k) != y.get(k)),
        "same": all(s["same"] for s in steps.values()),
        "steps": steps,
    }
    if a.work:
        (a.work / RUNS_COMPARE).write_text(
            json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
    print(json.dumps(doc, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
