"""#2967 B10 — ``kb_chunk.tsv`` indexes the document title (PG; red without the migration).

A one-chunk table document names its subject ("quản lý") only in its title, so the
lexical leg must see the title, not only ``section_path || text``.
"""
from __future__ import annotations

from services.runtime.migrations import kb_chunk_title
from services.tests.test_kb_faq_evidence import FAQ_Q, _fixture


def test_migration_is_idempotent_and_widens_tsv(pg_conn):
    kb_chunk_title.apply_postgres(pg_conn)
    kb_chunk_title.apply_postgres(pg_conn)  # second run: no-op, no error
    assert kb_chunk_title.schema_complete(pg_conn)


def test_title_word_is_in_the_chunk_tsv(pg_conn):
    kb_chunk_title.apply_postgres(pg_conn)
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_chunk SET doc_title = %s WHERE id = %s",
                    ("Chính sách khám sức khoẻ cho cấp quản lý", fx["chunk_id"]))
        cur.execute("SELECT tsv @@ to_tsquery('simple', 'quan & ly') AS hit "
                    "FROM kb_chunk WHERE id = %s", (fx["chunk_id"],))
        assert cur.fetchone()["hit"] is True
    pg_conn.rollback()
