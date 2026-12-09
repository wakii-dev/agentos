"""#2967 B10 — ``kb_chunk.doc_title`` (PG): written at ingest, read by the re-embed CLI.

Red without the migration (no column) and red when ingest stops writing the title.
The title stays OUT of ``tsv`` on purpose (see ``migrations/kb_chunk_title``).
"""
from __future__ import annotations

from services.runtime.migrations import kb_chunk_title
from services.tests.test_kb_faq_evidence import FAQ_Q, _fixture


def test_migration_is_idempotent(pg_conn):
    kb_chunk_title.apply_postgres(pg_conn)
    kb_chunk_title.apply_postgres(pg_conn)  # second run: no-op, no error
    assert kb_chunk_title.schema_complete(pg_conn)


def test_ingest_writes_the_document_title_on_every_chunk(pg_conn):
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT c.doc_title, d.title FROM kb_chunk c "
                    "JOIN kb_document d ON d.id = c.document_id WHERE c.id = %s",
                    (fx["chunk_id"],))
        row = cur.fetchone()
    assert row["title"] and row["doc_title"] == row["title"]
