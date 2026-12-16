"""T-3/T-4 (spec kb-policy-chatbot) on REAL PostgreSQL: structured ingest + hybrid
retrieval + ACL/lifecycle + the ``knowledge.search`` tool + the ingest activity.

Runs on the PG fidelity lane (``pg_conn``: cloned, fully-migrated DB) with the mock
embedding backend (conftest sets ``AGENTOS_EMBEDDING_BACKEND=mock``). Mock vectors
are hash-noise, so the *vector* leg here only proves plumbing/ranking mechanics —
the lexical assertions (R-05 "mã văn bản / số điều") are carried by the FTS leg,
which is exactly the recall gap vector search has.

Covers: R-01 (ingest, dedup, failed status), R-02 (supersede / archived / expired
never retrieved), R-03 (audience fail-closed, group+role, tenant isolation),
R-04 (section_path + page_from on chunks), R-05 (hybrid + RRF determinism),
R-11 (tool descriptor + handler identity), R-17 (scope required + scope filter),
TD-0198 (tenant-scoped object key).
"""
from __future__ import annotations

import asyncio
import io
from types import SimpleNamespace

import pytest

from services.runtime.knowledge import ingest as ingest_mod
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.object_keys import ObjectKeyError, kb_object_key
from services.runtime.knowledge.retrieve import KnowledgeRetriever

T1 = "fptshop"
T2 = "long_chau"
COLL = "policy"

POLICY_DOC = """Quyết định số QĐ-2026-015 về chế độ nghỉ phép năm.

Chương II
Chế độ nghỉ

Điều 5. Nghỉ phép hằng năm
1. Nhân viên được nghỉ 12 ngày phép mỗi năm.
2. Nhân viên có 5 năm công tác liên tục được cộng thêm 1 ngày phép.

Điều 6. Thủ tục đăng ký
Nhân viên gửi đơn trước 3 ngày làm việc cho quản lý trực tiếp.
"""

TRAVEL_DOC = """Quy định công tác phí QĐ-2026-099.

Điều 1. Mức khoán công tác phí
Nhân viên đi công tác tỉnh được khoán 450.000 đồng mỗi ngày.
"""


# ── helpers ──────────────────────────────────────────────────────────────────

def _scope(conn, tenant: str | None, business_unit: str | None = None) -> int:
    label = f"{tenant or 'FRT'}·{business_unit or 'all'}"
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (tenant, business_unit, label),
        )
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, tenant: str, *, markdown: str = POLICY_DOC, title: str = "Quy định nghỉ phép",
            scope_ids=None, audience=None, **kwargs):
    ingestor = KnowledgeIngestor(conn, tenant)
    return ingestor.ingest_document(
        collection_name=kwargs.pop("collection_name", COLL), markdown=markdown, title=title,
        scope_ids=scope_ids if scope_ids is not None else [_scope(conn, tenant)],
        audience=audience if audience is not None else [{"kind": "all"}], **kwargs,
    )


def _search(conn, tenant: str, query: str, *, groups=(), roles=(), **kwargs):
    return KnowledgeRetriever(conn, tenant).search(
        query, groups=list(groups), roles=list(roles), **kwargs)


