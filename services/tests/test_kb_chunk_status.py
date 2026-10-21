"""AD-S4-3 — ``kb_chunk.status``: an ETL-retired (archived) chunk is never served.

Rules §5.2 forbid the ETL to delete, so a migrated chunk whose v2 source row vanished is
soft-retired (``status='archived'``) and every SERVING reader filters it out through ONE
predicate (``kb_acl_predicates.chunk_servable``). Each test is red when its reader stops
composing that predicate; the migration test is red when the column/CHECK/index go.
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.ai import answer_cache
from services.runtime.ai import kb_answer_router as router
from services.runtime.ai import kb_faq_evidence as evidence
from services.runtime.ai import kb_synonym_mining
from services.runtime.knowledge import hybrid
from services.runtime.knowledge.ingest import _embed_text
from services.runtime.knowledge.kb_acl_predicates import KB_ACL_PREDICATES, chunk_servable
from services.runtime.migrations import kb_chunk_status
from services.tests.test_kb_faq_evidence import (
    FAQ_Q,
    FAQ_SPAN,
    GROUPS,
    ROLES,
    TENANT,
    _fixture,
)


def _archive(conn, chunk_id: int) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_chunk SET status = 'archived' WHERE id = %s", (chunk_id,))


# ── migration ────────────────────────────────────────────────────────────────


def test_migration_is_idempotent_and_constrains_the_vocabulary(pg_conn):
    kb_chunk_status.apply_postgres(pg_conn)
    kb_chunk_status.apply_postgres(pg_conn)  # second run: no-op, no error
    assert kb_chunk_status.schema_complete(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT column_default, is_nullable FROM information_schema.columns "
                    "WHERE table_name = 'kb_chunk' AND column_name = 'status'")
        row = cur.fetchone()
    assert row["is_nullable"] == "NO" and "active" in row["column_default"]
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute("UPDATE kb_chunk SET status = 'deleted' WHERE id = %s",
                        (fx["chunk_id"],))
    pg_conn.rollback()


# ── the ONE predicate ────────────────────────────────────────────────────────


def test_the_visibility_fragment_carries_the_chunk_status_rule():
    assert chunk_servable("c") in KB_ACL_PREDICATES
    with pytest.raises(ValueError):
        chunk_servable("c; DROP")


# ── serving readers ──────────────────────────────────────────────────────────


def _search(conn) -> list[int]:
    hits = hybrid.hybrid_search(
        conn, tenant_id=TENANT, query_text=FAQ_SPAN,
        query_vector=_embed_text(FAQ_SPAN, kind="query"),
        groups=GROUPS, roles=ROLES, top_n=20)
    return [int(h["chunk_id"]) for h in hits]


def test_an_archived_chunk_is_never_retrieved(pg_conn):
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    assert fx["chunk_id"] in _search(pg_conn)
    _archive(pg_conn, fx["chunk_id"])
    assert fx["chunk_id"] not in _search(pg_conn)


def test_an_archived_chunk_is_never_pinned_as_faq_evidence(pg_conn):
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    faq = router.FaqHit(
        id=fx["faq_id"], question=FAQ_Q, answer=FAQ_SPAN, score=0.99,
        document_id=fx["document_id"], doc_code="QĐ-2026-015", title="Nghỉ phép",
        section_path="Điều 5", effective_from=None, owner_contact="",
        section_id=fx["section_id"])
    assert [h["chunk_id"] for h in evidence.pinned_hits(pg_conn, TENANT, faq)] == [
        fx["chunk_id"]]
    _archive(pg_conn, fx["chunk_id"])
    assert evidence.pinned_hits(pg_conn, TENANT, faq) == []


def test_an_archived_chunk_is_never_cache_evidence(pg_conn):
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    stamped = answer_cache.fetch_chunk_versions(pg_conn, TENANT, [fx["chunk_id"]])
    assert len(stamped) == 1 and answer_cache._versions_current(pg_conn, TENANT, stamped)
    _archive(pg_conn, fx["chunk_id"])
    assert answer_cache.fetch_chunk_versions(pg_conn, TENANT, [fx["chunk_id"]]) == []
    assert not answer_cache._versions_current(pg_conn, TENANT, stamped), "stale entry served"


def test_an_archived_chunk_is_not_mining_corpus(pg_conn):
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_chunk SET status = 'archived' WHERE document_id = %s",
                    (fx["document_id"],))
    window = kb_synonym_mining.corpus_window(pg_conn, TENANT, document_id=fx["document_id"])
    assert window["chunks"] == 0 and window["documents"] == []


@pytest.mark.parametrize("path", ["_knowledge_pgvector", "_knowledge_brute_force"])
def test_an_archived_chunk_is_never_a_vector_backend_hit(pg_conn, path):
    from services.runtime.knowledge.vector_backend import PgVectorBackend

    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    backend = PgVectorBackend(pg_conn)
    qvec = _embed_text(FAQ_SPAN, kind="query")

    def ids():
        return [int(h.id) for h in getattr(backend, path)(TENANT, qvec, None, 50)]

    assert fx["chunk_id"] in ids()
    _archive(pg_conn, fx["chunk_id"])
    assert fx["chunk_id"] not in ids()
