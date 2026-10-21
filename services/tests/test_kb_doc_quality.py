"""R-8 (spec ``kb-quality-wave-2``, N4 / E-15): a document that delegates its
substance to an attachment nobody uploaded is held, not published — plus the
re-ingest tool that pushes stored documents back through the real pipeline (R-23).

Red-when-removed map (each group fails if its fix is reverted):

* ``TestHollowDocument``   — **the R-8 anchor**: a decision page whose operative
                             article reads "Nội dung chi tiết theo phụ lục đính
                             kèm" is ``incomplete`` with a machine reason, and —
                             the other half of R-8 — a document that CARRIES its
                             content is not flagged for merely mentioning an
                             appendix. Drop the rule and
                             ``test_appendix_only_document_is_not_ready`` goes red.
* ``TestFramingIsNotBody`` — why the rule holds in both directions: decision
                             scaffolding (``Căn cứ…``, ``Điều 3.``, the republic
                             header) is excluded from the body count, so the
                             threshold measures substance rather than page
                             furniture
* ``TestGateOnPostgres``   — PG-only, through the REAL writer
                             (``doc_ingest.mark_ready``): the status, the paired
                             ``error_code`` CHECK, ``quality_flags``,
                             ``broken_space_ratio``, and the fact that a held
                             document is already invisible to retrieval because
                             every predicate requires ``d.status = 'ready'``
* ``TestReingestSelection`` — what the CLI picks up, and that a dry-run writes
                             nothing (``--dry-run`` is the default)
* ``TestFaqSurvivesReingest`` — PG-only, R-23: ``kb_section.id`` is not stable, so
                             the binding travels on ``(source_document_id,
                             section_ord)``; the pointers go NULL during the
                             rewrite and are re-resolved afterwards, and a
                             published FAQ left unbound is reported
"""
from __future__ import annotations

import json

import pytest

from services.runtime.knowledge import doc_quality as dq
from services.runtime.knowledge import kb_reingest
from services.runtime.knowledge.doc_ingest import mark_ready

TENANT = "fptshop"

#: The E-15 shape, written synthetically: the real "Công thức lương Khối Shop"
#: upload carried exactly this — a decision page whose Điều 3 points at an appendix
#: that was never uploaded. Retrieval ranked it #1 for salary questions and the
#: answer was an abstain (3 turns) or a verify failure (1).
DECISION_PAGE_ONLY = """QUYẾT ĐỊNH
(V/v Ban hành quy định về công thức lương hàng tháng cho khối cửa hàng)
TỔNG GIÁM ĐỐC CÔNG TY CỔ PHẦN BÁN LẺ KỸ THUẬT SỐ
Căn cứ Quy chế, Điều lệ hoạt động của Công ty;
Xét đề nghị của Giám đốc Nhân Sự,
QUYẾT ĐỊNH:
Điều 1. Ban hành "Quy định về công thức lương hàng tháng cho khối cửa hàng".
Điều 2. Phạm vi áp dụng: Cán bộ nhân viên khối cửa hàng.
Điều 3. Nội dung chi tiết theo phụ lục đính kèm.
Điều 4. Quyết định có hiệu lực kể từ ngày 01/07/2026.
Điều 5. Ban Nhân sự và các phòng ban liên quan chịu trách nhiệm thi hành./.
"""

#: The same decision WITH its appendix — must not be flagged (R-8 "không bị đánh
#: dấu oan"). Mentioning the appendix is not the problem; having nothing else is.
DECISION_PAGE_WITH_APPENDIX = DECISION_PAGE_ONLY + """
Quy định về công thức lương hàng tháng cho khối cửa hàng
NGUYÊN TẮC CHUNG
Công ty trả lương, thưởng cho người lao động căn cứ theo quỹ lương năng suất lao
động và kết quả kinh doanh của cửa hàng. Lương thưởng tháng này được chốt từ ngày
1 đến ngày cuối tháng và chi trả vào ngày 15 tháng sau.
CÁC THUẬT NGỮ VIẾT TẮT
SM/QL: Trưởng quản lý cửa hàng. DSM/PQL: Phó quản lý cửa hàng.
TC: Trưởng ca bán hàng. CBQL: Cán bộ quản lý gồm SM, DSM và TC.
CÔNG THỨC LƯƠNG
Lương tháng = Lương cứng theo bậc + Phụ cấp vị trí + Thưởng năng suất.
Lương cứng theo bậc của Trưởng ca bán hàng là 9.500.000 đồng mỗi tháng.
Phụ cấp vị trí của Trưởng quản lý cửa hàng là 3.000.000 đồng mỗi tháng.
Thưởng năng suất được tính theo doanh thu thực hiện so với kế hoạch của cửa hàng,
tối đa 30% lương cứng, và chỉ áp dụng cho cán bộ nhân viên đã qua thời gian thử
việc tại cửa hàng được phân công.
"""

