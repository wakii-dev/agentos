"""Migration: ``kb_tenant_vocabulary`` — the tenant's own capitalised wording as DATA (R-9).

**Why.** ``ai/redactor.py`` treats every run of ≥ 2 capitalised words as a person's name,
so a question about "Vũng Tàu" or the programme "Giới Thiệu Người Tài" reached the
composer as ``«NAME_1»`` while the passages kept the real words — the model could not
connect them (spec ``kb-learning-loop`` RCA group "Redaction", 10 questions). The fix
is a vocabulary the redactor CONSULTS for its name heuristic only: multi-word
capitalised spans that occur verbatim in the tenant's own documents. Written by
:mod:`services.runtime.knowledge.tenant_vocabulary` at ingest (and by its backfill),
read through the same module (cached, fail-closed to empty).

Shape notes that outlive this file:

* One row per ``(tenant_id, document_id, term_folded)``. The READ joins
  ``kb_document`` through the shared serving predicate, so a term counts only while a
  document that contains it is live — retiring/superseding a document drops its terms
  with no extra writer.
* ``status`` ∈ :data:`STATUSES`: ``active`` (counts) · ``stale`` (the document's text
  no longer contains it — set by a re-index, never deleted) · ``removed`` (an admin
  decision that must STICK: one ``removed`` row for a ``(tenant, term)`` suppresses
  the term for the whole tenant, and a re-index never revives it).
* ``term_folded`` is :func:`services.runtime.ai.kb_scope.fold` of the span (the one
  fold authority the entity gazetteer also uses).

Idempotent (``IF NOT EXISTS`` / catalog-guarded CHECK + policy); :func:`schema_complete`
is a lock-free probe so the every-boot run is a no-op; self-skips without the KB layer
(no pgvector). RLS posture = ``kb_category_suggestion``: ENABLE (not FORCE), a row
belongs to one tenant.
"""
from __future__ import annotations

import logging
from typing import Any

from .knowledge_policy_kb import _check, _in

logger = logging.getLogger(__name__)

TABLE = "kb_tenant_vocabulary"
#: ``kb_tenant_vocabulary.status`` vocabulary (see module docstring).
STATUSES: tuple[str, ...] = ("active", "stale", "removed")
#: Where in the document the span was seen (audit only; every source counts the same).
SOURCES: tuple[str, ...] = ("title", "heading", "body")
_CHECKS = ("kb_tenant_vocabulary_status_chk", "kb_tenant_vocabulary_source_chk")
_KB_BASE = "kb_document"


def _cursor(conn: Any):
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _ddl() -> list[str]:
    return [
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            id           BIGSERIAL PRIMARY KEY,
            tenant_id    TEXT NOT NULL,
            document_id  BIGINT NOT NULL REFERENCES kb_document(id),
            term_folded  TEXT NOT NULL,
            surface      TEXT NOT NULL,
            source       TEXT NOT NULL DEFAULT 'body',
            status       TEXT NOT NULL DEFAULT 'active',
            created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT kb_tenant_vocabulary_term_chk CHECK (btrim(term_folded) <> ''),
            UNIQUE (tenant_id, document_id, term_folded)
        )
        """,
        _check(TABLE, _CHECKS[0], f"status IN ({_in(STATUSES)})"),
        _check(TABLE, _CHECKS[1], f"source IN ({_in(SOURCES)})"),
        # The read: (tenant, status) → join document; the sticky-removal anti-join.
        f"CREATE INDEX IF NOT EXISTS idx_kb_tenant_vocabulary_read "
        f"ON {TABLE} (tenant_id, status, term_folded)",
        f"CREATE INDEX IF NOT EXISTS idx_kb_tenant_vocabulary_doc ON {TABLE} (document_id)",
        f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY",
        f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = '{TABLE}'
                             AND policyname = 'kb_tenant_vocabulary_tenant') THEN
                CREATE POLICY kb_tenant_vocabulary_tenant ON {TABLE}
                    USING (tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """,
    ]


def _present(conn: Any, regclass: str) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT to_regclass(%s) AS r", (f"public.{regclass}",))
        return cur.fetchone()["r"] is not None


def schema_complete(conn: Any) -> bool:
    """Lock-free probe: KB layer absent, or table + both CHECKs + RLS policy exist."""
    if not _present(conn, _KB_BASE):
        return True
    if not _present(conn, TABLE):
        return False
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT (SELECT count(*) FROM pg_constraint WHERE conname = ANY(%s)) "
            "     + (SELECT count(*) FROM pg_policies WHERE tablename = %s "
            "          AND policyname = 'kb_tenant_vocabulary_tenant') AS n",
            (list(_CHECKS), TABLE))
        return int(cur.fetchone()["n"]) == 3


def apply_postgres(conn: Any) -> None:
    """Create ``kb_tenant_vocabulary`` (+ CHECKs, indexes, RLS). Idempotent."""
    if schema_complete(conn):
        return
    with conn.cursor() as cur:
        for ddl in _ddl():
            cur.execute(ddl)
    conn.commit()
    logger.info("kb_tenant_vocabulary: table ready (kb-learning-loop R-9)")


__all__ = ["SOURCES", "STATUSES", "TABLE", "apply_postgres", "schema_complete"]
