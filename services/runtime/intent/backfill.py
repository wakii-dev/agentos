"""One-off backfill: every published workflow gets its generated intent examples (T-3).

Spec capability-registry-orchestrator R-2 / RC-1: before ``set_published`` became the
one writer of ``status='published'`` (Stage 0A), examples were written only on the
teach-activation path, so 30/32 published workflows on CI had none and were
unreachable from chat. New publishes are covered by the door's post-commit half
(``workflow_versions.refresh_published_examples``); this command repairs the rows that
were published BEFORE that, by running the SAME function
(``examples.refresh_workflow_examples``) — no second generator.

Explicit by design (OQ-2: on CI it runs only when B allows it): never called at boot,
and **dry-run unless ``--apply``**::

    AGENTOS_DB_URL=postgresql://… python -m services.runtime.intent.backfill \\
        --tenant fptshop            # report only
    … --tenant fptshop --apply      # write (idempotent: refresh REPLACES generated rows)
    … --all-tenants --apply --only-missing
    … --tenant long_chau --reembed --apply   # R-5: re-embed in the normalised form

Exit code: 0 when, after the run, no published workflow of the selected tenants has 0
``workflow:<id>`` examples; 1 otherwise (a refresh failed or a row is still uncovered)
— so the exit gate "published with 0 examples = 0" is the command's own verdict.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from typing import Any, Callable, Sequence

from prometheus_client import Gauge

from .schema_ddl import TABLE_EXAMPLE

logger = logging.getLogger("agentos.runtime.intent.backfill")

INTENT_EXAMPLES_MISSING = Gauge(
    "agentos_intent_examples_missing",
    "Published workflows with zero workflow:<id> intent examples (unreachable from chat)",
    ["tenant"],
)

_MISSING_SQL = f"""
    SELECT w.id FROM workflows w
    WHERE w.tenant_id = %s AND w.status = 'published' AND NOT w.ephemeral
      AND NOT EXISTS (SELECT 1 FROM {TABLE_EXAMPLE} e
                      WHERE e.tenant_id = w.tenant_id AND e.owner_sub IS NULL
                        AND e.label = 'workflow:' || w.id)
    ORDER BY w.id