#: Carries content AND mentions an attachment in an instruction (not a delegation).
#: Lifted in shape from the live corpus, where this was the false-positive risk.
INSTRUCTION_MENTIONING_AN_ATTACHMENT = """Hướng dẫn làm Giấy ủy quyền tiếp đoàn kiểm tra
Cửa hàng gửi thông tin qua mail FRT.QLCB, cc FRT.HANHCHINH, đính kèm thông báo
kiểm tra, mã Inside, hai mặt căn cước công dân và ảnh mặt tiền cửa hàng.
Trường hợp chưa có giấy thông báo, cửa hàng gửi tên cơ quan kiểm tra cụ thể và
thời gian kiểm tra để bộ phận hành chính chuẩn bị giấy ủy quyền kịp thời.
Thời gian xử lý là hai ngày làm việc kể từ khi nhận đủ thông tin nêu trên.
"""


def _seed_document(conn, content: str, *, status: str = "processing",
                   object_key: str | None = None, title: str = "qd.pdf") -> int:
    """One committed ``processing`` document — the state ``mark_ready`` runs on."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                    "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                    "RETURNING id", (TENANT, "policy"))
        collection_id = int(cur.fetchone()["id"])
        cur.execute(
            "INSERT INTO kb_document (collection_id, title, content, hash, status, "
            "object_key, mime_type) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (collection_id, title, content, f"h{abs(hash(content)) % 10**12}", status,
             object_key, "application/pdf"))
        document_id = int(cur.fetchone()["id"])
    conn.commit()
    return document_id


def _row(conn, document_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT status, error_code, quality_flags, broken_space_ratio "
                    "FROM kb_document WHERE id = %s", (document_id,))
        return dict(cur.fetchone())


def _workbook() -> bytes:
    """A real .xlsx, so the dry-run exercises today's spreadsheet renderer rather
    than a stand-in (the whole point of the tool is that the renderer changed)."""
    import io

    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Trực"
    for row in (["Vị trí", "Phụ cấp"], ["Bảo vệ ca đêm", "200.000 đồng/ca"],
                ["Bảo vệ ca ngày", "150.000 đồng/ca"]):
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


class TestHollowDocument:
    def test_appendix_only_document_is_not_ready(self) -> None:
        """**R-8 anchor.** Remove the delegation rule and this goes red."""
        quality = dq.assess(DECISION_PAGE_ONLY)

        assert quality.status == dq.INCOMPLETE_STATUS
        assert quality.error_code == dq.HOLLOW_ERROR_CODE
        assert quality.flags["hollow"] is True
        assert quality.delegations == (
            "Điều 3. Nội dung chi tiết theo phụ lục đính kèm.",)

    def test_a_complete_document_is_not_flagged(self) -> None:
        """The other half of R-8, and the reason the rule excludes framing: the
        SAME decision with its appendix attached must publish normally."""
        quality = dq.assess(DECISION_PAGE_WITH_APPENDIX)

        assert (quality.status, quality.error_code) == ("ready", None)
        assert quality.flags["hollow"] is False
        assert quality.delegations          # it still names the appendix
        assert quality.body_chars >= dq.HOLLOW_BODY_MIN_CHARS

    def test_mentioning_an_attachment_inside_an_instruction_is_not_a_delegation(self) -> None:
        """``đính kèm thông báo kiểm tra`` tells the user what to attach; it does
        not hand off the document's substance. Verified against the live corpus,
        where 10 documents name an attachment and none is hollow."""
        quality = dq.assess(INSTRUCTION_MENTIONING_AN_ATTACHMENT)

        assert quality.status == "ready"
        assert quality.delegations == ()

    def test_a_document_with_no_delegation_is_never_hollow(self) -> None:
        """Shortness alone must not hold a document: plenty of real policies are
        three lines long and complete."""
        quality = dq.assess("Phụ cấp ca đêm là 200.000 đồng mỗi ca.")

        assert (quality.status, quality.flags["hollow"]) == ("ready", False)

    def test_an_empty_document_is_not_blamed_on_a_delegation(self) -> None:
        quality = dq.assess("")
        assert (quality.status, quality.error_code) == ("ready", None)

    def test_the_reason_codes_are_distinct_and_machine_readable(self) -> None:
        """They travel to the admin screen and the ingest job row, so they are a
        bounded vocabulary, never free text."""
        assert dq.HOLLOW_ERROR_CODE != dq.BROKEN_TEXT_ERROR_CODE
        for code in (dq.HOLLOW_ERROR_CODE, dq.BROKEN_TEXT_ERROR_CODE):
            assert code == code.lower() and " " not in code and len(code) <= 64


class TestFramingIsNotBody:
    def test_decision_scaffolding_carries_no_body(self) -> None:
        body, _ = dq.body_and_delegations(
            "QUYẾT ĐỊNH\nCăn cứ Điều lệ hoạt động của Công ty;\n"
            "Xét đề nghị của Giám đốc Nhân Sự,\nĐiều 1. Ban hành quy định.\n"
            "Kính gửi: Ban Nhân sự\n[trang 2]\n")
        assert body == 0

    def test_real_prose_counts_as_body(self) -> None:
        body, _ = dq.body_and_delegations(
            "Phụ cấp ca đêm của nhân viên bảo vệ là 200.000 đồng mỗi ca trực.")
        assert body > 50

    def test_table_scaffolding_is_not_body(self) -> None:
        body, _ = dq.body_and_delegations("| --- | --- |\n### \n***\n")
        assert body == 0

    def test_a_long_paragraph_that_names_an_appendix_is_body_not_a_pointer(self) -> None:
        """A delegation is short by definition; a paragraph is content."""
        paragraph = ("Nội dung chi tiết của chính sách được nêu trong phụ lục, "
                     "trong đó quy định rõ từng mức phụ cấp theo vị trí công việc, "
                     "cách tính thưởng năng suất theo doanh thu thực hiện, và thời "
                     "điểm chi trả hàng tháng cho toàn bộ cán bộ nhân viên.")
        assert len(paragraph) > dq.DELEGATION_LINE_MAX_CHARS
        body, delegations = dq.body_and_delegations(paragraph)
        assert delegations == () and body > 0


class TestGateOnPostgres:
    def test_the_gate_writes_incomplete_with_a_machine_reason(self, pg_conn) -> None:
        """Through the REAL writer. The paired CHECK
        (``kb_document_incomplete_reason_chk``) means an ``incomplete`` row without
        an ``error_code`` cannot even be stored — so this also proves the two are
        written together."""
        document_id = _seed_document(pg_conn, DECISION_PAGE_ONLY)

        status = mark_ready(pg_conn, document_id)
        pg_conn.commit()

        assert status == dq.INCOMPLETE_STATUS
        row = _row(pg_conn, document_id)
        assert row["status"] == dq.INCOMPLETE_STATUS
        assert row["error_code"] == dq.HOLLOW_ERROR_CODE
        flags = row["quality_flags"]
        flags = json.loads(flags) if isinstance(flags, str) else flags
        assert flags["hollow"] is True and flags["delegations"] == 1
        assert row["broken_space_ratio"] == pytest.approx(0.0)

    def test_retrieval_already_excludes_a_held_document(self, pg_conn) -> None:
        """No new retrieval filter was added, and none is needed: every predicate
        requires ``d.status = 'ready'``, which is the same mechanism ``ocr_review``
        uses. Both sides asserted so a future widening of the filter cannot
        silently start serving held text."""
        from services.runtime.knowledge.hybrid import _FILTERS

        document_id = _seed_document(pg_conn, DECISION_PAGE_ONLY)
        mark_ready(pg_conn, document_id)
        pg_conn.commit()

        assert "d.status = 'ready'" in _FILTERS
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM kb_document "
                        "WHERE id = %s AND status = 'ready'", (document_id,))
            assert int(cur.fetchone()["n"]) == 0

    def test_a_complete_document_still_lands_on_ready(self, pg_conn) -> None:
        document_id = _seed_document(pg_conn, DECISION_PAGE_WITH_APPENDIX)

        assert mark_ready(pg_conn, document_id) == "ready"
        pg_conn.commit()
        row = _row(pg_conn, document_id)
        assert (row["status"], row["error_code"]) == ("ready", None)

    def test_ocr_text_is_still_parked_for_a_human_and_measured(self, pg_conn) -> None:
        """``ocr_review`` is passed through untouched — turning it into
        ``incomplete`` would take away the one door out of it
        (``doc_ingest.resolve_ocr_review``) — but the measurements are recorded
        anyway, so an admin sees the same evidence."""
        document_id = _seed_document(pg_conn, DECISION_PAGE_ONLY)

        status = mark_ready(pg_conn, document_id, provenance="ocr")
        pg_conn.commit()

        assert status == "ocr_review"
        row = _row(pg_conn, document_id)
        assert (row["status"], row["error_code"]) == ("ocr_review", None)
        flags = row["quality_flags"]
        flags = json.loads(flags) if isinstance(flags, str) else flags
        assert flags["hollow"] is True        # measured, not acted on

    def test_text_stored_without_the_repair_is_held_too(self, pg_conn) -> None:
        """``source_parse`` refuses a mangled PDF, but a path that writes markdown
        directly (the benchmark pack loader, a future importer) bypasses it. The
        gate in the writer catches that — generic tier, not one call site."""
        broken = " ".join(["Ngày hi ệ u l ự c c ủ a v ă n b ả n"] * 10)
        document_id = _seed_document(pg_conn, broken)

        status = mark_ready(pg_conn, document_id)
        pg_conn.commit()

        assert status == dq.INCOMPLETE_STATUS
        row = _row(pg_conn, document_id)
        assert row["error_code"] == dq.BROKEN_TEXT_ERROR_CODE
        assert row["broken_space_ratio"] > 0.10


class TestReingestSelection:
    def test_it_selects_by_format_and_tenant_and_skips_retired_versions(
            self, pg_conn) -> None:
        wanted = _seed_document(pg_conn, "Nội dung", status="ready",
                                object_key=f"kb/{TENANT}/a.xlsx", title="a.xlsx")
        other_format = _seed_document(pg_conn, "Nội dung", status="ready",
                                      object_key=f"kb/{TENANT}/b.docx", title="b.docx")
        retired = _seed_document(pg_conn, "Nội dung", status="superseded",
                                 object_key=f"kb/{TENANT}/c.xlsx", title="c.xlsx")
        no_original = _seed_document(pg_conn, "Nội dung", status="ready",
                                     object_key=None, title="d.xlsx")

        picked = {r["id"] for r in kb_reingest.select_documents(
            pg_conn, tenant_id=TENANT, formats=("excel",))}

        assert wanted in picked
        assert other_format not in picked          # format filter
        assert retired not in picked               # never resurrect a retired version
        assert no_original not in picked           # nothing to re-parse
        assert kb_reingest.select_documents(pg_conn, tenant_id="long_chau",
                                            formats=("excel",)) == []

    def test_an_unknown_format_fails_loud(self, pg_conn) -> None:
        with pytest.raises(ValueError):
            kb_reingest.select_documents(pg_conn, formats=("csv",))

    def test_a_dry_run_writes_nothing(self, pg_conn, monkeypatch) -> None:
        """``--dry-run`` is the DEFAULT: this re-renders the employee-facing labels
        of every selected document, so writing must be an explicit ask."""
        from services.runtime.activities import _s3

        document_id = _seed_document(pg_conn, "Nội dung cũ", status="ready",
                                     object_key=f"kb/{TENANT}/a.xlsx", title="a.xlsx")
        monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: _workbook())
        monkeypatch.setattr(kb_reingest, "reingest_one",
                            lambda *a, **k: pytest.fail("a dry run must not write"))
        before = _row(pg_conn, document_id)

        report = kb_reingest.reingest(pg_conn, tenant_id=TENANT, formats=("excel",),
                                      dry_run=True)

        assert report["dry_run"] is True and report["applied"] == []
        assert _row(pg_conn, document_id) == before
        plan = next(p for p in report["plans"] if p["document_id"] == document_id)
        assert plan["planned"]["sections"] >= 1      # today's renderer ran
        assert plan["planned_status"] == "ready"

    def test_an_unreachable_object_store_is_reported_per_document(
            self, pg_conn, monkeypatch) -> None:
        """A survey of 200 documents must not abort on the first one it cannot
        fetch — the operator needs the whole picture before deciding."""
        from services.runtime.activities import _s3

        first = _seed_document(pg_conn, "Nội dung", status="ready",
                               object_key=f"kb/{TENANT}/a.xlsx", title="a.xlsx")
        second = _seed_document(pg_conn, "Nội dung", status="ready",
                                object_key=f"kb/{TENANT}/b.xlsx", title="b.xlsx")

        def _boom(key: str) -> bytes:
            if key.endswith("a.xlsx"):
                raise OSError("Could not connect to the endpoint URL")
            return _workbook()

        monkeypatch.setattr(_s3, "download_bytes_from_s3", _boom)

        report = kb_reingest.reingest(pg_conn, tenant_id=TENANT, formats=("excel",),
                                      dry_run=True)

        assert [p["document_id"] for p in report["unreadable"]] == [first]
        assert second in [p["document_id"] for p in report["plans"]]
        assert next(p for p in report["plans"]
                    if p["document_id"] == second).get("planned")

    def test_the_plan_reports_a_document_the_parser_now_refuses(
            self, pg_conn, monkeypatch) -> None:
        """A dry-run exists to show that BEFORE writing — a refused original would
        otherwise only be discovered by moving the document to ``failed``."""
        from services.runtime.activities import _s3

        document_id = _seed_document(pg_conn, "Nội dung", status="ready",
                                     object_key=f"kb/{TENANT}/x.xlsx", title="x.xlsx")
        monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: b"not-a-workbook")

        report = kb_reingest.reingest(pg_conn, tenant_id=TENANT, formats=("excel",),
                                      dry_run=True)

        refused = [p for p in report["refused"] if p["document_id"] == document_id]
        assert refused and refused[0]["refused"]
        assert report["would_change"] == []


class TestFaqSurvivesReingest:
    @staticmethod
    def _seed_sections(conn, document_id: int, ords: tuple[int, ...]) -> dict[int, int]:
        ids = {}
        with conn.cursor() as cur:
            for ord_ in ords:
                cur.execute(
                    "INSERT INTO kb_section (document_id, tenant_id, section_path, "
                    "content_hash, ord) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                    (document_id, TENANT, f"Mục {ord_}", f"h{ord_}", ord_))
                ids[ord_] = int(cur.fetchone()["id"])
        conn.commit()
        return ids

    def test_faq_survives_reingest(self, pg_conn) -> None:
        """**R-23.** ``kb_section.id`` is not stable — the resume path deletes and
        re-inserts — so the binding rides on ``(source_document_id, section_ord)``.
        This walks the real sequence: FKs NULL the pointer on delete, fresh sections
        get NEW ids, and the re-resolve puts every FAQ back on its own section."""
        document_id = _seed_document(pg_conn, "Nội dung", status="ready")
        first = self._seed_sections(pg_conn, document_id, (1, 2))
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_faq (tenant_id, question, answer, source_document_id, "
                "section_id, section_ord, section_path, status) VALUES "
                "(%s, 'Mức trực?', '200.000', %s, %s, 2, 'Mục 2', 'published') "
                "RETURNING id", (TENANT, document_id, first[2]))
            faq_id = int(cur.fetchone()["id"])
            # What `doc_ingest.clear_partial` does during the rewrite.
            cur.execute("DELETE FROM kb_section WHERE document_id = %s", (document_id,))
            cur.execute("SELECT section_id FROM kb_faq WHERE id = %s", (faq_id,))
            assert cur.fetchone()["section_id"] is None, "the FK must SET NULL"
        pg_conn.commit()
        second = self._seed_sections(pg_conn, document_id, (1, 2))
        assert second[2] != first[2], "a re-ingest must produce a NEW section id"

        binding = kb_reingest.rebind_faq(pg_conn, document_id)
        pg_conn.commit()

        assert (binding["rebound"], binding["unbound"]) == (1, [])
        with pg_conn.cursor() as cur:
            cur.execute("SELECT section_id FROM kb_faq WHERE id = %s", (faq_id,))
            assert int(cur.fetchone()["section_id"]) == second[2]

    def test_a_published_faq_left_unbound_is_reported(self, pg_conn) -> None:
        """Fail-loud, not fail-quiet: if the re-render produced fewer sections the
        FAQ cannot be re-resolved, and that must reach the operator (the CLI exits
        non-zero) instead of leaving a published answer with no source."""
        document_id = _seed_document(pg_conn, "Nội dung", status="ready")
        self._seed_sections(pg_conn, document_id, (1,))
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_faq (tenant_id, question, answer, source_document_id, "
                "section_ord, status) VALUES (%s, 'Mức?', 'x', %s, 9, 'published') "
                "RETURNING id", (TENANT, document_id))
            faq_id = int(cur.fetchone()["id"])
        pg_conn.commit()

        binding = kb_reingest.rebind_faq(pg_conn, document_id)

        assert binding["rebound"] == 0
        assert [f["id"] for f in binding["unbound"]] == [faq_id]

    def test_rebinding_is_idempotent(self, pg_conn) -> None:
        """V-19: the tool must be re-runnable with no further change."""
        document_id = _seed_document(pg_conn, "Nội dung", status="ready")
        self._seed_sections(pg_conn, document_id, (1,))
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_faq (tenant_id, question, answer, source_document_id, "
                "section_ord, status) VALUES (%s, 'Mức?', 'x', %s, 1, 'published')",
                (TENANT, document_id))
        pg_conn.commit()

        assert kb_reingest.rebind_faq(pg_conn, document_id)["rebound"] == 1
        again = kb_reingest.rebind_faq(pg_conn, document_id)
        assert (again["rebound"], again["unbound"]) == (0, [])


class TestApplyRunsTheRealPipeline:
    """``--apply`` through the PRODUCTION activity (``kb_ingest_document``), on real
    Postgres with the mock embedding backend and the object fetch patched. Proves
    the three things a re-ingest must not get wrong: the document keeps its id, the
    sections and chunks are actually rewritten by today's renderer, and a second
    run changes nothing (V-19)."""

    @staticmethod
    def _seed_scope(conn) -> int:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO kb_scope (tenant_id, business_unit, label) "
                        "VALUES (%s, %s, %s) RETURNING id",
                        (TENANT, "shop", "Khối cửa hàng"))
            scope_id = int(cur.fetchone()["id"])
        conn.commit()
        return scope_id

    def test_reingest_keeps_the_document_id_and_is_idempotent(
            self, pg_conn, pg_store, monkeypatch) -> None:
        from services.runtime.activities import _s3

        monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: _workbook())
        scope_id = self._seed_scope(pg_conn)
        object_key = f"kb/{TENANT}/phu-cap.xlsx"
        document_id = _seed_document(pg_conn, "nội dung cũ", status="ready",
                                     object_key=object_key, title="phu-cap.xlsx")
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO kb_applicability (subject_kind, subject_id, "
                        "scope_id, tenant_id) VALUES ('document', %s, %s, %s)",
                        (document_id, scope_id, TENANT))
            cur.execute("INSERT INTO kb_document_audience (document_id, tenant_id, "
                        "kind, value) VALUES (%s, %s, 'all', '')",
                        (document_id, TENANT))
        pg_conn.commit()
        row = kb_reingest.select_documents(pg_conn, tenant_id=TENANT,
                                           formats=("excel",))[0]
        plan = kb_reingest.plan_for(pg_conn, row)
        markdown = plan.pop("_markdown")

        first = kb_reingest.reingest_one(pg_conn, pg_store, row, markdown)

        assert first["document_id"] == document_id, "the row must be REUSED"
        assert first["status"] == "ready" and not first["skipped"]
        assert first["current"]["sections"] >= 1 and first["current"]["chunks"] >= 1
        assert first["faq_unbound"] == []
        with pg_conn.cursor() as cur:
            cur.execute("SELECT content, status, hash FROM kb_document WHERE id = %s",
                        (document_id,))
            after = dict(cur.fetchone())
            cur.execute("SELECT string_agg(text, '') AS t FROM kb_chunk "
                        "WHERE document_id = %s", (document_id,))
            chunk_text = cur.fetchone()["t"] or ""
        assert "Bảo vệ ca đêm" in after["content"], "today's renderer ran"
        assert after["status"] == "ready"
        assert "Bảo vệ ca đêm" in chunk_text, "the chunks hold the new rendering"
        assert after["content"] == markdown, (
            "the stored text must be exactly what the pipeline chunked — if ingest "
            "starts redacting this namespace, the refresh has to move into it")

        # V-19: run it again, nothing moves.
        row = kb_reingest.select_documents(pg_conn, tenant_id=TENANT,
                                           formats=("excel",))[0]
        plan_again = kb_reingest.plan_for(pg_conn, row)
        assert plan_again["changes"] is False, "a settled document plans no change"
        second = kb_reingest.reingest_one(pg_conn, pg_store, row,
                                          plan_again.pop("_markdown"))

        assert second["document_id"] == document_id
        assert second["current"] == first["current"]
        assert second["faq_unbound"] == []

    def test_an_faq_keeps_its_section_through_a_real_reingest(
            self, pg_conn, pg_store, monkeypatch) -> None:
        """R-23 end to end: the FAQ is bound before, the pipeline deletes and
        re-inserts the sections with new ids, and the FAQ comes out bound to the
        section with the SAME ``section_ord``."""
        from services.runtime.activities import _s3

        monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: _workbook())
        scope_id = self._seed_scope(pg_conn)
        object_key = f"kb/{TENANT}/phu-cap.xlsx"
        document_id = _seed_document(pg_conn, "nội dung cũ", status="ready",
                                     object_key=object_key, title="phu-cap.xlsx")
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO kb_applicability (subject_kind, subject_id, "
                        "scope_id, tenant_id) VALUES ('document', %s, %s, %s)",
                        (document_id, scope_id, TENANT))
        pg_conn.commit()
        row = kb_reingest.select_documents(pg_conn, tenant_id=TENANT,
                                           formats=("excel",))[0]
        kb_reingest.reingest_one(pg_conn, pg_store, row,
                                 kb_reingest.plan_for(pg_conn, row).pop("_markdown"))
        with pg_conn.cursor() as cur:
            cur.execute("SELECT id, ord FROM kb_section WHERE document_id = %s "
                        "ORDER BY ord LIMIT 1", (document_id,))
            section = dict(cur.fetchone())
            cur.execute(
                "INSERT INTO kb_faq (tenant_id, question, answer, source_document_id, "
                "section_id, section_ord, status) VALUES "
                "(%s, 'Phụ cấp ca đêm?', '200.000 đồng/ca', %s, %s, %s, 'published') "
                "RETURNING id",
                (TENANT, document_id, section["id"], section["ord"]))
            faq_id = int(cur.fetchone()["id"])
        pg_conn.commit()

        row = kb_reingest.select_documents(pg_conn, tenant_id=TENANT,
                                           formats=("excel",))[0]
        result = kb_reingest.reingest_one(
            pg_conn, pg_store, row,
            kb_reingest.plan_for(pg_conn, row).pop("_markdown"))

        assert result["faq_unbound"] == [], "a published FAQ must never be orphaned"
        with pg_conn.cursor() as cur:
            cur.execute("SELECT f.section_id, s.ord FROM kb_faq f "
                        "JOIN kb_section s ON s.id = f.section_id WHERE f.id = %s",
                        (faq_id,))
            bound = dict(cur.fetchone())
        assert bound["ord"] == section["ord"]
        assert bound["section_id"] != section["id"], "the section id DID change"
