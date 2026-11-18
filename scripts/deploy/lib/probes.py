"""Print the live probes of infra/helm/agentos-public-route/probes.yaml as ``<status>\\t<path>``.

Used by scripts/deploy/smoke-prod.sh (spec prod-readiness R-8: one probe table, read by the
render test and the live smoke). Stdlib only — the jump host has python3 but maybe no PyYAML —
so it accepts exactly the one-line flow form the file uses and FAILS on any other line instead
of guessing (services/tests/test_deploy_prod_plan.py pins it against yaml.safe_load).
Entries with ``live_status: null`` are render-only and skipped.

Usage: python3 -I scripts/deploy/lib/probes.py <probes.yaml>
"""
from __future__ import annotations

import re
import sys

_ENTRY = re.compile(
    r"^- \{path: (?P<path>/\S*), expect: \{[^{}]*\}, live_status: (?P<status>null|[1-5][0-9]{2})\}$"
)


def live_probes(text: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _ENTRY.match(line)
        if m is None:
            raise ValueError(f"probes.yaml:{n}: not a one-line probe entry: {line!r}")
        if m["status"] != "null":
            out.append((int(m["status"]), m["path"]))
    if not out:
        raise ValueError("probes.yaml: no probe with a live_status")
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as fh:
            probes = live_probes(fh.read())
    except (OSError, ValueError) as exc:
        print(f"probes: {exc}", file=sys.stderr)
        return 2
    for status, path in probes:
        print(f"{status}\t{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
