#!/usr/bin/env python3
"""Copy the external MCP zone's DATA into its chart (TD-2080).

Helm reads only files inside the chart directory, so the chart carries a committed COPY of:

* ``data/profiles/<key>.json`` (+ ``synthetic/``) ← ``services/runtime/workforce_seed/vendor_profiles``
  (the same files the api seeds into ``vendor_profiles``);
* ``data/catalogs/<key>.json`` ← ``tools/mcp_mock/fixtures/<key>.json`` for every profile key;
* ``data/fake_vendor.py`` ← ``connectors/agentos-mcps-template/servers/vendor-rest/tests/``
  (the in-zone vendor mock's data engine, ci only).

The repo sources stay the ONE place to edit; this script is the only writer of the copy, and
``--check`` (run by ``services/tests/test_ext_chart_data.py``) fails on any drift, missing or
extra file. A plain ``helm template`` then works from a fresh clone (no symlink, no pre-step) —
the same way the adapter image builds from the checked-out sources alone.

    python3 scripts/sync_external_gateway_chart_data.py            # rewrite the copy
    python3 scripts/sync_external_gateway_chart_data.py --check    # exit 1 on drift

Exit codes: 0 in sync / written · 1 drift (--check) · 2 a source is missing.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "infra" / "helm" / "agentos-mcp-external-gateway" / "data"
PROFILES = ROOT / "services" / "runtime" / "workforce_seed" / "vendor_profiles"
CATALOGS = ROOT / "tools" / "mcp_mock" / "fixtures"
FAKE_VENDOR = (ROOT / "connectors" / "agentos-mcps-template" / "servers" / "vendor-rest"
               / "tests" / "fake_vendor.py")
TAG = "[sync_external_gateway_chart_data]"


class MissingSource(Exception):
    """A profile has no catalog fixture (the chart could not serve it)."""


def plan() -> dict[Path, Path]:
    """``{chart-relative destination: repo source}`` — the whole expected data dir."""
    out: dict[Path, Path] = {}
    keys: list[str] = []
    for sub in ("", "synthetic"):
        for src in sorted((PROFILES / sub).glob("*.json")):
            out[Path("profiles", sub, src.name)] = src
            keys.append(src.stem)
    if not keys:
        raise MissingSource(f"no vendor profile under {PROFILES.relative_to(ROOT)}")
    for key in sorted(set(keys)):
        src = CATALOGS / f"{key}.json"
        if not src.is_file():
            raise MissingSource(f"profile {key!r} has no catalog {src.relative_to(ROOT)}")
        out[Path("catalogs", f"{key}.json")] = src
    if not FAKE_VENDOR.is_file():
        raise MissingSource(f"missing {FAKE_VENDOR.relative_to(ROOT)}")
    out[Path("fake_vendor.py")] = FAKE_VENDOR
    return out


def drift(expected: dict[Path, Path]) -> list[str]:
    """Human-readable differences between the data dir and ``expected`` (empty = in sync)."""
    problems = []
    have = ({p.relative_to(DATA) for p in DATA.rglob("*") if p.is_file() or p.is_symlink()}
            if DATA.exists() else set())
    for rel, src in sorted(expected.items()):
        dst = DATA / rel
        if dst.is_symlink():
            problems.append(f"{rel}: is a symlink (a fresh clone may not carry it)")
        elif not dst.is_file():
            problems.append(f"{rel}: missing")
        elif dst.read_bytes() != src.read_bytes():
            problems.append(f"{rel}: differs from {src.relative_to(ROOT)}")
    problems += [f"{rel}: not produced by any source" for rel in sorted(have - set(expected))]
    return problems


def write(expected: dict[Path, Path]) -> None:
    if DATA.is_symlink():
        DATA.unlink()
    elif DATA.exists():
        shutil.rmtree(DATA)
    for rel, src in expected.items():
        dst = DATA / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--check", action="store_true", help="report drift, write nothing")
    args = ap.parse_args(argv)
    try:
        expected = plan()
    except MissingSource as exc:
        print(f"{TAG} ERROR: {exc}", file=sys.stderr)
        return 2
    problems = drift(expected)
    if args.check:
        for line in problems:
            print(f"{TAG} DRIFT {line}", file=sys.stderr)
        if problems:
            print(f"{TAG} run: python3 scripts/sync_external_gateway_chart_data.py",
                  file=sys.stderr)
        return 1 if problems else 0
    if problems:
        write(expected)
    print(f"{TAG} {len(expected)} file(s) in {DATA.relative_to(ROOT)} "
          f"({'rewritten' if problems else 'already in sync'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
