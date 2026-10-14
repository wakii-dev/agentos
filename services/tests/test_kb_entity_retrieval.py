"""T-6 (doc→doc supersede/amend relations) + T-7 (entity-aware retrieval) behaviour
on REAL PostgreSQL (``pg_conn``: cloned, fully-migrated DB, mock embeddings).

Mock vectors are hash-noise, so the recall assertions here are carried by the
FULL-TEXT leg: the gold document's chunk embedding is NULLed so the vector leg
cannot return it, and only entity-aware query expansion of the FTS leg can surface
it. That mirrors the real deployment, where the vector leg uses the e5 model the
test harness does not run.

Covers:
 * T-6 — ``doc_relations.extract_doc_references`` (precision), ``create_doc_relations``
   span-verified insert, idempotency, self-reference guard, entity-clash safety.
 * T-7 — ``entity_store.related_entity_ids`` 1–2 hop walk, ``expansion_terms`` alias
   ⇄ canonical + chain, ``hybrid_search`` recall lift, ACL/scope preserved on expanded
   candidates, and the ``ENTITY_EXPANSION_ENABLED`` kill-switch (OFF ⇒ base retrieval).
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import doc_relations, entity_store, hybrid
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.retrieve import KnowledgeRetriever

TENANT = "fptshop"
COLL = "policy"


# ── seeding helpers ──────────────────────────────────────────────────────────

def _scope(conn, tenant: str | None = TENANT, business_unit: str | None = None) -> int:
    label = f"{tenant or 'FRT'}·{business_unit or 'all'}"
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (tenant, business_unit, label))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, *, markdown: str, title: str, doc_code: str | None = None,
            scope_ids=None, audience=None) -> dict:
    return KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title=title, doc_code=doc_code,
        scope_ids=scope_ids if scope_ids is not None else [_scope(conn)],
        audience=audience if audience is not None else [{"kind": "all"}])


def _null_embeddings(conn, document_id: int) -> None:
    """Make a document invisible to the VECTOR leg so recall rides on FTS alone
    (``_VECTOR_SQL`` has ``AND c.embedding IS NOT NULL``)."""
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_chunk SET embedding = NULL WHERE document_id = %s", (document_id,))
    conn.commit()


def _search(conn, query: str, *, groups=(), roles=(), scope_ids=None) -> list[dict]:
    return KnowledgeRetriever(conn, TENANT).search(
        query, groups=list(groups), roles=list(roles), scope_ids=scope_ids)


def _doc_ids(hits) -> set[int]:
    return {int(h["document_id"]) for h in hits}


def _entity(conn, name: str, *, type: str = "van_ban", aliases=()) -> int:
    e = entity_store.ensure_entity(conn, TENANT, type=type, canonical_name=name,
                                   aliases=list(aliases))
    conn.commit()
    return int(e["id"])


def _relation(conn, subject_id: int, predicate: str, object_id: int,
              status: str = "published") -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_relation (tenant_id, subject_entity_id, predicate, "
            "    object_entity_id, evidence_span, status) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (TENANT, subject_id, predicate, object_id, "x", status))
        rid = int(cur.fetchone()["id"])
    conn.commit()
    return rid


# ══════════════════════════ T-6 : doc relations ══════════════════════════════

class TestExtractDocReferences:
    def test_detects_supersede_and_amend_with_code(self):
        refs = doc_relations.extract_doc_references(
            "Quy định này thay thế Quyết định QĐ-OLD-01 và sửa đổi Thông tư TT-2025-09.")
        by_pred = {r.predicate: r for r in refs}
        assert set(by_pred) == {"thay_the", "sua_doi"}
        assert by_pred["thay_the"].code == "QĐ-OLD-01"
        assert "thay thế" in by_pred["thay_the"].span
        assert by_pred["sua_doi"].code == "TT-2025-09"

    def test_no_reference_without_a_document_code(self):
        # "thay thế" in a hiring context, no document code ⇒ no relation (precision).
        assert doc_relations.extract_doc_references(
            "Công ty tuyển người thay thế nhân sự đã nghỉ việc.") == []

    def test_dedups_repeated_citation(self):
        refs = doc_relations.extract_doc_references(
            "… thay thế QĐ-OLD-01 … Lần nữa, thay thế QĐ-OLD-01 có hiệu lực.")
        assert len([r for r in refs if r.predicate == "thay_the"]) == 1


class TestCreateDocRelations:
    def test_creates_span_verified_relation_between_doc_entities(self, pg_conn):
        _ingest(pg_conn, title="QĐ cũ", doc_code="QĐ-OLD-01",
                markdown="Quyết định cũ về nghỉ phép.")
        new = _ingest(pg_conn, title="QĐ mới", doc_code="QĐ-NEW-02",
                      markdown="Quyết định này thay thế Quyết định QĐ-OLD-01 kể từ hôm nay.")
        out = doc_relations.create_doc_relations(pg_conn, TENANT, new["document_id"])
        pg_conn.commit()
        assert out["admitted"] == 1 and out["refused"] == 0
        with pg_conn.cursor() as cur:
            cur.execute(
                "SELECT r.predicate, r.evidence_span, s.canonical_name subj, o.canonical_name obj "
                "FROM kb_relation r JOIN kb_entity s ON s.id = r.subject_entity_id "
                "JOIN kb_entity o ON o.id = r.object_entity_id "
                "WHERE r.source_document_id = %s", (new["document_id"],))
            row = cur.fetchone()
        assert row["predicate"] == "thay_the"
        assert row["subj"] == "QĐ-NEW-02" and row["obj"] == "QĐ-OLD-01"
        assert "thay thế" in row["evidence_span"]

    def test_idempotent_on_reingest(self, pg_conn):
        new = _ingest(pg_conn, title="QĐ mới", doc_code="QĐ-NEW-03",
                      markdown="Văn bản này thay thế QĐ-OLD-03 từ nay.")
        first = doc_relations.create_doc_relations(pg_conn, TENANT, new["document_id"])
        pg_conn.commit()
        second = doc_relations.create_doc_relations(pg_conn, TENANT, new["document_id"])
        pg_conn.commit()
        assert first["admitted"] == 1
        assert second["admitted"] == 0 and second["skipped_existing"] == 1
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) n FROM kb_relation WHERE source_document_id = %s",
                        (new["document_id"],))
            assert int(cur.fetchone()["n"]) == 1

    def test_never_self_supersede(self, pg_conn):
        new = _ingest(pg_conn, title="QĐ tự trỏ", doc_code="QĐ-SELF-01",
                      markdown="Quyết định này thay thế QĐ-SELF-01 bản trước.")
        out = doc_relations.create_doc_relations(pg_conn, TENANT, new["document_id"])
        pg_conn.commit()
        assert out["admitted"] == 0
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) n FROM kb_relation WHERE source_document_id = %s",
                        (new["document_id"],))
            assert int(cur.fetchone()["n"]) == 0

    def test_entity_clash_on_object_is_skipped_never_merged(self, pg_conn):
        # Two van_ban entities share an alias equal to the referenced code ⇒ ambiguous.
        _entity(pg_conn, "QĐ-DUP-A", aliases=["QĐ-DUP-01"])
        _entity(pg_conn, "QĐ-DUP-B", aliases=["QĐ-DUP-01"])
        new = _ingest(pg_conn, title="QĐ mới", doc_code="QĐ-NEW-09",
                      markdown="Quyết định này thay thế QĐ-DUP-01 kể từ hôm nay.")
        out = doc_relations.create_doc_relations(pg_conn, TENANT, new["document_id"])
        pg_conn.commit()
        assert out["admitted"] == 0 and out["refused"] == 1  # clash ⇒ refused, no crash
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) n FROM kb_relation WHERE source_document_id = %s",
                        (new["document_id"],))
            assert int(cur.fetchone()["n"]) == 0


# ══════════════════════════ T-7 : entity-aware retrieval ═════════════════════

class TestRelatedEntityIds:
    def test_walks_supersede_chain_within_hop_budget(self, pg_conn):
        a = _entity(pg_conn, "QĐ-A")
        b = _entity(pg_conn, "QĐ-B")
        c = _entity(pg_conn, "QĐ-C")
        _relation(pg_conn, a, "thay_the", b)   # A supersedes B
        _relation(pg_conn, b, "thay_the", c)   # B supersedes C
        one = entity_store.related_entity_ids(
            pg_conn, TENANT, [a], predicates=["thay_the"], max_hops=1)
        two = entity_store.related_entity_ids(
            pg_conn, TENANT, [a], predicates=["thay_the"], max_hops=2)
        assert set(one) == {b}                 # 1 hop (undirected): A↔B
        assert set(two) == {b, c}              # 2 hops reaches the chain tail

    def test_only_published_relations_and_known_predicates(self, pg_conn):
        a = _entity(pg_conn, "QĐ-P1")
        b = _entity(pg_conn, "QĐ-P2")
        _relation(pg_conn, a, "thay_the", b, status="retracted")
        assert entity_store.related_entity_ids(
            pg_conn, TENANT, [a], predicates=["thay_the"], max_hops=2) == []
        # an unknown predicate is dropped (closed vocab) ⇒ nothing to walk
        assert entity_store.related_entity_ids(
            pg_conn, TENANT, [a], predicates=["lam_viec_tai"], max_hops=2) == []


class TestExpansionTerms:
    def test_alias_resolves_to_canonical_and_aliases(self, pg_conn):
        _entity(pg_conn, "Giám đốc điều hành", type="chuc_danh", aliases=["GĐĐH"])
        terms = entity_store.expansion_terms(pg_conn, TENANT, "GĐĐH là ai trong công ty")
        assert "Giám đốc điều hành" in terms and "GĐĐH" in terms

    def test_includes_supersede_chain_neighbour(self, pg_conn):
        a = _entity(pg_conn, "QĐ-EXP-A")
        b = _entity(pg_conn, "QĐ-EXP-B")
        _relation(pg_conn, a, "thay_the", b)
        terms = entity_store.expansion_terms(pg_conn, TENANT, "Nội dung của QĐ-EXP-A là gì")
        assert "QĐ-EXP-A" in terms and "QĐ-EXP-B" in terms

    def test_empty_when_no_entity_named(self, pg_conn):
        _entity(pg_conn, "Giám đốc điều hành", type="chuc_danh", aliases=["GĐĐH"])
        assert entity_store.expansion_terms(pg_conn, TENANT, "quy trình nghỉ phép năm") == []


class TestHybridSearchExpansion:
    """The recall proof: a gold doc reachable ONLY via alias→canonical expansion of
    the FTS leg (its vector embedding is NULLed)."""

    GOLD_BODY = "Giám đốc điều hành chịu trách nhiệm toàn bộ hoạt động của công ty."
    # Only the alias + a non-body word ⇒ base FTS cannot match the body.
    QUESTION = "GĐĐH là ai"

    def _seed_gold(self, pg_conn, *, audience=None):
        _entity(pg_conn, "Giám đốc điều hành", type="chuc_danh", aliases=["GĐĐH"])
        gold = _ingest(pg_conn, title="Chức năng GĐĐH", doc_code="QĐ-CEO-01",
                       markdown=self.GOLD_BODY, audience=audience)
        _null_embeddings(pg_conn, gold["document_id"])
        return int(gold["document_id"])

    def test_expansion_adds_gold_doc_that_base_fts_misses(self, pg_conn):
        gold = self._seed_gold(pg_conn)
        # Base retrieval (kill-switch OFF): alias not in body, embedding NULL ⇒ missed.
        hybrid.ENTITY_EXPANSION_ENABLED = False
        try:
            base = _search(pg_conn, self.QUESTION)
        finally:
            hybrid.ENTITY_EXPANSION_ENABLED = True
        assert gold not in _doc_ids(base)
        # With expansion ON: alias → canonical "Giám đốc điều hành" lexical terms ⇒ found.
        assert gold in _doc_ids(_search(pg_conn, self.QUESTION))

    def test_expansion_preserves_audience_acl(self, pg_conn):
        # Gold is HR-only; an asker without the hr group must NOT see it even though
        # the expansion term matches the body (ACL stays in _FILTERS).
        gold = self._seed_gold(pg_conn, audience=[{"kind": "group", "value": "hr"}])
        assert gold not in _doc_ids(_search(pg_conn, self.QUESTION, groups=[], roles=[]))
        assert gold in _doc_ids(_search(pg_conn, self.QUESTION, groups=["hr"]))

    def test_expansion_preserves_scope_filter(self, pg_conn):
        _entity(pg_conn, "Giám đốc điều hành", type="chuc_danh", aliases=["GĐĐH"])
        s_ict = _scope(pg_conn, TENANT, "ict")
        s_dm = _scope(pg_conn, TENANT, "dien_may")
        gold = _ingest(pg_conn, title="Chức năng GĐĐH", doc_code="QĐ-CEO-02",
                       markdown=self.GOLD_BODY, scope_ids=[s_ict])
        _null_embeddings(pg_conn, gold["document_id"])
        # Expansion matches the body, but a scope filter the doc is not in excludes it.
        assert int(gold["document_id"]) not in _doc_ids(
            _search(pg_conn, self.QUESTION, scope_ids=[s_dm]))
        assert int(gold["document_id"]) in _doc_ids(
            _search(pg_conn, self.QUESTION, scope_ids=[s_ict]))

    def test_base_query_unaffected_when_no_entity(self, pg_conn):
        # A normal question still works with expansion ON and no entity resolved
        # (byte-identical base path): the doc matches on its own words.
        doc = _ingest(pg_conn, title="Nghỉ phép", doc_code="QĐ-LEAVE-01",
                      markdown="Nhân viên được nghỉ 12 ngày phép hằng năm.")
        assert int(doc["document_id"]) in _doc_ids(_search(pg_conn, "nghỉ phép hằng năm"))