def _doc(conn, document_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM kb_document WHERE id=%s", (document_id,))
        return dict(cur.fetchone())


def _set_status(conn, document_id: int, status: str) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET status=%s WHERE id=%s", (status, document_id))
    conn.commit()


def _chunks(conn, document_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM kb_chunk WHERE document_id=%s ORDER BY ord", (document_id,))
        return [dict(r) for r in cur.fetchall()]


# ── T-3 ingest ───────────────────────────────────────────────────────────────

class TestIngestDocument:
    def test_requires_scope_ids(self, pg_conn):
        """R-17 / ADR-0054: content without applicability must never become ready."""
        with pytest.raises(ValueError, match="phạm vi áp dụng"):
            _ingest(pg_conn, T1, scope_ids=[])
        # None is just as invalid as [] — call the method directly to bypass the
        # helper's default-scope convenience.
        with pytest.raises(ValueError, match="phạm vi áp dụng"):
            KnowledgeIngestor(pg_conn, T1).ingest_document(
                collection_name=COLL, markdown=POLICY_DOC, title="x", scope_ids=None,
                audience=[{"kind": "all"}],
            )
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM kb_document")
            assert cur.fetchone()["n"] == 0

    def test_writes_document_sections_chunks(self, pg_conn):
        out = _ingest(pg_conn, T1, doc_code="QĐ-2026-015", mime_type="text/markdown",
                      owner_contact="phongnhansu@example.com")
        assert out["skipped"] is False
        assert out["status"] == "ready"
        assert out["section_count"] >= 4 and out["chunk_count"] >= 4
        doc = _doc(pg_conn, out["document_id"])
        assert doc["status"] == "ready"
        assert doc["doc_code"] == "QĐ-2026-015"
        assert doc["error_code"] is None
        assert doc["owner_contact"] == "phongnhansu@example.com"
        # R-04: every chunk carries a citable section path + its section row.
        rows = _chunks(pg_conn, out["document_id"])
        paths = {r["section_path"] for r in rows}
        assert "Chương II › Điều 5" in paths  # R-8 (v2 chunk_pack): cited at the ARTICLE level
        assert all(r["section_id"] is not None for r in rows)
        assert all(r["embedding"] is not None for r in rows)
        assert all(r["tsv"] is not None for r in rows)

    def test_page_from_from_markers(self, pg_conn):
        md = "<!-- page: 7 -->\nĐiều 9. Trang bảy\nnội dung điều chín"
        out = _ingest(pg_conn, T1, markdown=md, title="Có số trang")
        assert {r["page_from"] for r in _chunks(pg_conn, out["document_id"])} == {7}

    def test_audience_and_applicability_rows(self, pg_conn):
        scope = _scope(pg_conn, T1, "ict")
        out = _ingest(pg_conn, T1, scope_ids=[scope],
                      audience=[{"kind": "group", "value": "hr"}, {"kind": "role", "value": "kb.admin"}])
        with pg_conn.cursor() as cur:
            cur.execute("SELECT kind, value FROM kb_document_audience WHERE document_id=%s "
                        "ORDER BY kind, value", (out["document_id"],))
            assert [(r["kind"], r["value"]) for r in cur.fetchall()] == [
                ("group", "hr"), ("role", "kb.admin")]
            cur.execute("SELECT scope_id FROM kb_applicability WHERE subject_kind='document' "
                        "AND subject_id=%s", (out["document_id"],))
            assert [r["scope_id"] for r in cur.fetchall()] == [scope]

    def test_empty_audience_writes_no_rows_fail_closed(self, pg_conn):
        out = _ingest(pg_conn, T1, audience=[])
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM kb_document_audience WHERE document_id=%s",
                        (out["document_id"],))
            assert cur.fetchone()["n"] == 0

    def test_invalid_audience_kind_rejected(self, pg_conn):
        with pytest.raises(ValueError, match="audience.kind"):
            _ingest(pg_conn, T1, audience=[{"kind": "everyone"}])

    def test_dedup_same_content_in_collection(self, pg_conn):
        first = _ingest(pg_conn, T1)
        second = _ingest(pg_conn, T1)
        assert second["skipped"] is True
        # Points at the document already holding this content (admin UI shows it;
        # the ingest job becomes terminal 'duplicate' instead of hanging).
        assert second["document_id"] == first["document_id"]
        assert second["status"] == "duplicate"
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM kb_document WHERE id=%s", (first["document_id"],))
            assert cur.fetchone()["n"] == 1

    def test_failed_status_and_reraise_on_embedding_error(self, pg_conn, monkeypatch):
        def _boom(*_a, **_kw):
            raise RuntimeError("embedding backend down")

        monkeypatch.setattr(ingest_mod, "_embed_batch", _boom)
        with pytest.raises(RuntimeError, match="embedding backend down"):
            _ingest(pg_conn, T1)
        pg_conn.commit()
        with pg_conn.cursor() as cur:
            cur.execute("SELECT id, status, error_code FROM kb_document ORDER BY id DESC LIMIT 1")
            row = dict(cur.fetchone())
        assert row["status"] == "failed"
        assert row["error_code"] == "RuntimeError"
        assert _chunks(pg_conn, row["id"]) == []

    def test_legacy_ingest_still_works(self, pg_conn):
        """The pre-KB caller contract must not change (D-1: upgrade, don't fork)."""
        out = KnowledgeIngestor(pg_conn, T1).ingest("legacy", "Python is a language")
        assert out["skipped"] is False and out["chunk_count"] >= 1
        hits = KnowledgeRetriever(pg_conn, T1).retrieve("Python language")
        assert hits and "rerank_score" in hits[0]


class TestRetryResume:
    """A Temporal retry of the SAME upload (same object_key) must resume the row
    the killed attempt left in ``processing`` — never report it as a duplicate of
    itself (incident 2026-10-09: two Q&A workbooks stuck ``processing``)."""

    KEY = "kb/t1/u-retry/qa.md"

    def test_retry_resumes_a_processing_row(self, pg_conn):
        first = _ingest(pg_conn, T1, object_key=self.KEY)
        doc_id = first["document_id"]
        _set_status(pg_conn, doc_id, "processing")  # simulate a kill after insert
        again = _ingest(pg_conn, T1, object_key=self.KEY)
        assert again["status"] == "ready" and again["document_id"] == doc_id
        assert _doc(pg_conn, doc_id)["status"] == "ready"
        # partial children were replaced, not duplicated
        assert len(_chunks(pg_conn, doc_id)) == first["chunk_count"]

    def test_retry_after_success_is_idempotent(self, pg_conn):
        first = _ingest(pg_conn, T1, object_key=self.KEY)
        again = _ingest(pg_conn, T1, object_key=self.KEY)
        assert again["status"] == "ready" and again["document_id"] == first["document_id"]
        assert again["skipped"] is True

    def test_other_upload_with_same_content_is_still_a_duplicate(self, pg_conn):
        _ingest(pg_conn, T1, object_key=self.KEY)
        other = _ingest(pg_conn, T1, object_key="kb/t1/u-other/qa.md")
        assert other["status"] == "duplicate"


class TestSupersede:
    def test_by_supersedes_id(self, pg_conn):
        old = _ingest(pg_conn, T1)
        new = _ingest(pg_conn, T1, markdown=POLICY_DOC + "\nĐiều 7. Bổ sung\nnội dung mới",
                      supersedes_id=old["document_id"])
        assert new["superseded_ids"] == [old["document_id"]]
        assert _doc(pg_conn, old["document_id"])["status"] == "superseded"
        assert _doc(pg_conn, new["document_id"])["supersedes_id"] == old["document_id"]

    def test_by_source_and_external_id(self, pg_conn):
        old = _ingest(pg_conn, T1, source_id=11, external_id="QMS-77")
        new = _ingest(pg_conn, T1, markdown=POLICY_DOC + "\nĐiều 8. Phiên bản 2",
                      source_id=11, external_id="QMS-77")
        assert new["superseded_ids"] == [old["document_id"]]
        assert _doc(pg_conn, old["document_id"])["status"] == "superseded"

    def test_external_id_match_requires_same_source(self, pg_conn):
        old = _ingest(pg_conn, T1, source_id=11, external_id="QMS-77")
        new = _ingest(pg_conn, T1, markdown=TRAVEL_DOC, source_id=12, external_id="QMS-77")
        assert new["superseded_ids"] == []
        assert _doc(pg_conn, old["document_id"])["status"] == "ready"

    def test_never_crosses_tenant(self, pg_conn):
        other = _ingest(pg_conn, T2)
        mine = _ingest(pg_conn, T1, supersedes_id=other["document_id"])
        assert mine["superseded_ids"] == []
        assert _doc(pg_conn, other["document_id"])["status"] == "ready"


# ── T-4 hybrid retrieval ─────────────────────────────────────────────────────

class TestHybridRetrieval:
    def test_hit_shape(self, pg_conn):
        out = _ingest(pg_conn, T1, doc_code="QĐ-2026-015", effective_from="2026-01-01")
        hits = _search(pg_conn, T1, "nghỉ phép hằng năm")
        assert hits
        hit = hits[0]
        assert set(hit) == {
            "chunk_id", "document_id", "text", "section_path", "page_from", "doc_code",
            "title", "tenant_id", "effective_from", "effective_to", "score", "metadata",
            "vector_rank", "fts_rank", "vector_score", "fts_score", "scope_ids",
        }
        assert hit["document_id"] == out["document_id"]
        assert hit["doc_code"] == "QĐ-2026-015"
        assert hit["title"] == "Quy định nghỉ phép"
        # ADR-0067: which tenant OWNS the passage (an ancestor when HO's KB answered).
        assert hit["tenant_id"] == T1
        assert hit["effective_from"] == "2026-01-01"
        assert hit["effective_to"] is None
        assert isinstance(hit["score"], float) and hit["score"] > 0
        assert hit["scope_ids"] and all(isinstance(s, int) for s in hit["scope_ids"])

    def test_empty_query_returns_nothing(self, pg_conn):
        _ingest(pg_conn, T1)
        assert _search(pg_conn, T1, "   ") == []

    def test_fts_finds_document_code(self, pg_conn):
        """R-05: a question by document code must hit lexically, not by vector luck."""
        _ingest(pg_conn, T1, doc_code="QĐ-2026-015")
        hits = _search(pg_conn, T1, "QĐ-2026-015", top_n=3)
        assert hits and hits[0]["fts_rank"] == 1
        assert "QĐ-2026-015" in hits[0]["text"]

    def test_fts_finds_article_without_diacritics(self, pg_conn):
        _ingest(pg_conn, T1)
        hits = _search(pg_conn, T1, "dieu 5", top_n=3)
        assert hits
        assert any("Điều 5" in h["section_path"] for h in hits)
        assert hits[0]["fts_rank"] is not None

    def test_rrf_ordering_is_deterministic(self, pg_conn):
        _ingest(pg_conn, T1)
        _ingest(pg_conn, T1, markdown=TRAVEL_DOC, title="Công tác phí")
        first = [h["chunk_id"] for h in _search(pg_conn, T1, "nghỉ phép hằng năm", top_n=5)]
        second = [h["chunk_id"] for h in _search(pg_conn, T1, "nghỉ phép hằng năm", top_n=5)]
        assert first and first == second

    def test_rrf_scores_descend_and_both_legs_win(self, pg_conn):
        _ingest(pg_conn, T1)
        _ingest(pg_conn, T1, markdown=TRAVEL_DOC, title="Công tác phí")
        hits = _search(pg_conn, T1, "công tác phí khoán", top_n=5)
        assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)
        top = hits[0]
        # The chunk both legs return outranks vector-only chunks (RRF, k=60).
        assert top["fts_rank"] is not None and top["vector_rank"] is not None
        assert "công tác" in top["text"].lower()

    def test_top_n_caps_results(self, pg_conn):
        _ingest(pg_conn, T1)
        assert len(_search(pg_conn, T1, "nhân viên", top_n=2)) <= 2

    def test_collection_filter(self, pg_conn):
        _ingest(pg_conn, T1)
        assert _search(pg_conn, T1, "nghỉ phép", collection_name=COLL)
        assert _search(pg_conn, T1, "nghỉ phép", collection_name="khac") == []