"""


def missing_examples(conn: Any, *, tenant_id: str) -> list[str]:
    """Published, non-ephemeral workflows of ``tenant_id`` with 0 tenant-wide examples.
    Also sets the ``agentos_intent_examples_missing`` gauge for the tenant."""
    with conn.cursor() as cur:
        cur.execute(_MISSING_SQL, (tenant_id,))
        ids = [str(r["id"]) for r in cur.fetchall()]
    INTENT_EXAMPLES_MISSING.labels(tenant=tenant_id).set(len(ids))
    return ids


def published_tenants(conn: Any) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT tenant_id FROM workflows WHERE status='published' "
                    "AND NOT ephemeral AND tenant_id IS NOT NULL AND tenant_id <> '' "
                    "ORDER BY tenant_id")
        return [str(r["tenant_id"]) for r in cur.fetchall()]


def backfill_tenant(conn: Any, *, tenant_id: str, apply: bool, only_missing: bool = False,
                    embed: Callable[[str], Sequence[float]] | None = None) -> dict[str, Any]:
    """Refresh the generated examples of the tenant's published workflows.

    ``apply=False`` only reports. A refresh that raises is recorded (and the next
    workflow still runs): one bad row must not leave the rest unreachable.
    """
    from . import examples
    from ..capabilities.registry import all_published_workflow_ids

    before = missing_examples(conn, tenant_id=tenant_id)
    targets = before if only_missing else all_published_workflow_ids(conn, tenant_id=tenant_id)
    refreshed: list[str] = []
    errors: dict[str, str] = {}
    if apply:
        for workflow_id in targets:
            try:
                examples.write_workflow_examples(conn, tenant_id=tenant_id,
                                                 workflow_id=workflow_id, embed=embed)
                refreshed.append(workflow_id)
            except Exception as exc:  # noqa: BLE001 — recorded per row, exit code ≠ 0
                conn.rollback()
                examples.INTENT_EXAMPLES_ERRORS.labels(stage="backfill").inc()
                errors[workflow_id] = f"{type(exc).__name__}: {exc}"
                logger.error("backfill of %s (tenant %s) failed: %s",
                             workflow_id, tenant_id, exc)
        if refreshed:
            # TD-1962: the tenant half (platform pack + KB mirror) ONCE per tenant, not
            # once per workflow.
            try:
                examples.refresh_tenant_examples(conn, tenant_id=tenant_id, embed=embed)
            except Exception as exc:  # noqa: BLE001 — recorded, exit code ≠ 0
                conn.rollback()
                examples.INTENT_EXAMPLES_ERRORS.labels(stage="backfill").inc()
                errors["<tenant>"] = f"{type(exc).__name__}: {exc}"
                logger.error("backfill tenant sync (tenant %s) failed: %s", tenant_id, exc)
    after = missing_examples(conn, tenant_id=tenant_id)
    return {"tenant": tenant_id, "applied": apply, "targets": len(targets),
            "missing_before": before, "refreshed": refreshed, "errors": errors,
            "missing_after": after}


#: Re-embed batch size: one ``embed_many`` call per batch, one commit per batch.
REEMBED_BATCH = 64


def reembed_tenant(conn: Any, *, tenant_id: str, apply: bool,
                   embed_many: Callable[[Sequence[str]], Sequence[Sequence[float]]] | None = None,
                   batch: int = REEMBED_BATCH) -> dict[str, Any]:
    """Re-embed EVERY ``intent_example`` row of the tenant through ``router.embed_many``.

    Spec kb-chat-intent-access R-5: the router now embeds :func:`router.normalize_text`
    of the turn, so rows embedded before that (mixed case) must be re-embedded in the
    same form or cosine compares two surfaces. Idempotent; ``apply=False`` only counts.
    """
    from .router import _vector_literal, embed_many as default_embed_many

    embed_fn = embed_many or default_embed_many
    with conn.cursor() as cur:
        cur.execute(f"SELECT id, text FROM {TABLE_EXAMPLE} WHERE tenant_id = %s ORDER BY id",
                    (tenant_id,))
        rows = [(int(r["id"]), str(r["text"])) for r in cur.fetchall()]
    done = 0
    if apply:
        for start in range(0, len(rows), max(1, int(batch))):
            chunk = rows[start:start + max(1, int(batch))]
            vectors = embed_fn([text for _, text in chunk])
            if len(vectors) != len(chunk):  # fail loud: never pair a vector with the wrong row
                raise RuntimeError(f"embed_many returned {len(vectors)} for {len(chunk)} rows")
            with conn.cursor() as cur:
                cur.execute("SELECT set_config('app.tenant', %s, true)", (tenant_id,))
                for (row_id, _), vec in zip(chunk, vectors):
                    cur.execute(f"UPDATE {TABLE_EXAMPLE} SET embedding = %s::vector "
                                "WHERE id = %s", (_vector_literal(vec), row_id))
            conn.commit()
            done += len(chunk)
    return {"tenant": tenant_id, "applied": apply, "rows": len(rows), "reembedded": done,
            "errors": {}, "missing_after": []}


def _connect():
    from psycopg.rows import dict_row

    from services.api.config import get_db_url
    from services.runtime.db_pool import direct_connect

    url = get_db_url()
    if not url:
        raise SystemExit("set AGENTOS_DB_URL to the database to backfill")
    return direct_connect(url, row_factory=dict_row)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Backfill generated intent examples for published workflows (T-3)")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--tenant", action="append", help="tenant id (repeatable)")
    target.add_argument("--all-tenants", action="store_true")
    parser.add_argument("--apply", action="store_true",
                        help="write the examples (default: report only)")
    parser.add_argument("--only-missing", action="store_true",
                        help="refresh only workflows that have 0 examples")
    parser.add_argument("--reembed", action="store_true",
                        help="re-embed every intent example in the normalised form (R-5)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    with _connect() as conn:
        tenants = published_tenants(conn) if args.all_tenants else list(args.tenant)
        if args.reembed:
            reports = [reembed_tenant(conn, tenant_id=t, apply=args.apply) for t in tenants]
        else:
            reports = [backfill_tenant(conn, tenant_id=t, apply=args.apply,
                                       only_missing=args.only_missing) for t in tenants]
    print(json.dumps(reports, ensure_ascii=False, indent=2))
    failed = any(r["errors"] or r["missing_after"] for r in reports)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["INTENT_EXAMPLES_MISSING", "backfill_tenant", "main", "missing_examples",
           "published_tenants", "reembed_tenant"]
