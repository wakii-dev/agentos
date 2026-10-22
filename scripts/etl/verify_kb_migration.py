#!/usr/bin/env python3
"""Verify a v2 → v3 KB migration (kb-v2-port R-29). Read-only on BOTH sides.

    python scripts/etl/verify_kb_migration.py                 # knowledge group
    python scripts/etl/verify_kb_migration.py --group knowledge --group runs

Checks (``services.runtime.etl_v2.verify``): per-entity counts + checksum, object
presence (v2 ⇒ v3), NULL embeddings, audience visibility, 20 random sample rows per
entity compared column by column. Prints entity/column names, ids and counts only —
never row contents or credentials. Writes a JSON report next to the ETL reports.

Exit codes: ``0`` every check passed · ``1`` a check failed · ``2`` configuration.
Same env as ``run_etl.py`` (``AGENTOS_ETL_SOURCE_DB_URL``, ``AGENTOS_DB_URL``,
``AGENTOS_ETL_SOURCE_S3_*``, ``AGENTOS_S3_BUCKET``, ``AGENTOS_ETL_RUN_WINDOW_DAYS``).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from services.runtime.etl_v2 import config  # noqa: E402
from services.runtime.etl_v2.errors import EtlError  # noqa: E402
from services.runtime.etl_v2.plan import GROUPS, specs_for  # noqa: E402
from services.runtime.etl_v2.verify import run_checks  # noqa: E402


def main(argv: list[str] | None = None, *, source_client=None, dest_client=None) -> int:
    parser = argparse.ArgumentParser(prog="verify_kb_migration.py")
    parser.add_argument("--group", action="append", choices=GROUPS, dest="groups",
                        help="plan group(s) to verify (default: knowledge)")
    parser.add_argument("--report-dir", default=None)
    args = parser.parse_args(argv)
    try:
        config.assert_distinct_endpoints()
        specs = specs_for(tuple(args.groups or ("knowledge",)))
        with psycopg.connect(config.get_source_db_url()) as src, psycopg.connect(
            config.get_dest_db_url()
        ) as dst:
            src.read_only = True
            dst.read_only = True
            checks = run_checks(
                src, dst, specs, config.get_source_object_store(),
                window_days=config.get_run_window_days(),
                source_client=source_client, dest_client=dest_client,
            )
    except config.EtlConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2
    except EtlError as exc:
        print(f"VERIFY FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    for check in checks:
        print(f"{'PASS' if check.ok else 'FAIL'}  {check.name:<36} {check.detail}")
    failed = [c.name for c in checks if not c.ok]
    target = pathlib.Path(args.report_dir or config.get_report_dir())
    target.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    path = target / f"verify-kb-{stamp}.json"
    path.write_text(json.dumps({"ok": not failed, "failed": failed,
                                "checks": [c.as_dict() for c in checks]}, indent=2,
                               ensure_ascii=False), encoding="utf-8")
    print(f"report: {path}")
    print("verdict: " + ("PASS" if not failed else f"FAIL ({len(failed)} check(s))"))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