class TestFullTextRecall:
    """The FTS leg runs with OR semantics + a Vietnamese stopword drop.

    ``plainto_tsquery`` ANDs every token, so a naturally phrased question only
    matched a chunk containing ALL of its tokens — in practice none, which left
    the lexical leg contributing nothing and the hybrid silently degraded to
    vector-only recall. Ranking (``ts_rank_cd`` cover density) now does the
    discrimination instead of a hard AND filter.
    """

    def test_natural_question_gets_fts_rank_on_the_right_chunk(self, pg_conn):
        """The regression: a real user question must produce LEXICAL signal.

        'Nghỉ phép năm được mấy ngày?' shares no full token-set with any chunk —
        under AND semantics the FTS leg returned zero rows. The answer chunk
        ('được nghỉ 12 ngày phép mỗi năm') must now carry a non-null fts_rank."""
        _ingest(pg_conn, T1, doc_code="QĐ-2026-015")
        hits = _search(pg_conn, T1, "Nghỉ phép năm được mấy ngày?", top_n=5)
        assert hits
        answer = [h for h in hits if "12 ngày phép" in h["text"]]
        assert answer, f"answer chunk missing from {[h['text'][:40] for h in hits]}"
        assert answer[0]["fts_rank"] is not None
        assert answer[0]["fts_score"] is not None and answer[0]["fts_score"] > 0

    def test_natural_question_ranks_answer_above_unrelated_doc(self, pg_conn):
        """OR semantics must not flatten ranking: cover density still puts the
        leave-policy chunk above the travel-allowance doc."""
        _ingest(pg_conn, T1, doc_code="QĐ-2026-015")
        _ingest(pg_conn, T1, markdown=TRAVEL_DOC, title="Công tác phí",
                doc_code="QĐ-2026-099")
        hits = _search(pg_conn, T1, "Nhân viên được nghỉ bao nhiêu ngày phép?", top_n=5)
        assert hits
        fts_ranked = [h for h in hits if h["fts_rank"] is not None]
        assert fts_ranked
        assert "phép" in fts_ranked[0]["text"].lower()

    def test_code_query_still_ranks_the_coded_doc_first(self, pg_conn):
        """OR semantics must NOT regress the precise lookup: with two similar
        codes present, 'QĐ-2026-015' still puts its own document on top."""
        _ingest(pg_conn, T1, doc_code="QĐ-2026-015")
        _ingest(pg_conn, T1, markdown=TRAVEL_DOC, title="Công tác phí",
                doc_code="QĐ-2026-099")
        hits = _search(pg_conn, T1, "QĐ-2026-015", top_n=5)
        assert hits and hits[0]["fts_rank"] == 1
        assert "QĐ-2026-015" in hits[0]["text"]
        assert hits[0]["doc_code"] == "QĐ-2026-015"

    def test_all_stopword_query_falls_back_to_original_text(self, pg_conn):
        """Dropping every token would make the leg match nothing — strictly worse
        than letting the low-signal terms through."""
        from services.runtime.knowledge.hybrid import fts_query_text

        assert fts_query_text("có không?") == "có không?"
        _ingest(pg_conn, T1)
        # Must not raise and must not crash the leg on a degenerate query.
        _search(pg_conn, T1, "có không?", top_n=3)

    def test_stopwords_are_dropped_accent_insensitively(self):
        from services.runtime.knowledge.hybrid import fts_query_text

        assert fts_query_text("Nghỉ phép năm được mấy ngày?") == "Nghỉ phép năm ngày?"
        # Same sentence typed without diacritics folds to the same stopwords.
        assert fts_query_text("Nghi phep nam duoc may ngay?") == "Nghi phep nam ngay?"

    def test_domain_terms_survive_the_stopword_filter(self):
        """The list is deliberately small: nothing topical may be dropped."""
        from services.runtime.knowledge.hybrid import fts_query_text

        for term in ("phép", "nghỉ", "lương", "công tác", "QĐ-2026-015", "Điều 5"):
            assert term in fts_query_text(f"{term} là gì?")

    def test_empty_and_punctuation_only_queries_are_safe(self):
        from services.runtime.knowledge.hybrid import fts_query_text

        assert fts_query_text("") == ""
        assert fts_query_text("   ") == ""
        assert fts_query_text(None) == ""  # type: ignore[arg-type]
        assert fts_query_text("???") == "???"  # all-punctuation → original fallback


