"""Migration: ``kb_chunk.doc_title`` — the document title is part of the LEXICAL index.

**Why (#2967 B10).** ``kb_chunk.tsv`` was generated over ``section_path || text``
only, so a subject named ONLY in the document title was invisible to the lexical
leg: "Chính sách khám sức khoẻ cho cấp quản lý 2026" is one table chunk whose body
never says "quản lý", and a question about "cán bộ quản lý" missed it. A generated
column cannot read ``kb_document``, so the title is copied onto the chunk (written by
``doc_ingest.write_chunks``; titles have no edit path after ingest) and the ``tsv``
expression is widened to ``doc_title || section_path || text``. The vector leg gets
the same head through ``chunk_pack.chunk_embedding_text`` (re-embed after deploy).

Steps (idempotent, lock-free probe first — shape of ``kb_chunk_status``):

1. ``ADD COLUMN IF NOT EXISTS doc_title TEXT NOT NULL DEFAULT ''``;
2. backfill from ``kb_document.title`` (rows that differ only);
3. ``ALTER COLUMN tsv SET EXPRESSION`` (PostgreSQL ≥ 17) — only when the stored
   expression does not already read ``doc_title``, so a re-run rewrites nothing.

Self-skips on a database with no KB layer.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_TABLE = "kb_chunk"

#: THE lexical index text of a chunk: title, breadcrumb, body (folded by
#: ``kb_unaccent``). Kept in step with ``chunk_pack.chunk_embedding_text``.
TSV_EXPRESSION = (
    "to_tsvector('simple'::regconfig, kb_unaccent("
    "coalesce(doc_title, '') || ' ' || coalesce(section_path, '') || ' ' || "
    "coalesce(text, '')))"
)

_BACKFILL = (
    "UPDATE kb_chunk c SET doc_title = d.title FROM kb_document d "
    "WHERE d.id = c.document_id AND c.doc_title IS DISTINCT FROM d.title"
)


def _cursor(conn: Any):
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _kb_base_present(conn: Any) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT to_regclass(%s) AS r", (f"public.{_TABLE}",))
        return cur.fetchone()["r"] is not None


def _state(conn: Any) -> tuple[bool, bool]:
    """(``doc_title`` column exists, ``tsv`` expression already reads it)."""
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
            "                WHERE table_schema = 'public' AND table_name = %s "
            "                  AND column_name = 'doc_title') AS col, "
            "       coalesce((SELECT pg_get_expr(d.adbin, d.adrelid) "
            "                   FROM pg_attrdef d JOIN pg_attribute a "
            "                     ON a.attrelid = d.adrelid AND a.attnum = d.adnum "
            "                  WHERE d.adrelid = to_regclass(%s) "
            "                    AND a.attname = 'tsv'), '') AS expr",
            (_TABLE, f"public.{_TABLE}"))
        row = cur.fetchone()
    return bool(row["col"]), "doc_title" in str(row["expr"] or "")


def schema_complete(conn: Any) -> bool:
    """Lock-free probe: KB layer absent, or column + widened ``tsv`` in place."""
    if not _kb_base_present(conn):
        return True
    has_col, widened = _state(conn)
    return has_col and widened


def apply_postgres(conn: Any) -> None:
    """Add ``kb_chunk.doc_title``, backfill it, widen ``tsv``. Idempotent."""
    if schema_complete(conn):
        return
    with conn.cursor() as cur:
        cur.execute(f"ALTER TABLE {_TABLE} ADD COLUMN IF NOT EXISTS doc_title "
                    "TEXT NOT NULL DEFAULT ''")
        cur.execute(_BACKFILL)
        backfilled = cur.rowcount
    _, widened = _state(conn)
    if not widened:
        with conn.cursor() as cur:
            cur.execute(f"ALTER TABLE {_TABLE} ALTER COLUMN tsv SET EXPRESSION AS "
                        f"({TSV_EXPRESSION})")
    conn.commit()
    logger.info("kb_chunk_title: doc_title ready (%s rows backfilled), tsv widened=%s",
                backfilled, not widened)


__all__ = ["TSV_EXPRESSION", "apply_postgres", "schema_complete"]
