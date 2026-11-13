#!/usr/bin/env python3
"""Comparisons used by scripts/dc/check.sh (spec dc-pilot R-4): only what is NEW against the merge-base blocks.

    checklib.py ruff-new <now.json> <now root> <base.json> <base root>   exit 1 when a new finding exists
    checklib.py vitest-red <report.json> <tree root>                     prints "file > test" per failed test

Both read tool JSON (`ruff check --output-format json`, `vitest --reporter=json`); neither runs a tool.
"""
from __future__ import annotations

import collections
import json
import os
import sys


def _load(path: str, what: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        sys.exit(f"[dc-check] {what} wrote no JSON ({path})")


def _rel(path: str, top: str) -> str:
    return os.path.relpath(os.path.realpath(path), os.path.realpath(top))


def ruff_findings(rows: list[dict], top: str) -> collections.Counter:
    """Counter of (file, code, message). Line numbers are not part of the key: they move with every edit."""
    return collections.Counter((_rel(r["filename"], top), r.get("code") or "syntax", r["message"]) for r in rows)


def new_ruff_findings(now: list[dict], now_top: str, base: list[dict], base_top: str) -> list[str]:
    """One line per finding the merge-base does not have (multiset difference), with the current rows."""
    new = ruff_findings(now, now_top) - ruff_findings(base, base_top)
    out = []
    for (rel, code, msg), n in sorted(new.items()):
        rows = [str(r["location"]["row"]) for r in now
                if (_rel(r["filename"], now_top), r.get("code") or "syntax", r["message"]) == (rel, code, msg)]
        out.append(f"{rel}:{','.join(rows[:5])} {code} {msg} (new: {n})")
    return out


def red_tests(report: dict, top: str) -> list[str]:
    """`<file> > <full test name>` of each failed test; a file that failed before any test ran counts once."""
    out = []
    for f in report.get("testResults", []):
        rel = _rel(f["name"], top)
        bad = [a["fullName"] for a in f.get("assertionResults", []) if a.get("status") == "failed"]
        if f.get("status") == "failed" and not bad:
            bad = ["(file failed to load)"]
        out += [f"{rel} > {name}" for name in bad]
    return sorted(out)


def main(argv: list[str]) -> int:
    if len(argv) == 5 and argv[0] == "ruff-new":
        now, base = _load(argv[1], "ruff"), _load(argv[3], "ruff")
        new = new_ruff_findings(now, argv[2], base, argv[4])
        if not new:
            print(f"  ruff: no new finding ({len(now)} already on the merge-base)")
            return 0
        print("\n".join(f"  {line}" for line in new))
        return 1
    if len(argv) == 3 and argv[0] == "vitest-red":
        lines = red_tests(_load(argv[1], "vitest"), argv[2])
        if lines:
            print("\n".join(lines))
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