class TestVisibility:
    def test_no_audience_row_is_invisible_to_everyone(self, pg_conn):
        _ingest(pg_conn, T1, audience=[])
        assert _search(pg_conn, T1, "nghỉ phép hằng năm") == []
        assert _search(pg_conn, T1, "nghỉ phép hằng năm",
                       groups=["hr", "finance"], roles=["kb.admin"]) == []

    def test_audience_all_is_visible_without_groups(self, pg_conn):
        _ingest(pg_conn, T1, audience=[{"kind": "all"}])
        assert _search(pg_conn, T1, "nghỉ phép hằng năm")

    def test_group_audience(self, pg_conn):
        _ingest(pg_conn, T1, audience=[{"kind": "group", "value": "hr"}])
        assert _search(pg_conn, T1, "nghỉ phép hằng năm", groups=["hr"])
        assert _search(pg_conn, T1, "nghỉ phép hằng năm", groups=["finance"]) == []
        assert _search(pg_conn, T1, "nghỉ phép hằng năm") == []

    def test_role_audience(self, pg_conn):
        _ingest(pg_conn, T1, audience=[{"kind": "role", "value": "kb.admin"}])
        assert _search(pg_conn, T1, "nghỉ phép hằng năm", roles=["kb.admin"])
        assert _search(pg_conn, T1, "nghỉ phép hằng năm", roles=["kb.read"]) == []

    def test_two_users_different_groups_see_different_sets(self, pg_conn):
        _ingest(pg_conn, T1, audience=[{"kind": "group", "value": "hr"}])
        _ingest(pg_conn, T1, markdown=TRAVEL_DOC, title="Công tác phí",
                audience=[{"kind": "group", "value": "finance"}])
        hr = {h["title"] for h in _search(pg_conn, T1, "nhân viên", groups=["hr"], top_n=10)}
        fin = {h["title"] for h in _search(pg_conn, T1, "nhân viên", groups=["finance"], top_n=10)}
        assert hr == {"Quy định nghỉ phép"}
        assert fin == {"Công tác phí"}

    def test_tenant_isolation(self, pg_conn):
        _ingest(pg_conn, T1)
        assert _search(pg_conn, T1, "nghỉ phép hằng năm")
        assert _search(pg_conn, T2, "nghỉ phép hằng năm") == []

    def test_empty_tenant_is_refused(self, pg_conn):
        with pytest.raises(ValueError):
            KnowledgeRetriever(pg_conn, "")


