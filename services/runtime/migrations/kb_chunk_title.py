"""Migration: ``kb_chunk.doc_title`` — the document title a chunk is EMBEDDED with.

**Why (#2967 B10).** A chunk was embedded as ``section_path + body`` only, so a subject
named ONLY in the document title was invisible to the vector leg: "Chính sách khám
sức khoẻ cho cấp quản lý 2026" is one table chunk whose body never says "quản lý".
``chunk_pack.chunk_embedding_text`` now leads with the title; the re-embed CLI must
compose the same text from the row alone, so the title is copied onto the chunk
(written by ``doc_ingest.write_chunks``; titles have no edit path after ingest).

**Not in the lexical index, on purpose (measured).** Widening the generated ``tsv``
with the title — ranked, or matched-only at weight 0 — let a document's short header
chunk ("Quyết định số … của Khối Zeta.") pass the lexical leg's min-should-match on
the title's words and head the pool: ``test_kb_golden_synth`` scope_accuracy fell
1.0 → 0.79. ``tsv`` stays ``section_path || text``.

Steps (idempotent, lock-free probe first — shape of ``kb_chunk_status``):
``ADD COLUMN IF NOT EXISTS doc_title TEXT NOT NULL DEFAULT ''``, then backfill from
``kb_document.title`` (rows that differ only). Self-skips without the KB layer.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_TABLE = "kb_chunk"

_BACKFILL = (
    "UPDATE kb_chunk c SET doc_title = d.title FROM kb_document d "
    "WHERE d.id = c.document_id AND c.doc_title IS DISTINCT FROM d.title"
)


def _cursor(conn: Any):
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def schema_complete(conn: Any) -> bool:
    """Lock-free probe: KB layer absent, or the column already exists."""
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT to_regclass(%s) IS NULL "
            "    OR EXISTS (SELECT 1 FROM information_schema.columns "
            "                WHERE table_schema = 'public' AND table_name = %s "
            "                  AND column_name = 'doc_title') AS done",
            (f"public.{_TABLE}", _TABLE))
        return bool(cur.fetchone()["done"])


def apply_postgres(conn: Any) -> None:
    """Add ``kb_chunk.doc_title`` and backfill it. Idempotent."""
    if schema_complete(conn):
        return
    with conn.cursor() as cur:
        cur.execute(f"ALTER TABLE {_TABLE} ADD COLUMN IF NOT EXISTS doc_title "
                    "TEXT NOT NULL DEFAULT ''")
        cur.execute(_BACKFILL)
        backfilled = cur.rowcount
    conn.commit()
    logger.info("kb_chunk_title: kb_chunk.doc_title ready (%s rows backfilled)", backfilled)


__all__ = ["apply_postgres", "schema_complete"]
