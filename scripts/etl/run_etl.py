#!/usr/bin/env python3
"""Run one v2 → v3 ETL pass (T-41 / R-30, ADR-0069 §4).

    # 1. rehearse: read-only, prints and writes the reconciliation report, no writes
    python scripts/etl/run_etl.py --dry-run

    # 2. first long pass, everything
    python scripts/etl/run_etl.py

    # 3. short final pass for a department's cutover window
    python scripts/etl/run_etl.py --incremental --group identity --group runs

    # 4. KB final delta pass (kb-v2-port): retire rows v2 dropped, then verify
    python scripts/etl/run_etl.py --incremental --group knowledge --retire-missing
    python scripts/etl/verify_kb_migration.py

Exit codes — the only contract a pipeline needs:

* ``0`` the pass is certifiable: every group reconciled on row count AND checksum;
* ``1`` a mismatch, a plan/contract disagreement, an unmapped v2 column/table
  (R-25), a tenant outside v3 (R-29), an id collision, or a value v3 would reject. The
  report is still written: a failed attempt is evidence too (ADR-0069 §5.4).
* ``2`` bad invocation / missing configuration.

Configuration (ADR-0069 §4.4 — the source has its OWN keys so a long-lived v3
process can never pick up a v2 DSN):

    AGENTOS_ETL_SOURCE_DB_URL     v2, read-only           (required)
    AGENTOS_DB_URL                v3, destination         (required)
    AGENTOS_ETL_SOURCE_S3_*       v2 object store         (optional → objects skipped)
    AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET (+ realm URL)    (knowledge group: tenant gate)
    AGENTOS_S3_BUCKET             v3 bucket               (optional)
    AGENTOS_ETL_RUN_WINDOW_DAYS   shift history window    (default 90)
    AGENTOS_ETL_REPORT_DIR        where reports land      (default tmp/etl-reports)
"""
from __future__ import annotations

import argparse
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.runtime.etl_v2.config import EtlConfigError  # noqa: E402
from services.runtime.etl_v2.errors import EtlError  # noqa: E402
from services.runtime.etl_v2.job import EtlFailure, run  # noqa: E402
from services.runtime.etl_v2.plan import GROUPS  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_etl.py",
        description="Idempotent v2 → v3 migration with mandatory reconciliation.",
    )
    parser.add_argument(
        "--group", action="append", choices=GROUPS, dest="groups", metavar="GROUP",
        help=f"limit to a group (repeatable). Default: all of {', '.join(GROUPS)}",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="read and validate only; write nothing (ADR-0069 §4.5)",
    )
    parser.add_argument(
        "--incremental", action="store_true",
        help="only rows changed since each entity's last certified watermark "
             "(the short final pass). Reconciliation still covers the FULL window.",
    )
    parser.add_argument(
        "--window-days", type=int, default=None,
        help="shift-history window; overrides AGENTOS_ETL_RUN_WINDOW_DAYS",
    )
    parser.add_argument("--report-dir", default=None, help="where to write the report")
    parser.add_argument(
        "--no-artifacts", action="store_true",
        help="skip the object copy — recordings and KB files (rows still migrate)",
    )
    parser.add_argument(
        "--retire-missing", action="store_true",
        help="soft-retire (status='archived') migrated rows whose v2 source row is gone "
             "(OQ-10). Never deletes; without it such rows block certification.",
    )
    parser.add_argument("--quiet", action="store_true", help="errors only")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.ERROR if args.quiet else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        outcome = run(
            groups=tuple(args.groups) if args.groups else GROUPS,
            dry_run=args.dry_run,
            incremental=args.incremental,
            window_days=args.window_days,
            report_dir=args.report_dir,
            copy_artifacts=not args.no_artifacts,
            retire_missing=args.retire_missing,
        )
    except EtlConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2
    except EtlFailure as exc:
        print(f"ETL FAILED: {exc}", file=sys.stderr)
        return 1
    except EtlError as exc:
        # Schema / translation / missing-parent failures carry an actionable message;
        # print it, not a stack trace (see services.runtime.etl_v2.errors).
        print(f"ETL FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    verdict = outcome.body["verdict"]
    print(f"report: {outcome.markdown_path}")
    print(f"json:   {outcome.json_path}")
    print(
        "verdict: "
        + ("CERTIFIABLE" if verdict["certifiable"] else "PASS (dry run — nothing written)")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