class TestLifecycleFiltering:
    @pytest.mark.parametrize("status", ["superseded", "archived", "processing", "failed"])
    def test_non_ready_status_never_returned(self, pg_conn, status):
        out = _ingest(pg_conn, T1)
        assert _search(pg_conn, T1, "nghỉ phép hằng năm")
        _set_status(pg_conn, out["document_id"], status)
        assert _search(pg_conn, T1, "nghỉ phép hằng năm") == []

    def test_expired_document_not_returned(self, pg_conn):
        _ingest(pg_conn, T1, effective_from="2020-01-01", effective_to="2020-12-31")
        assert _search(pg_conn, T1, "nghỉ phép hằng năm") == []

    def test_not_yet_effective_document_not_returned(self, pg_conn):
        _ingest(pg_conn, T1, effective_from="2999-01-01")
        assert _search(pg_conn, T1, "nghỉ phép hằng năm") == []

    def test_open_window_is_returned(self, pg_conn):
        _ingest(pg_conn, T1, effective_from="2020-01-01", effective_to=None)
        assert _search(pg_conn, T1, "nghỉ phép hằng năm")

    def test_superseded_version_disappears_new_one_answers(self, pg_conn):
        old = _ingest(pg_conn, T1)
        new = _ingest(pg_conn, T1, markdown=POLICY_DOC.replace("12 ngày", "15 ngày"),
                      title="Quy định nghỉ phép (bản 2)", supersedes_id=old["document_id"])
        docs = {h["document_id"] for h in _search(pg_conn, T1, "ngày phép mỗi năm", top_n=10)}
        assert docs == {new["document_id"]}


class TestScopeFiltering:
    def test_scope_filter_includes_and_excludes(self, pg_conn):
        ict = _scope(pg_conn, T1, "ict")
        dienmay = _scope(pg_conn, T1, "dien_may")
        _ingest(pg_conn, T1, scope_ids=[ict])
        assert _search(pg_conn, T1, "nghỉ phép hằng năm", scope_ids=[ict])
        assert _search(pg_conn, T1, "nghỉ phép hằng năm", scope_ids=[dienmay]) == []
        assert _search(pg_conn, T1, "nghỉ phép hằng năm", scope_ids=[ict, dienmay])

    def test_no_scope_filter_returns_all_scopes(self, pg_conn):
        _ingest(pg_conn, T1, scope_ids=[_scope(pg_conn, T1, "vaccine")])
        hits = _search(pg_conn, T1, "nghỉ phép hằng năm", scope_ids=None)
        assert hits and hits[0]["scope_ids"]


