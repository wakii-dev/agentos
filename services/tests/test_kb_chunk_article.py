"""T-9 (spec ``kb-harness-hardening`` R-8): chunks are packed by ARTICLE, and the
vector carries the breadcrumb while the stored/cited text stays the body.

Three layers, because the defect spanned all three:

* pure packing rules (:mod:`services.runtime.knowledge.chunk_pack`) — no DB, no LLM;
* the ingest path actually embedding ``breadcrumb + body`` and storing the body, with
  the re-embed CLI reproducing the SAME vector (a different text on either side
  depresses every score with nothing failing loudly);
* ``reembed --rechunk`` delegating to the ONE re-ingest implementation, dry-run first.

Section rows are deliberately untouched by the packing — they are the citable address
and the FAQ binding key ``(document_id, ord)`` — so a FAQ bound to a ``Khoản`` that no
longer has a chunk of its own must still rebind.
"""
from __future__ import annotations

import json

from services.runtime.knowledge import chunk_pack as cp
from services.runtime.knowledge import faq_store, kb_reingest, reembed
from services.runtime.knowledge import structure as st
from services.runtime.knowledge.ingest import KnowledgeIngestor, _embed_batch

TENANT = "fptshop"
COLL = "policy"

# The document the stage-1 measurement ran on: 6 sections → 6 chunks, one of them the
# 26-char heading-only chunk "Điều 5. Nghỉ phép hằng năm".
POLICY_DOC = """Quyết định số QĐ-2026-015 về chế độ nghỉ phép năm.

Chương II
Chế độ nghỉ

Điều 5. Nghỉ phép hằng năm
1. Nhân viên được nghỉ 12 ngày phép mỗi năm.
2. Nhân viên có 5 năm công tác liên tục được cộng thêm 1 ngày phép.

Điều 6. Thủ tục đăng ký
Nhân viên gửi đơn trước 3 ngày làm việc cho quản lý trực tiếp.
"""


def _long(words: int, stem: str = "tu") -> str:
    return " ".join(f"{stem}{i}" for i in range(words))


def _bodies(chunks) -> list[str]:
    return [c.text for c in chunks]


def _is_bare_marker(text: str) -> bool:
    """A chunk body that is nothing but one structural heading line."""
    lines = [line for line in text.split("\n") if line.strip()]
    if len(lines) != 1:
        return False
    return st._marker_for(lines[0], in_dieu=False) is not None


# ── packing rules (pure) ─────────────────────────────────────────────────────

