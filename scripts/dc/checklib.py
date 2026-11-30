#!/usr/bin/env python3
"""Comparisons used by scripts/dc/check.sh (spec dc-pilot R-4): only what is NEW against the merge-base blocks.

    checklib.py ruff-new <now.json> <now root> <base.json> <base root>   exit 1 when a new finding exists
    checklib.py vitest-red <report.json> <tree root>                     prints "file > test" per failed test
    checklib.py pytest-related <changed.txt> <tree root> <max>           prints the pytest files for the diff
    checklib.py pytest-red <junit.xml>                                   prints "class::test" per failed test

The comparisons read tool output (`ruff check --output-format json`, `vitest --reporter=json`, pytest
`--junitxml`); none of them runs a tool. pytest-related reads only the tree (#2568).
"""
from __future__ import annotations

import collections
import json
import os
import re
import sys
import xml.etree.ElementTree as ET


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


TEST_DIRS = ("services/", "scripts/ci/tests/")   # where a changed test_*.py is run directly
SUITE_DIR = "services/tests/"                    # searched for tests that name a changed module
_DOTTED = re.compile(r"\bservices(?:\.\w+)+")
_FROM = re.compile(r"^\s*from\s+(services(?:\.\w+)*)\s+import\s+(\([^)]*\)|[^\n]*)", re.M)


def _is_test(path: str) -> bool:
    return path.endswith(".py") and os.path.basename(path).startswith("test_") and path.startswith(TEST_DIRS)


def _module(path: str) -> str | None:
    """Dotted name of a non-test module under services/ (`services/runtime/store.py` → `services.runtime.store`)."""
    if not (path.startswith("services/") and path.endswith(".py")) or path.startswith(SUITE_DIR) or _is_test(path):
        return None
    dotted = path[:-3].replace("/", ".")
    return dotted[: -len(".__init__")] if dotted.endswith(".__init__") else dotted


def _named_modules(text: str) -> set[str]:
    """Every dotted name (and dotted prefix) a test file mentions, plus `from pkg import a, b` as `pkg.a`, `pkg.b`."""
    names: set[str] = set()
    for hit in _DOTTED.findall(text):
        parts = hit.split(".")
        names.update(".".join(parts[:i]) for i in range(2, len(parts) + 1))
    for pkg, imported in _FROM.findall(text):
        names.update(f"{pkg}.{n}" for n in re.findall(r"\w+", imported) if n != "as")
    return names


def related_tests(changed: list[str], root: str, cap: int) -> tuple[list[str], str]:
    """(pytest files to run, note) for a diff (#2568). Run: (a) every changed test file that still exists;
    (b) every test file in services/tests that names a changed module. When (b) is longer than `cap`,
    only (a) runs and the note says so: one shared module (store, migrations) names 80+ files, which the
    MR's test-eks run covers. A deleted file is never listed."""
    exists = [p for p in changed if os.path.isfile(os.path.join(root, p))]
    direct = sorted({p for p in exists if _is_test(p)})
    modules = {m for m in map(_module, exists) if m}
    found: set[str] = set()
    if modules:
        suite = os.path.join(root, SUITE_DIR)
        for dirpath, _dirs, files in os.walk(suite):
            for name in files:
                if not (name.startswith("test_") and name.endswith(".py")):
                    continue
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                with open(full, encoding="utf-8", errors="replace") as fh:
                    if _named_modules(fh.read()) & modules:
                        found.add(rel)
    found -= set(direct)
    if len(found) > cap:
        return direct, (f"{len(found)} test file(s) name the changed module(s), more than {cap} "
                        f"(DC_PYTEST_MAX_FILES): only the changed test files run; test-eks on the MR runs the rest")
    return sorted(set(direct) | found), ""


def pytest_red(junit: str) -> list[str]:
    """`<classname>::<name>` of each failed or errored testcase (collection errors included), sorted."""
    try:
        root = ET.parse(junit).getroot()
    except (OSError, ET.ParseError):
        sys.exit(f"[dc-check] pytest wrote no junit XML ({junit})")
    out = {f"{tc.get('classname', '')}::{tc.get('name', '')}" for tc in root.iter("testcase")
           if tc.find("failure") is not None or tc.find("error") is not None}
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
    if len(argv) == 4 and argv[0] == "pytest-related" and argv[3].isdigit():
        with open(argv[1], encoding="utf-8") as fh:
            changed = [line.strip() for line in fh if line.strip()]
        files, note = related_tests(changed, argv[2], int(argv[3]))
        if note:
            sys.stderr.write(f"  pytest: {note}\n")
        if files:
            print("\n".join(files))
        return 0
    if len(argv) == 2 and argv[0] == "pytest-red":
        lines = pytest_red(argv[1])
        if lines:
            print("\n".join(lines))
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