# ── T-4 tool ─────────────────────────────────────────────────────────────────

class TestKnowledgeSearchTool:
    def test_descriptor_registered_and_valid(self):
        from services.runtime.tools.builtin_tools import register_builtin_tools
        from services.runtime.tools.registry import ToolRegistry

        reg = ToolRegistry()
        register_builtin_tools(reg)
        desc = reg.lookup("knowledge.search")
        assert desc is not None
        desc.validate()  # MCP schema (dot-namespaced name allowed)
        assert desc.risk_level == "low"
        assert desc.delegation_level == "L0"
        assert desc.version == "1.0.0"
        assert desc.category == "knowledge"
        assert set(desc.input_schema["properties"]) == {"query", "scope_ids", "top_n"}
        assert desc.input_schema["required"] == ["query"]
        assert desc.output_schema["type"] == "array"
        assert "tenant_id" not in desc.input_schema["properties"]
        assert desc.handler is not None
        assert "knowledge.search" in {t["name"] for t in reg.list_tools()}

    def test_handler_ignores_identity_in_input(self, pg_conn):
        """D-6: identity comes from the principal; tool input can never widen it."""
        from services.runtime.knowledge.search_tool import KbPrincipal, knowledge_search

        _ingest(pg_conn, T1, audience=[{"kind": "group", "value": "hr"}])
        principal = KbPrincipal(tenant_id=T1, groups=(), roles=())
        smuggled = knowledge_search(
            principal=principal, conn=pg_conn, query="nghỉ phép hằng năm",
            tenant_id=T2, groups=["hr"], roles=["kb.admin"],
        )
        assert smuggled == []
        allowed = knowledge_search(
            principal=KbPrincipal(tenant_id=T1, groups=("hr",)), conn=pg_conn,
            query="nghỉ phép hằng năm",
        )
        assert allowed and allowed[0]["section_path"]

    def test_handler_caps_top_n_and_accepts_scope_ids(self, pg_conn):
        from services.runtime.knowledge.search_tool import (
            MAX_TOP_N, KbPrincipal, knowledge_search,
        )

        scope = _scope(pg_conn, T1, "ict")
        _ingest(pg_conn, T1, scope_ids=[scope])
        principal = KbPrincipal(tenant_id=T1, groups=("hr",))
        assert len(knowledge_search(principal=principal, conn=pg_conn,
                                    query="nhân viên", top_n=99)) <= MAX_TOP_N
        assert knowledge_search(principal=principal, conn=pg_conn,
                                query="nghỉ phép", scope_ids=[scope])
        assert knowledge_search(principal=principal, conn=pg_conn,
                                query="nghỉ phép", scope_ids=[scope + 9999]) == []

    def test_handler_requires_a_server_side_principal(self, pg_conn):
        from services.runtime.knowledge.search_tool import KbPrincipal, knowledge_search

        with pytest.raises(TypeError):
            knowledge_search(principal={"tenant_id": T1}, conn=pg_conn, query="x")
        with pytest.raises(ValueError):
            KbPrincipal(tenant_id="")

    def test_real_hits_validate_against_the_declared_output_schema(self, pg_conn):
        """Boundary shape: producer (search) ↔ declared MCP output contract."""
        import jsonschema

        from services.runtime.knowledge.search_tool import (
            OUTPUT_SCHEMA, KbPrincipal, knowledge_search,
        )

        _ingest(pg_conn, T1, doc_code="QĐ-2026-015", effective_from="2026-01-01",
                effective_to="2030-12-31")
        hits = knowledge_search(
            principal=KbPrincipal(tenant_id=T1), conn=pg_conn, query="nghỉ phép hằng năm")
        assert hits
        jsonschema.validate(hits, OUTPUT_SCHEMA)

    def test_listed_on_the_rest_tool_catalog(self):
        """R-11 acceptance: GET /tools lists the tool."""
        from fastapi.testclient import TestClient

        from services.api.app import app
        from services.api.auth import make_dev_token
        from services.runtime.tools.registry import ToolRegistry

        ToolRegistry.reset()
        try:
            client = TestClient(app, raise_server_exceptions=False)
            headers = {"Authorization": f"Bearer {make_dev_token('builder.finance')}"}
            resp = client.get("/tools", headers=headers)
            assert resp.status_code == 200, resp.text
            tools = {t["name"]: t for t in resp.json()["tools"]}
            assert "knowledge.search" in tools
            assert tools["knowledge.search"]["risk_level"] == "low"
            assert tools["knowledge.search"]["delegation_level"] == "L0"
        finally:
            ToolRegistry.reset()


# ── T-3 activity ─────────────────────────────────────────────────────────────

class _FakeS3:
    """Object store faked at the ``activities._s3._client`` factory seam."""

    def __init__(self, blobs: dict[str, bytes]):
        self.blobs = blobs
        self.requested: list[str] = []

    def get_object(self, Bucket: str, Key: str):  # noqa: N803 - boto3 kwarg casing
        self.requested.append(Key)
        if Key not in self.blobs:
            raise KeyError(f"no such key {Key}")
        return {"Body": io.BytesIO(self.blobs[Key])}