class TestArticlePacking:
    def test_a_short_dieu_is_one_chunk_cited_as_the_dieu(self):
        sections, chunks = st.split_document(POLICY_DOC)

        assert len(sections) == 6, "sections must still cut at every marker"
        dieu5 = [c for c in chunks if c.section_path == "Chương II › Điều 5"]
        assert len(dieu5) == 1
        assert "Điều 5. Nghỉ phép hằng năm" in dieu5[0].text
        assert "12 ngày phép mỗi năm" in dieu5[0].text
        assert "cộng thêm 1 ngày phép" in dieu5[0].text
        # …and no chunk is cited at the clause level any more.
        assert not [c for c in chunks if "Khoản" in c.section_path]

    def test_the_heading_only_chunk_is_gone(self):
        chunks = st.split_document(POLICY_DOC)[1]

        assert "Điều 5. Nghỉ phép hằng năm" not in _bodies(chunks)
        assert not [c for c in chunks if _is_bare_marker(c.text)]

    def test_a_long_dieu_is_split_by_khoan_with_the_heading_folded_in(self):
        doc = (
            "Điều 7. Thủ tục thanh toán\n"
            f"1. Nhân viên nộp hồ sơ. {_long(400, 'ho')}\n"
            f"2. Kế toán kiểm tra hồ sơ. {_long(400, 'ke')}\n"
        )
        sections, chunks = st.split_document(doc)

        assert len(sections) == 3  # Điều 7 + Khoản 1 + Khoản 2
        paths = {c.section_path for c in chunks}
        assert paths == {"Điều 7 › Khoản 1", "Điều 7 › Khoản 2"}, (
            "an over-budget Điều still splits by Khoản")
        first = next(c for c in chunks if c.section_path == "Điều 7 › Khoản 1")
        assert first.text.startswith("Điều 7. Thủ tục thanh toán"), (
            "the Điều heading leads its first Khoản instead of being its own chunk")
        assert not [c for c in chunks if _is_bare_marker(c.text)]

    def test_a_long_dieu_without_khoan_is_split_by_paragraph(self):
        paragraphs = [f"Đoạn {i}. {_long(60, f'p{i}w')}" for i in range(6)]
        doc = "Điều 9. Quy định chi tiết\n\n" + "\n\n".join(paragraphs)
        sections = st.split_sections(doc)
        chunks = st.chunk_sections(sections, overlap=0)

        assert len(sections) == 1
        assert len(chunks) > 1, "the Điều is over budget, so it must be split"
        for paragraph in paragraphs:
            holders = [c for c in chunks if paragraph in c.text]
            assert len(holders) == 1, f"paragraph cut across chunks: {paragraph[:30]}"

    def test_a_document_without_dieu_is_still_split_by_heading(self):
        doc = ("# Hướng dẫn chấm công\n\nMở ứng dụng EHO.\n\n"
               "# Hướng dẫn nghỉ phép\n\nGửi đơn trước 3 ngày.\n")
        sections, chunks = st.split_document(doc)

        assert [s.section_path for s in sections] == [
            "Hướng dẫn chấm công", "Hướng dẫn nghỉ phép"]
        assert [c.section_path for c in chunks] == [
            "Hướng dẫn chấm công", "Hướng dẫn nghỉ phép"]
        assert [c.section_ord for c in chunks] == [0, 1]

    def test_a_heading_that_merely_starts_with_dieu_is_not_an_article(self):
        doc = "# Điều lệ công ty\n\nNội dung điều lệ.\n\n## Phụ lục\n\nBiểu mẫu kèm theo."
        sections, chunks = st.split_document(doc)

        # "Điều lệ công ty" is a heading, not Điều <số> ⇒ its sub-heading is NOT a Khoản
        # and must not be packed into it.
        assert [c.section_path for c in chunks] == [
            "Điều lệ công ty", "Điều lệ công ty › Phụ lục"]

    def test_a_bare_heading_with_nothing_under_it_is_not_a_chunk(self):
        doc = "Điều 1. Mở đầu\nNội dung mở đầu.\n\nChương V\nĐiều 2.\n"
        sections, chunks = st.split_document(doc)

        assert [s.section_path for s in sections] == [
            "Điều 1", "Chương V", "Chương V › Điều 2"]
        # "Chương V" heads Điều 2 ⇒ folded into it; "Điều 2." has no body at all ⇒ the
        # pack is the Chương heading + the Điều heading, which is still not noise-only
        # because its text is the only copy of those labels in a chunk.
        assert not [c for c in chunks if _is_bare_marker(c.text)]
        assert "Nội dung mở đầu." in "\n".join(_bodies(chunks))

    def test_a_document_of_only_headings_still_yields_a_chunk(self):
        """Zero chunks would make a parsed upload look like an empty one."""
        sections, chunks = st.split_document("Chương I\nĐiều 1.\n")

        assert len(sections) == 2
        assert len(chunks) == 1
        assert "Chương I" in chunks[0].text and "Điều 1." in chunks[0].text

    def test_every_section_row_survives_for_the_faq_binding(self):
        sections, chunks = st.split_document(POLICY_DOC)

        assert [s.ord for s in sections] == list(range(len(sections)))
        assert "Chương II › Điều 5 › Khoản 1" in [s.section_path for s in sections]
        # The clause has no chunk of its own, but its ord — the FAQ binding key — is
        # unchanged, and its text is inside the Điều chunk.
        khoan = next(s for s in sections if s.section_path.endswith("Khoản 1"))
        assert khoan.ord == 3
        assert khoan.text in next(c.text for c in chunks
                                  if c.section_path == "Chương II › Điều 5")

    def test_the_merged_chunk_keeps_the_page_the_dieu_starts_on(self):
        doc = ("<!-- page: 4 -->\nĐiều 5. Nghỉ phép\n1. Nghỉ 12 ngày.\n"
               "<!-- page: 5 -->\n2. Thêm 1 ngày mỗi 5 năm.\n")
        chunks = st.split_document(doc)[1]

        assert [(c.section_path, c.page_from) for c in chunks] == [("Điều 5", 4)]

    def test_a_table_inside_a_short_dieu_stays_whole(self):
        doc = ("Điều 6. Bảng quy đổi\n"
               "1. Áp dụng bảng sau:\n"
               "| Thâm niên | Số ngày |\n| --- | --- |\n| 1 năm | 12 |\n| 5 năm | 13 |\n")
        chunks = st.split_document(doc)[1]

        assert len(chunks) == 1
        for row in ("| 1 năm | 12 |", "| 5 năm | 13 |"):
            assert row in chunks[0].text

    def test_packing_is_repeatable(self):
        first = [(c.section_ord, c.section_path, c.text) for c in st.split_document(POLICY_DOC)[1]]
        second = [(c.section_ord, c.section_path, c.text) for c in st.split_document(POLICY_DOC)[1]]
        assert first == second


