#!/usr/bin/env python3
"""Archive E2E/test-junk workflows so they stop polluting the workflow lists.

Background
----------
The `workflows` table accumulated hundreds of throw-away rows from E2E runs —
ids/names like ``finance.e2e_tpl_dblclk_workflow__dblcopy__b66b40``,
``e2e_dash_run_workflow``, ``custom.unauthorized_…``. Most are already
``status='archived'`` (hidden), but a handful linger as ``draft``/``active`` and
surface in the Templates list (and used to surface in the retired /builder list).

This script soft-deletes (``status='archived'``) every **non-archived** workflow
whose id or name matches a test-junk pattern. Archiving is reversible and keeps
referential integrity (no row deletion, so runs/approvals that reference a
workflow stay intact). Real workflows (e.g. ``wf_…`` named ``finance``) never
match the patterns and are left untouched.

Safety
------
* Dry-run by default. Nothing changes unless ``--apply`` is passed.
* Pattern-driven and conservative: only high-confidence test markers.
* Idempotent: already-archived rows are skipped, so re-running is a no-op.

Run inside the cluster (the API pod has ``AGENTOS_DB_URL``)::

    kubectl exec -n ho-agentos deploy/agentos-api -- \
        python scripts/archive_e2e_workflows.py            # preview
    kubectl exec -n ho-agentos deploy/agentos-api -- \
        python scripts/archive_e2e_workflows.py --apply    # execute
"""
from __future__ import annotations

import argparse
import os
import sys

# High-confidence test-junk markers. A workflow whose id OR name matches any of
# these (case-insensitive) is an E2E/test artifact, never a real workflow.
DEFAULT_PATTERNS = ("e2e", "dblcopy", "dblclk", "unauthorized")


def _conn():
    dsn = os.environ.get("AGENTOS_DB_URL", "")  # guardrail-ignore: standalone operator CLI, runs outside the app (no Settings import) — TD-0366
    if not dsn.startswith(("postgresql://", "postgres://")):
        print("ERROR: AGENTOS_DB_URL must be a PostgreSQL URL (run inside the API pod).",
              file=sys.stderr)
        raise SystemExit(2)
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(dsn, row_factory=dict_row)


def _regex(patterns: list[str]) -> str:
    # Build a POSIX regex alternation: (e2e|dblcopy|...)
    return "(" + "|".join(p.strip() for p in patterns if p.strip()) + ")"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true",
                    help="Actually archive. Without this flag the script only previews.")
    ap.add_argument("--patterns", default=",".join(DEFAULT_PATTERNS),
                    help=f"Comma-separated test-junk markers (default: {','.join(DEFAULT_PATTERNS)}).")
    args = ap.parse_args()

    patterns = [p for p in args.patterns.split(",") if p.strip()]
    if not patterns:
        print("ERROR: --patterns is empty; refusing to match everything.", file=sys.stderr)
        return 2
    rx = _regex(patterns)

    where = ("status <> 'archived' AND (id ~* %s OR name ~* %s)")
    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT id, name, status FROM workflows WHERE {where} ORDER BY status, name",
                (rx, rx),
            )
            targets = cur.fetchall()
        print(f"Patterns         : {', '.join(patterns)}")
        print(f"Non-archived junk: {len(targets)}")
        print()
        for t in targets:
            print(f"  [{t['status']:<6}] {t['id']:<52} {t['name']}")
        print()

        if not targets:
            print("Nothing to archive. ✓")
            return 0
        if not args.apply:
            print("DRY-RUN — no changes. Re-run with --apply to archive the rows above.")
            return 0

        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE workflows SET status='archived', updated_at=NOW() WHERE {where}",
                (rx, rx),
            )
            archived = cur.rowcount
        conn.commit()
        print(f"Archived {archived} workflow(s). They no longer appear in workflow lists. ✓")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
