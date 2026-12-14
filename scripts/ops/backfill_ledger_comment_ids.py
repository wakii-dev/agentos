#!/usr/bin/env python3
"""Backfill the comment ids the ledger masked as phone numbers (GitLab #3143, spec
``ledger-comment-id-redaction`` R-3).

From 2026-12-09 Jira comment ids reached 1680000 and ``mcp_call._redact`` stored them as
``«PHONE_NUMBER_1»`` in ``tool_invocations.response_redacted.id``. ``_platform_writes`` then
could not tell the bot's own comments apart, so use cases re-ran and commented again. The
code fix keeps the id (``activities._ledger_keys``); this one-time script repairs the rows
already written.

Source of the real id: the ``run_steps`` row of the same MCP call (``outputs_json.id``,
never redacted), matched on ``outputs_json.idempotency_key`` = ``tool_invocations
.idempotency_key`` and the same tenant. A row is updated only when that key maps to exactly
ONE bare numeric id; anything else is reported and left untouched. ``--dry-run`` is the
default and writes nothing. ``--apply`` first copies every row it will change into
``tool_invocations_backup_3143`` (once per key), then sets ``response_redacted.id``. Running
it again changes nothing (the masked filter no longer matches).

Run IN-POD (the worker has the DB config)::

    kubectl --context eks-agentos-dev exec -n agentos deploy/agentos-worker -- \\
        env PYTHONPATH=/app python /tmp/backfill_ledger_comment_ids.py            # dry-run
    … --apply
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

_PARENTS = Path(__file__).resolve().parents
if len(_PARENTS) > 2:  # run from the repo; in the pod (/tmp) PYTHONPATH=/app finds services
    sys.path.insert(0, str(_PARENTS[2]))

#: The MCP tools whose returned ``id`` the ledger lookup reads (``_platform_writes``).
TOOLS = ("jira_add_comment", "jira_add_attachment")

_CANDIDATES = (
    "WITH src AS ("
    " SELECT tenant_id, outputs_json ->> 'idempotency_key' AS k,"
    " min(outputs_json ->> 'id') AS id, count(DISTINCT outputs_json ->> 'id') AS n"
    # no jsonb ``?`` operator: Store._exec rewrites every ``?`` to a placeholder
    " FROM run_steps WHERE outputs_json ->> 'idempotency_key' IS NOT NULL"
    " AND outputs_json ->> 'id' IS NOT NULL"
    " GROUP BY 1, 2)"
    " SELECT t.idempotency_key, t.tenant_id, t.tool_name, src.id, src.n"
    " FROM tool_invocations t LEFT JOIN src"
    " ON src.k = t.idempotency_key AND src.tenant_id = t.tenant_id"
    " WHERE t.status = 'succeeded' AND t.tool_name = ANY(%s)"
    " AND t.response_redacted ->> 'id' LIKE '«%%'"
    " ORDER BY t.started_at")

_BACKUP = (
    "CREATE TABLE IF NOT EXISTS tool_invocations_backup_3143"
    " (idempotency_key TEXT PRIMARY KEY, tenant_id TEXT NOT NULL,"
    " response_redacted JSONB, backed_up_at TIMESTAMPTZ NOT NULL DEFAULT now())")
_COPY = (
    "INSERT INTO tool_invocations_backup_3143 (idempotency_key, tenant_id, response_redacted)"
    " SELECT idempotency_key, tenant_id, response_redacted::jsonb FROM tool_invocations"
    " WHERE idempotency_key = %s AND tenant_id = %s ON CONFLICT (idempotency_key) DO NOTHING")
_UPDATE = (
    "UPDATE tool_invocations SET response_redacted ="
    " jsonb_set(response_redacted::jsonb, '{id}', to_jsonb(%s::text))"
    " WHERE idempotency_key = %s AND tenant_id = %s AND response_redacted ->> 'id' LIKE '«%%'")


def plan(store: Any) -> tuple[list[tuple[str, str, str]], list[dict[str, Any]]]:
    """``(fixable, skipped)``: fixable = ``(key, tenant, real_id)``; skipped = rows with no
    single bare numeric id to restore, with the reason."""
    with store._conn() as conn:  # noqa: SLF001 - the Store's own read seam
        rows = store._fetchall(conn, _CANDIDATES, (list(TOOLS),)) or []
    fixable, skipped = [], []
    for row in rows:
        r = dict(row)
        rid, n = r.get("id"), int(r.get("n") or 0)
        if n == 1 and isinstance(rid, str) and rid.isdigit():
            fixable.append((r["idempotency_key"], r["tenant_id"], rid))
        else:
            reason = "no run_steps row" if n == 0 else (
                "several ids" if n > 1 else "id not numeric")
            skipped.append({"key": r["idempotency_key"], "tool": r["tool_name"],
                            "reason": reason})
    return fixable, skipped


def apply(store: Any, fixable: list[tuple[str, str, str]]) -> int:
    """Back up then restore each fixable row in one transaction; returns rows updated."""
    updated = 0
    with store._conn() as conn:  # noqa: SLF001 - one transaction for backup + update
        store._exec(conn, _BACKUP)  # noqa: SLF001
        for key, tenant, rid in fixable:
            store._exec(conn, _COPY, (key, tenant))  # noqa: SLF001
            updated += store._exec(conn, _UPDATE, (rid, key, tenant)).rowcount  # noqa: SLF001
    return updated


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--apply", action="store_true", help="write (default: dry-run)")
    args = ap.parse_args(argv)

    from services.runtime.store import Store

    store = Store()
    fixable, skipped = plan(store)
    print(f"masked rows: {len(fixable) + len(skipped)} · fixable: {len(fixable)}"
          f" · skipped: {len(skipped)}")
    for s in skipped:
        print(f"  skip {s['tool']} {s['key']}: {s['reason']}")
    if not args.apply:
        print("dry-run: nothing written (pass --apply)")
        return 0
    print(f"updated: {apply(store, fixable)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