class TestIngestActivity:
    def test_registered_in_activity_registry(self):
        from services.runtime.activities import REGISTRY

        assert "kb_ingest_document" in REGISTRY

    def test_rejects_foreign_tenant_object_key(self):
        """TD-0198: a key outside kb/<tenant>/ must be refused before any S3 call."""
        from services.runtime.activities.kb_ingest import kb_ingest_document

        with pytest.raises(ObjectKeyError, match="không thuộc tenant"):
            asyncio.run(kb_ingest_document(
                {"store": None}, params={"tenant_id": T1, "object_key": f"kb/{T2}/u1/a.md",
                                         "scope_ids": [1]}))

    @pytest.mark.parametrize("key", [
        "kb/fptshop/../long_chau/a.md", "runs/fptshop/u1/a.md", "kb/fptshop", "",
        "/kb/fptshop/u1/a.md", "kb/fptshop/.hidden/a.md",
    ])
    def test_rejects_malformed_keys(self, key):
        from services.runtime.activities.kb_ingest import kb_ingest_document

        with pytest.raises(ObjectKeyError):
            asyncio.run(kb_ingest_document(
                {"store": None}, params={"tenant_id": T1, "object_key": key, "scope_ids": [1]}))

    def test_requires_tenant(self):
        from services.runtime.activities.kb_ingest import kb_ingest_document

        with pytest.raises(ValueError, match="tenant_id"):
            asyncio.run(kb_ingest_document({}, params={"object_key": "kb/x/u/a.md"}))

    def test_end_to_end_minio_to_ready(self, pg_conn, pg_store, monkeypatch):
        from services.runtime.activities import _s3
        from services.runtime.activities.kb_ingest import kb_ingest_document

        key = kb_object_key(T1, "u-001", "quy-dinh-nghi-phep.md")
        fake = _FakeS3({key: POLICY_DOC.encode("utf-8")})
        monkeypatch.setattr(_s3, "_client", lambda: fake)
        scope = _scope(pg_conn, T1, "ict")

        out = asyncio.run(kb_ingest_document({"store": pg_store, "vars": {}}, params={
            "tenant_id": T1, "object_key": key, "collection_name": COLL,
            "title": "Quy định nghỉ phép", "doc_code": "QĐ-2026-015",
            "content_type": "text/markdown", "effective_from": "2026-01-01",
            "audience": [{"kind": "all"}], "scope_ids": [scope],
            "owner_contact": "phongnhansu@example.com",
        }))

        assert fake.requested == [key]
        assert out["status"] == "ready"
        assert out["format_id"] == "markdown"
        assert out["chunk_count"] >= 4
        assert out["skipped"] is False
        pg_conn.commit()
        doc = _doc(pg_conn, out["document_id"])
        assert doc["object_key"] == key
        assert doc["status"] == "ready"
        assert str(doc["effective_from"]) == "2026-01-01"
        hits = _search(pg_conn, T1, "QĐ-2026-015", top_n=3)
        assert hits and hits[0]["document_id"] == out["document_id"]

    def test_bad_effective_date_is_rejected(self, pg_store):
        from services.runtime.activities.kb_ingest import kb_ingest_document

        with pytest.raises(ValueError, match="YYYY-MM-DD"):
            asyncio.run(kb_ingest_document({"store": pg_store}, params={
                "tenant_id": T1, "object_key": kb_object_key(T1, "u", "a.md"),
                "effective_from": "01/02/2026", "scope_ids": [1],
            }))

    def test_unsupported_source_format_reports_vietnamese_error(self, pg_conn, pg_store, monkeypatch):
        from services.runtime.activities import _s3
        from services.runtime.activities.kb_ingest import kb_ingest_document
        from services.runtime.knowledge.source_parse import SourceParseError

        key = kb_object_key(T1, "u-002", "data.csv")
        monkeypatch.setattr(_s3, "_client", lambda: _FakeS3({key: b"a,b\n1,2"}))
        with pytest.raises(SourceParseError) as exc:
            asyncio.run(kb_ingest_document({"store": pg_store}, params={
                "tenant_id": T1, "object_key": key, "scope_ids": [_scope(pg_conn, T1)],
            }))
        assert exc.value.code == "unsupported_format"
        assert "không được hỗ trợ" in str(exc.value) or "không phải văn bản" in str(exc.value)