class TestArticleBudget:
    def test_the_token_budget_fits_inside_the_char_budget(self):
        """Otherwise a "kept whole" Điều would be split straight back by the packer."""
        assert cp.ARTICLE_BUDGET_TOKENS * 4 <= st.CHUNK_BUDGET_CHARS

    def test_the_budget_is_measured_with_the_repo_token_estimator(self):
        from services.runtime.cost_optimization.context_compressor import _estimate_tokens

        assert cp._estimate_tokens is _estimate_tokens
        inside = "x" * (cp.ARTICLE_BUDGET_TOKENS * 4 - 8)
        assert cp._fits_one_chunk(inside, budget=st.CHUNK_BUDGET_CHARS)
        over = "x" * (cp.ARTICLE_BUDGET_TOKENS * 4 + 8)
        assert _estimate_tokens(over) > cp.ARTICLE_BUDGET_TOKENS
        assert not cp._fits_one_chunk(over, budget=st.CHUNK_BUDGET_CHARS)

    def test_a_dieu_over_the_token_budget_is_split(self):
        khoan = [f"{i}. Khoản {i}. {_long(90, f'k{i}w')}" for i in (1, 2, 3)]
        doc = "Điều 11. Dài\n" + "\n".join(khoan)
        chunks = st.split_document(doc)[1]

        assert cp._estimate_tokens("\n".join([doc])) > cp.ARTICLE_BUDGET_TOKENS
        assert len(chunks) >= 3
        assert {c.section_path for c in chunks} == {
            "Điều 11 › Khoản 1", "Điều 11 › Khoản 2", "Điều 11 › Khoản 3"}


class TestBreadcrumbEmbeddingText:
    def test_the_vector_text_is_the_breadcrumb_then_the_body(self):
        assert cp.chunk_embedding_text("Chương II › Điều 5", "Điều 5. Nghỉ phép") == (
            "Chương II › Điều 5\nĐiều 5. Nghỉ phép")

    def test_a_pathless_chunk_embeds_its_body_unchanged(self):
        assert cp.chunk_embedding_text("", "Lời mở đầu.") == "Lời mở đầu."
        assert cp.chunk_embedding_text("   ", "Lời mở đầu.") == "Lời mở đầu."


# ── the ingest + re-embed path (real Postgres) ───────────────────────────────

def _scope(conn, tenant: str = TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id", (tenant, f"{tenant}·all"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, markdown: str = POLICY_DOC, title: str = "Quy định nghỉ phép") -> dict:
    return KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title=title,
        scope_ids=[_scope(conn)], audience=[{"kind": "all"}])


def _chunks(conn, document_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT id, ord, text, section_path, embedding::text AS v "
                    "FROM kb_chunk WHERE document_id = %s ORDER BY ord", (document_id,))
        return [dict(r) for r in cur.fetchall()]


def _cos_to(text: str, stored: str) -> float:
    return reembed._cos(json.loads(stored), _embed_batch([text], kind="passage")[0])


class TestIngestEmbedsTheBreadcrumb:
    def test_stored_text_is_the_body_while_the_vector_carries_the_breadcrumb(self, pg_conn):
        out = _ingest(pg_conn)
        rows = _chunks(pg_conn, out["document_id"])

        dieu5 = next(r for r in rows if r["section_path"] == "Chương II › Điều 5")
        assert not dieu5["text"].startswith("Chương II › Điều 5"), (
            "the breadcrumb must stay out of the stored/cited text")
        # #2967 B10: the document title leads the embedded head (``_ingest`` title).
        with_path = cp.chunk_embedding_text(dieu5["section_path"], dieu5["text"],
                                            "Quy định nghỉ phép")
        assert _cos_to(with_path, dieu5["v"]) > 0.9999
        assert _cos_to(dieu5["text"], dieu5["v"]) < 0.9999, (
            "a bare-body vector would mean the breadcrumb never reached the embedder")

    def test_a_short_dieu_lands_as_one_chunk_with_every_section_row(self, pg_conn):
        out = _ingest(pg_conn)

        assert out["section_count"] == 6
        assert out["chunk_count"] == 4
        rows = _chunks(pg_conn, out["document_id"])
        assert [r["section_path"] for r in rows] == [
            "", "Chương II", "Chương II › Điều 5", "Chương II › Điều 6"]
        with pg_conn.cursor() as cur:
            cur.execute("SELECT ord, section_path FROM kb_section WHERE document_id = %s "
                        "ORDER BY ord", (out["document_id"],))
            paths = {int(r["ord"]): r["section_path"] for r in cur.fetchall()}
        assert paths[3] == "Chương II › Điều 5 › Khoản 1"

    def test_a_faq_bound_to_a_packed_khoan_still_rebinds(self, pg_conn):
        out = _ingest(pg_conn)
        document_id = int(out["document_id"])
        faq_id = faq_store.insert_faq(
            pg_conn, TENANT, question="Phép năm mấy ngày?", answer="12 ngày phép mỗi năm",
            answer_spans=["12 ngày phép mỗi năm"], document_id=document_id,
            section_ord=3, status="published", published_by="gate:v1",
            embedding=[0.1] * 768)
        with pg_conn.cursor() as cur:
            cur.execute("UPDATE kb_faq SET section_id = NULL WHERE id = %s", (faq_id,))
        pg_conn.commit()

        assert faq_store.rebind_sections(pg_conn, TENANT, document_id) == 1
        pg_conn.commit()

        with pg_conn.cursor() as cur:
            cur.execute("SELECT s.section_path FROM kb_faq f JOIN kb_section s "
                        "ON s.id = f.section_id WHERE f.id = %s", (faq_id,))
            assert cur.fetchone()["section_path"] == "Chương II › Điều 5 › Khoản 1"

    def test_the_reembed_pass_reproduces_the_ingest_vector(self, pg_conn):
        out = _ingest(pg_conn)
        before = {r["id"]: r["v"] for r in _chunks(pg_conn, out["document_id"])}

        table = reembed._BY_NAME["kb_chunk"]
        assert table.context_col == "section_path"
        assert reembed.check_drift(pg_conn, table)["drift"] is False, (
            "the CLI must judge the stored vectors against breadcrumb + body")
        reembed.reembed_table(pg_conn, table, batch_size=2)

        after = {r["id"]: r["v"] for r in _chunks(pg_conn, out["document_id"])}
        for chunk_id, stored in after.items():
            assert reembed._cos(json.loads(before[chunk_id]), json.loads(stored)) > 0.9999


