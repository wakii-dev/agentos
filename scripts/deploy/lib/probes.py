"""Print the live probes of infra/helm/agentos-public-route/probes.yaml as ``<status>\\t<path>``.

Used by scripts/deploy/smoke-prod.sh (spec prod-readiness R-8: one probe table, read by the
render test and the live smoke). Stdlib only — the jump host has python3 but maybe no PyYAML —
so it accepts exactly the one-line flow form the file uses and FAILS on any other line instead
of guessing (services/tests/test_deploy_prod_plan.py pins it against yaml.safe_load).
Entries with ``live_status: null`` are render-only and skipped.

Usage: python3 -I scripts/deploy/lib/probes.py <probes.yaml>
       python3 -I scripts/deploy/lib/probes.py --headers <agentos-public-route/values.yaml>
         → the names of ``securityHeaders`` (the headers every public response carries,
           #2327 H-8), one per line; same strict one-line-per-key reading, no PyYAML.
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


_HEADER_KEY = re.compile(r"^  (?P<name>[A-Za-z][A-Za-z0-9-]*):(?: |$)")


def security_headers(text: str) -> list[str]:
    """Header names under the top-level ``securityHeaders:`` map of the chart values.

    Keys sit at two spaces; deeper lines (a folded value) are skipped; the map ends at the
    next top-level line. Fails on a missing or empty map instead of checking nothing."""
    names: list[str] | None = None
    for raw in text.splitlines():
        if names is None:
            if raw.rstrip() == "securityHeaders:":
                names = []
            continue
        if not raw.strip() or raw.lstrip().startswith("#") or raw.startswith("    "):
            continue
        if not raw.startswith(" "):
            break
        m = _HEADER_KEY.match(raw)
        if m is None:
            raise ValueError(f"securityHeaders: not a header key line: {raw!r}")
        names.append(m["name"])
    if not names:
        raise ValueError("values: no securityHeaders map")
    return names


def main(argv: list[str]) -> int:
    headers = len(argv) == 3 and argv[1] == "--headers"
    if len(argv) != 2 and not headers:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(argv[-1], encoding="utf-8") as fh:
            text = fh.read()
        if headers:
            for name in security_headers(text):
                print(name)
            return 0
        probes = live_probes(text)
    except (OSError, ValueError) as exc:
        print(f"probes: {exc}", file=sys.stderr)
        return 2
    for status, path in probes:
        print(f"{status}\t{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