class TestIngestJobOutcome:
    """The activity writes the job's terminal state itself (observed E2E bug: a
    duplicate upload left the job 'processing' forever)."""

    def _job(self, conn, job_id):
        with conn.cursor() as cur:
            cur.execute("INSERT INTO kb_ingest_job (id, tenant_id, object_key) VALUES (%s, %s, %s)",
                        (job_id, T1, "kb/x"))
        conn.commit()

    def _status(self, conn, job_id):
        with conn.cursor() as cur:
            cur.execute("SELECT status, document_id, error_code FROM kb_ingest_job WHERE id=%s", (job_id,))
            return cur.fetchone()

    def _run(self, pg_store, key, job_id, scope):
        from services.runtime.activities.kb_ingest import kb_ingest_document

        return asyncio.run(kb_ingest_document({"store": pg_store, "vars": {}}, params={
            "job_id": job_id, "tenant_id": T1, "object_key": key, "collection_name": COLL,
            "content_type": "text/markdown", "audience": [{"kind": "all"}], "scope_ids": [scope],
        }))

    def test_ready_then_duplicate_are_terminal(self, pg_conn, pg_store, monkeypatch):
        from services.runtime.activities import _s3

        k1 = kb_object_key(T1, "u-a", "a.md")
        k2 = kb_object_key(T1, "u-b", "b.md")
        monkeypatch.setattr(_s3, "_client", lambda: _FakeS3({
            k1: POLICY_DOC.encode("utf-8"), k2: POLICY_DOC.encode("utf-8")}))
        scope = _scope(pg_conn, T1, "ict")
        self._job(pg_conn, "j1")
        self._job(pg_conn, "j2")
        first = self._run(pg_store, k1, "j1", scope)
        self._run(pg_store, k2, "j2", scope)
        assert self._status(pg_conn, "j1")["status"] == "ready"
        dup = self._status(pg_conn, "j2")
        assert dup["status"] == "duplicate" and dup["document_id"] == first["document_id"]

    def test_failure_marks_job_failed_and_reraises(self, pg_conn, pg_store, monkeypatch):
        from services.runtime.activities import _s3

        key = kb_object_key(T1, "u-c", "c.xyz")
        monkeypatch.setattr(_s3, "_client", lambda: _FakeS3({key: b"\x00\x01"}))
        scope = _scope(pg_conn, T1, "ict")
        self._job(pg_conn, "j3")
        with pytest.raises(Exception):
            self._run(pg_store, key, "j3", scope)
        row = self._status(pg_conn, "j3")
        assert row["status"] == "failed" and row["error_code"]

    def test_non_final_attempt_leaves_the_job_processing(self, pg_conn, pg_store, monkeypatch):
        """Only the LAST attempt is terminal. Writing 'failed' on attempt 1 of a
        retryable fault makes the admin screen stop polling and report a failure
        the workflow is still about to fix."""
        from services.runtime.activities import _s3, kb_ingest

        key = kb_object_key(T1, "u-d", "d.xyz")
        monkeypatch.setattr(_s3, "_client", lambda: _FakeS3({key: b"\x00\x01"}))
        monkeypatch.setattr(kb_ingest, "_is_final_attempt", lambda: False)
        scope = _scope(pg_conn, T1, "ict")
        self._job(pg_conn, "j4")
        with pytest.raises(Exception):
            self._run(pg_store, key, "j4", scope)
        assert self._status(pg_conn, "j4")["status"] == "processing"

    def test_final_attempt_detection(self, monkeypatch):
        """Outside a worker there is no retry ⇒ the single attempt is final; inside
        one, the server-sent policy decides."""
        from temporalio import activity

        from services.runtime.activities.kb_ingest import _is_final_attempt

        monkeypatch.setattr(activity, "in_activity", lambda: False)
        assert _is_final_attempt() is True

        monkeypatch.setattr(activity, "in_activity", lambda: True)
        policy = SimpleNamespace(maximum_attempts=3)
        monkeypatch.setattr(activity, "info",
                            lambda: SimpleNamespace(attempt=1, retry_policy=policy))
        assert _is_final_attempt() is False
        monkeypatch.setattr(activity, "info",
                            lambda: SimpleNamespace(attempt=3, retry_policy=policy))
        assert _is_final_attempt() is True
        # Server sent no policy → fall back to the workflow's own constant.
        monkeypatch.setattr(activity, "info",
                            lambda: SimpleNamespace(attempt=99, retry_policy=None))
        assert _is_final_attempt() is True


def test_fts_min_should_match_drops_single_generic_syllable(pg_conn):
    """A question sharing only one generic syllable with a chunk ("quy" from every
    policy title) must not reach the lexical leg (min-should-match 50%)."""
    scope = _scope(pg_conn, T1, "ict")
    _ingest(pg_conn, T1, scope_ids=[scope])
    hits = _search(pg_conn, T1, "quy trình mua sắm tài sản cố định", top_n=10)
    assert all(h["fts_rank"] is None for h in hits)


def test_non_retryable_parse_error_is_terminal_on_first_attempt():
    """TD-0267: a scanned/corrupt file must flip the job to failed immediately."""
    from services.runtime.activities.kb_ingest import _is_non_retryable
    from services.runtime.knowledge.source_parse import SourceParseError

    assert _is_non_retryable(SourceParseError("x", code="parse_failed"))
    assert not _is_non_retryable(ConnectionError("blip"))
