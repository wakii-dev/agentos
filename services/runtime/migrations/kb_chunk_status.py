"""Migration: ``kb_chunk.status`` — soft-retire for migrated chunks (kb-v2-port AD-S4-3).

**Why.** v2 re-ingest REBUILDS a document's chunks (hard delete + re-create with new
ids). After an ETL pass, a migrated v3 chunk whose v2 row vanished and that no new v2
chunk succeeded (``etl_v2.succession``) would stay live in retrieval forever:
``kb_chunk`` had no soft-delete column, so ``--retire-missing`` (OQ-10) could only
report it. Rules §5.2 / ADR-0069 §5.3 forbid the ETL to delete, so the chunk gets the
same soft-retire posture as ``kb_document`` / ``kb_category``: ``status`` with a closed
vocabulary (:data:`CHUNK_STATUSES`), default ``active``. Every SERVING reader filters on
it through ONE predicate (``knowledge.kb_acl_predicates.chunk_servable``).

v3's own ingest is unchanged: ``doc_ingest`` still replaces a document's chunks on
re-ingest (derived index), and its new rows take the default ``active``.

Shape follows ``kb_category_wave4``: :func:`schema_complete` is a LOCK-FREE catalog
probe and :func:`apply_postgres` returns at once when it holds (``migrations.apply``
runs on every ``Store()``). Idempotent, safe on every boot, applies cleanly a second
time; self-skips on a database with no KB layer (no pgvector). Registered LAST in
``migrations._apply_all`` (after the v2 KB waves; it only alters ``kb_chunk``).
"""
from __future__ import annotations

import logging
from typing import Any

from .knowledge_policy_kb import _check, _in

logger = logging.getLogger(__name__)

#: ``kb_chunk.status`` vocabulary. ``archived`` = retired by the ETL because its v2
#: source row is gone (``--retire-missing``); never served, never deleted.
CHUNK_STATUSES: tuple[str, ...] = ("active", "archived")

_TABLE = "kb_chunk"
_CHECK = "kb_chunk_status_chk"


def _cursor(conn: Any):
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _ddl() -> list[str]:
    return [
        f"ALTER TABLE {_TABLE} ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active'",
        _check(_TABLE, _CHECK, f"status IN ({_in(CHUNK_STATUSES)})"),
        # Archived rows are the rare case: a partial index lets the retire/report path
        # find them without touching the (large) active set.
        f"CREATE INDEX IF NOT EXISTS idx_kb_chunk_archived ON {_TABLE} (document_id) "
        f"WHERE status <> 'active'",
    ]


def _kb_base_present(conn: Any) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT to_regclass(%s) AS r", (f"public.{_TABLE}",))
        return cur.fetchone()["r"] is not None


def schema_complete(conn: Any) -> bool:
    """Lock-free probe: KB layer absent, or the column + CHECK + index already exist."""
    if not _kb_base_present(conn):
        return True
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT (SELECT count(*) FROM information_schema.columns "
            "         WHERE table_schema = 'public' AND table_name = %s "
            "           AND column_name = 'status') "
            "     + (SELECT count(*) FROM pg_constraint WHERE conname = %s) "
            "     + (SELECT count(*) FROM pg_indexes WHERE indexname = "
            "        'idx_kb_chunk_archived') AS n",
            (_TABLE, _CHECK))
        return int(cur.fetchone()["n"]) == 3


def apply_postgres(conn: Any) -> None:
    """Add ``kb_chunk.status`` (+ CHECK + partial index). Idempotent."""
    if schema_complete(conn):
        return
    with conn.cursor() as cur:
        for ddl in _ddl():
            cur.execute(ddl)
    conn.commit()
    logger.info("kb_chunk_status: kb_chunk.status ready (AD-S4-3 soft-retire)")


__all__ = ["CHUNK_STATUSES", "apply_postgres", "schema_complete"]
