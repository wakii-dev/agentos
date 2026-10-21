"""Migration: soft-retire for the KB rows v2 rebuilds (kb-v2-port AD-S4-5).

**Why.** T-20 requires ``verify_kb_migration`` to exit 0, with no silently stale rows and
no hand-certified ones. v2 rebuilds sections, audience rows, conflicts and intent
examples (re-ingest, re-derivation). A migrated row whose v2 source is gone, with no
successor (``etl_v2.succession``), stayed live in v3 and blocked the reconciliation: these
tables had no soft-delete column, so ``--retire-missing`` (OQ-10) could only report it.
Rules §5.2 / ADR-0069 §5.3 forbid deleting, so each table gets the ``kb_chunk``
treatment (``kb_chunk_status``, AD-S4-3):

* ``kb_section`` / ``kb_document_audience`` / ``kb_intent_example`` /
  ``kb_faq_variant`` / ``kb_table_row`` / ``kb_applicability`` (v2 deletes the last
  three on edit) — a new
  ``status TEXT NOT NULL DEFAULT 'active'`` with CHECK ``active|archived``;
* ``kb_conflict`` already has ``status`` (``open|resolved``), so its CHECK is replaced
  ONCE, here, by the named ``kb_conflict_status_chk`` admitting ``archived`` (the inline
  ``kb_conflict_status_check`` from ``knowledge_policy_kb_tables`` is dropped).

Serving readers filter through ONE predicate per table
(``knowledge.kb_acl_predicates.row_active`` / ``conflict_live``). v3's own writers keep
working: new rows take the default, and the upserts that can meet an archived row
re-activate it (``intent_seed``, ``supersede``, ``faq_publish``).

Shape follows ``kb_chunk_status``: a lock-free :func:`schema_complete` probe,
idempotent DDL, a self-skip without the KB layer, registered after ``kb_chunk_status``.
"""
from __future__ import annotations

import logging
from typing import Any

from .knowledge_policy_kb import _check, _in

logger = logging.getLogger(__name__)

#: Tables that get a fresh ``status`` column (vocabulary ``active|archived``).
STATUS_TABLES: tuple[str, ...] = ("kb_section", "kb_document_audience", "kb_intent_example",
                                  "kb_faq_variant", "kb_table_row", "kb_applicability")
ROW_STATUSES: tuple[str, ...] = ("active", "archived")
#: ``kb_conflict.status`` vocabulary after this migration.
CONFLICT_STATUSES: tuple[str, ...] = ("open", "resolved", "archived")
_CONFLICT_CHECK = "kb_conflict_status_chk"


def _cursor(conn: Any):
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _ddl() -> list[str]:
    out: list[str] = []
    for table in STATUS_TABLES:
        out += [
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS status TEXT NOT NULL "
            f"DEFAULT 'active'",
            _check(table, f"{table}_status_chk", f"status IN ({_in(ROW_STATUSES)})"),
        ]
    out += [
        "ALTER TABLE kb_conflict DROP CONSTRAINT IF EXISTS kb_conflict_status_check",
        _check("kb_conflict", _CONFLICT_CHECK, f"status IN ({_in(CONFLICT_STATUSES)})"),
    ]
    return out


def _kb_present(conn: Any) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT to_regclass('public.kb_conflict') IS NOT NULL "
                    "   AND to_regclass('public.kb_intent_example') IS NOT NULL AS r")
        return bool(cur.fetchone()["r"])


def schema_complete(conn: Any) -> bool:
    """Lock-free probe: KB layer absent, or every column + named CHECK in place and the
    old inline conflict CHECK gone."""
    if not _kb_present(conn):
        return True
    names = [f"{t}_status_chk" for t in STATUS_TABLES] + [_CONFLICT_CHECK]
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT (SELECT count(*) FROM information_schema.columns "
            "         WHERE table_schema = 'public' AND table_name = ANY(%(t)s) "
            "           AND column_name = 'status') AS cols, "
            "       (SELECT count(*) FROM pg_constraint WHERE conname = ANY(%(n)s)) AS chk, "
            "       (SELECT count(*) FROM pg_constraint "
            "         WHERE conname = 'kb_conflict_status_check') AS old",
            {"t": list(STATUS_TABLES), "n": names})
        row = cur.fetchone()
    return (int(row["cols"]) == len(STATUS_TABLES) and int(row["chk"]) == len(names)
            and int(row["old"]) == 0)


def apply_postgres(conn: Any) -> None:
    """Add the soft-retire columns / vocabulary. Idempotent."""
    if schema_complete(conn):
        return
    with conn.cursor() as cur:
        for ddl in _ddl():
            cur.execute(ddl)
    conn.commit()
    logger.info("kb_retire_status: soft-retire status on %s + kb_conflict (AD-S4-5)",
                ", ".join(STATUS_TABLES))


__all__ = ["CONFLICT_STATUSES", "ROW_STATUSES", "STATUS_TABLES", "apply_postgres",
           "schema_complete"]