# ── reembed --rechunk (delegation + counts) ──────────────────────────────────

class _Recorder:
    """Stands in for ``kb_reingest.reingest`` so the delegation is checked, not re-run."""

    def __init__(self, report: dict) -> None:
        self.report = report
        self.calls: list[dict] = []

    def __call__(self, conn, **kwargs):
        self.calls.append(kwargs)
        return self.report


def _report(**over) -> dict:
    base = {
        "scanned": 2, "dry_run": True, "refused": [], "unreadable": [], "applied": [],
        "faq_at_risk": 0,
        "plans": [
            {"document_id": 1, "current": {"sections": 6, "chunks": 6, "faq": 2},
             "planned": {"sections": 6, "chunks": 4, "faq": 2}, "changes": True},
            {"document_id": 2, "current": {"sections": 2, "chunks": 2, "faq": 0},
             "planned": {"sections": 2, "chunks": 2, "faq": 0}, "changes": False},
        ],
    }
    base["would_change"] = [p for p in base["plans"] if p["changes"]]
    base.update(over)
    return base


class TestRechunkPass:
    def test_it_is_dry_run_by_default_and_delegates_to_the_one_reingest(
            self, pg_conn, monkeypatch):
        recorder = _Recorder(_report())
        monkeypatch.setattr(kb_reingest, "reingest", recorder)

        summary = reembed.rechunk(pg_conn, tenant_id=TENANT)

        assert recorder.calls[0]["dry_run"] is True
        assert recorder.calls[0]["tenant_id"] == TENANT
        assert set(recorder.calls[0]["formats"]) == set(kb_reingest.FORMATS), (
            "a corpus re-chunk must cover every stored format, not just the default two")
        assert summary["apply"] is False
        assert (summary["chunks_before"], summary["chunks_after"]) == (8, 6)
        assert (summary["sections_before"], summary["sections_after"]) == (8, 8)
        assert summary["would_change"] == 1 and summary["scanned"] == 2

    def test_apply_is_passed_through_and_an_unbound_faq_is_reported(
            self, pg_conn, monkeypatch):
        recorder = _Recorder(_report(dry_run=False, faq_unbound=[41],
                                     applied=[{"document_id": 1}]))
        monkeypatch.setattr(kb_reingest, "reingest", recorder)

        summary = reembed.rechunk(pg_conn, apply=True, limit=5)

        assert recorder.calls[0]["dry_run"] is False
        assert recorder.calls[0]["limit"] == 5
        assert summary["apply"] is True and summary["applied"] == 1
        assert summary["faq_unbound"] == [41]

    def test_documents_with_no_stored_original_are_counted_not_skipped_silently(
            self, pg_conn, monkeypatch):
        monkeypatch.setattr(kb_reingest, "reingest", _Recorder(_report(plans=[], scanned=0,
                                                                      would_change=[])))
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                        "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                        "RETURNING id", (TENANT, COLL))
            collection_id = int(cur.fetchone()["id"])
            cur.execute("INSERT INTO kb_document (collection_id, content, status) "
                        "VALUES (%s, 'nội dung', 'ready')", (collection_id,))
        pg_conn.commit()

        assert reembed.rechunk(pg_conn)["no_original"] == 1
