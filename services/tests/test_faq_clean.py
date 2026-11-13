"""G3 (handoff ``kb-dialog-quality``): FAQ-sheet artefacts are stripped at PUBLISH
time, and a body that still addresses the reader leaves T1 instead of being rewritten.

Two layers, mirroring ``test_kb_faq_gate.py``:

* the cleaner as a pure function (no DB) — what it strips, what it must NOT strip,
  and the contiguity invariant that keeps R-24 ("the answer is a verbatim extract")
  true after cleaning;
* the real publish path and the backfill CLI on Postgres (``pg_conn``) — a dirty
  sheet row publishes clean, a "Bạn…" answer publishes SERVABLE with its tone finding
  only observed (R-2, spec kb-golden-90: ``needs_review`` means "do not serve", and a
  stiff voice is not a reason to withdraw a verbatim-correct answer — the serving proof
  lives in ``test_kb_tone_observe_only.py``), and the backfill is idempotent.

Every test is red when the fix is reverted: the strings are the real artefacts
counted in the kind database (281 published rows carrying "- TRẢ LỜI: ", 83 carrying
a standalone "Bạn"), and the "must NOT strip" cases are real rows too (FAQ 1046
"Tất cả điện thoại di động … bao gồm:").
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import faq_clean, faq_gen, faq_publish, faq_store
from services.runtime.knowledge.ingest import KnowledgeIngestor

from ._kb_faq_support import as_hr, file_under_hr

TENANT = "fptshop"
COLL = "policy"

#: A Q&A sheet section that is NOT a curated row (no "- Câu hỏi:" line), so it falls
#: through to the proposer and its span is the whole "- TRẢ LỜI: …" field line — the
#: exact shape that produced the 281 dirty published rows.
SHEET_DOC = """Sổ tay hỏi đáp HRQA-2026-001.

Điều 1. Cập nhật CCCD trên VssID
- TRẢ LỜI: Bạn cần truy cập trang dichvucong để cập nhật số CCCD.

Điều 2. Ngày phép hằng năm
- TRẢ LỜI (cập nhật 30/09/2026): Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""


# ── the cleaner as a pure function ──────────────────────────────────────────


@pytest.mark.parametrize("raw,expected", [
    # real rows (ids 2321 / 2379 / 2333 in the kind DB)
    ("- TRẢ LỜI: Bạn thực hiện trên máy tính, vào https://dichvucong.baohiemxahoi.gov.vn",
     "Bạn thực hiện trên máy tính, vào https://dichvucong.baohiemxahoi.gov.vn"),
    ("- TRẢ LỜI (cập nhật 30/09/2026): Nhân viên được nghỉ 12 ngày phép.",
     "Nhân viên được nghỉ 12 ngày phép."),
    # label spellings from the decision, diacritic/case-insensitive
    ("TRẢ LỜI: Nghỉ 12 ngày.", "Nghỉ 12 ngày."),
    ("Trả lời: Nghỉ 12 ngày.", "Nghỉ 12 ngày."),
    ("Câu trả lời: Nghỉ 12 ngày.", "Nghỉ 12 ngày."),
    ("TRA LOI: Nghỉ 12 ngày.", "Nghỉ 12 ngày."),
    ("TL: Nghỉ 12 ngày.", "Nghỉ 12 ngày."),
    ("A: Nghỉ 12 ngày.", "Nghỉ 12 ngày."),
])
def test_leading_answer_label_is_stripped(raw, expected):
    result = faq_clean.clean_faq_answer(raw)
    assert result.text == expected
    assert result.kinds() == [faq_clean.CLASS_LABEL]


def test_leading_persona_leadin_line_is_stripped():
    """The reported bad output: a politeness line that states no fact."""
    raw = ("Tím xin trả lời anh chị về thời gian nhận lương ạ:\n\n"
           "- Nhân viên thôi việc nhận lương vào ngày 10 tháng sau.")
    result = faq_clean.clean_faq_answer(raw)
    assert result.text == "- Nhân viên thôi việc nhận lương vào ngày 10 tháng sau."
    assert result.kinds() == [faq_clean.CLASS_LEADIN]


# ── salutation (same class of defect as the lead-in: a fact-free leading line, ──
# ── but it SHARES its line with the fact, so it is cut as a clause) ────────────

#: Every greeting shape found in the kind DB on 2026-10-13 (150 servable
#: ``long_chau`` rows, 0 ``fptshop``), grouped by its folded prefix:
#: ``chào anh/chị!`` 95 · ``chào anh/chị,`` 46 · ``chào anh/chị`` (no punctuation
#: at all) 5 · ``chào anh/ chị,`` 3 · ``chào anh/chi!`` (no diacritic) 1.
#: All 150 hold the greeting INLINE with the fact — not one owns its line.
SALUTATION_ROWS: tuple[tuple[str, str], ...] = (
    # id 2643-style: "!" terminator, bullet list behind it
    ("Chào Anh/Chị! - Trường hợp Anh/Chị tạo ngày phép trên app mRS: + Nếu chưa đến "
     "ngày nghỉ phép thì Anh/Chị được huỷ.",
     "- Trường hợp Anh/Chị tạo ngày phép trên app mRS: + Nếu chưa đến ngày nghỉ "
     "phép thì Anh/Chị được huỷ."),
    # id 2403-style: "," terminator
    ("Chào Anh/Chị, Hiện tại Công ty đang hỗ trợ chi phí cho CBNV học liên thông.",
     "Hiện tại Công ty đang hỗ trợ chi phí cho CBNV học liên thông."),
    # id 2421-style: space inside the slash form
    ("Chào Anh/ Chị, Giờ công trên App RSA có hiển thị chi tiết.",
     "Giờ công trên App RSA có hiển thị chi tiết."),
    # the diacritic-less typo ("Chi")
    ("Chào Anh/Chi! Để được hỗ trợ, Anh/Chị gửi mail đến FLC.Salary@fpt.com.",
     "Để được hỗ trợ, Anh/Chị gửi mail đến FLC.Salary@fpt.com."),
    # ids 2652/2653/2790/2791/2792/2656: NO punctuation between greeting and fact
    ("Chào Anh/Chị Mục tiêu tiếp theo của Anh/Chị là đạt level 2 chuyên môn Bác sĩ.",
     "Mục tiêu tiếp theo của Anh/Chị là đạt level 2 chuyên môn Bác sĩ."),
    # shapes the closed addressee set must also cover
    ("Xin chào quý Anh/Chị, Mức phụ cấp ăn trưa là 730.000đ.",
     "Mức phụ cấp ăn trưa là 730.000đ."),
    ("Kính chào các Anh Chị! Quy định có hiệu lực từ 01/01/2026.",
     "Quy định có hiệu lực từ 01/01/2026."),
    ("- Chào các bạn, Giờ làm việc tại shop là 8h-22h.",
     "Giờ làm việc tại shop là 8h-22h."),
)


@pytest.mark.parametrize("raw,expected", SALUTATION_ROWS)
def test_leading_salutation_sharing_a_line_with_the_fact_is_stripped(raw, expected):
    """``Chào Anh/Chị! Ngày nghỉ phép…`` → ``Ngày nghỉ phép…``.

    The clause ends at the last addressee word, so it works with "!"/"," and with
    the six live rows that have no separator at all. The fact behind it keeps its
    digits and its length: the fact-free test applies to the CLAUSE, not the line.
    """
    result = faq_clean.clean_faq_answer(raw)
    assert result.text == expected
    assert result.kinds() == [faq_clean.CLASS_SALUTATION]


def test_leading_salutation_on_its_own_line_is_stripped():
    """The line-shaped variant still works — the clause rule subsumes it."""
    raw = "Chào Anh/Chị!\nNgày nghỉ phép năm là 12 ngày."
    result = faq_clean.clean_faq_answer(raw)
    assert result.text == "Ngày nghỉ phép năm là 12 ngày."
    assert result.kinds() == [faq_clean.CLASS_SALUTATION]


@pytest.mark.parametrize("raw", [
    # "chào mừng" is not a greeting to the reader: "mừng" is not an addressee, so
    # the clause reaches nobody and nothing is cut — digits and all.
    "Chào mừng ngày 8/3, công ty tặng mỗi CBNV nữ 1 phần quà trị giá 500.000đ.",
    "Chào mừng Anh/Chị đến với FPT Retail, Anh/Chị vui lòng đọc nội quy.",
    "Chào hỏi khách hàng là bước đầu tiên trong quy trình bán hàng tại shop.",
    # a greeting verb with no addressee behind it at all
    "Chào: nội dung quy định về việc đón tiếp khách hàng.",
    # an addressee line that is not a greeting
    "Anh/Chị vui lòng gửi mail đến phòng nhân sự.",
])
def test_a_greeting_that_states_content_is_never_stripped(raw):
    """Positive evidence required: greeting verb + a CLOSED addressee word."""
    result = faq_clean.clean_faq_answer(raw)
    assert result.text == raw.strip()
    assert result.removed == ()


def test_a_salutation_only_body_is_left_alone():
    """Cleaning must never empty an answer, greeting or not."""
    result = faq_clean.clean_faq_answer("Chào Anh/Chị!")
    assert result.text == "Chào Anh/Chị!"
    assert result.removed == ()


def test_stacked_label_salutation_and_signoff_are_all_stripped():
    """The real worst case: sheet label, then greeting, then sign-off."""
    result = faq_clean.clean_faq_answer(
        "- TRẢ LỜI (cập nhật 30/09/2026): Chào Anh/Chị! Nghỉ 12 ngày. Trân trọng.")
    assert result.text == "Nghỉ 12 ngày."
    assert result.kinds() == [faq_clean.CLASS_LABEL, faq_clean.CLASS_SALUTATION,
                              faq_clean.CLASS_SIGNOFF]


def test_salutation_then_leadin_are_both_stripped():
    """Two fact-free leading lines stack: greeting first, then the meta lead-in."""
    result = faq_clean.clean_faq_answer(
        "Chào Anh/Chị! Tím xin trả lời anh chị về thời gian nhận lương ạ:\n"
        "- Lương được trả vào ngày 15.")
    assert result.text == "- Lương được trả vào ngày 15."
    assert result.kinds() == [faq_clean.CLASS_LEADIN, faq_clean.CLASS_SALUTATION]


@pytest.mark.parametrize("raw,_expected", SALUTATION_ROWS)
def test_salutation_cleaning_is_idempotent(raw, _expected):
    """A second pass removes nothing — what the backfill's rerun proves at scale."""
    once = faq_clean.clean_faq_answer(raw)
    twice = faq_clean.clean_faq_answer(once.text)
    assert twice.text == once.text
    assert twice.removed == ()


@pytest.mark.parametrize("raw,_expected", SALUTATION_ROWS)
def test_salutation_result_stays_a_contiguous_extract(raw, _expected):
    """R-24 condition 1: the greeting is cut as a PREFIX, nothing is rewritten."""
    assert faq_clean.clean_faq_answer(raw).text in raw


def test_the_salutation_rule_is_shared_with_the_dialog_scorer():
    """One definition of "this is a greeting" (§6.4), used by both gates.

    The eval's ``salutation`` artefact check imports this very function, so the
    publish-time stripper and the dialog measurement can never disagree about what
    a greeting is.
    """
    from services.runtime.ai.eval import kb_golden_dialog as dlg

    assert faq_clean.salutation_span("Chào Anh/Chị! Nghỉ 12 ngày.") > 0
    assert faq_clean.salutation_span("Chào mừng ngày 8/3 tại shop.") == 0
    assert dlg.salutation_artefact("Chào Anh/Chị! Nghỉ 12 ngày.") is True
    assert dlg.salutation_artefact("Chào mừng ngày 8/3 tại shop.") is False


@pytest.mark.parametrize("raw,expected", [
    ("Nhân viên được nghỉ 12 ngày phép mỗi năm.\nTrân trọng.",
     "Nhân viên được nghỉ 12 ngày phép mỗi năm."),
    ("Nhân viên được nghỉ 12 ngày. Cảm ơn anh chị đã quan tâm.",
     "Nhân viên được nghỉ 12 ngày."),
])
def test_trailing_signoff_is_stripped(raw, expected):
    result = faq_clean.clean_faq_answer(raw)
    assert result.text == expected
    assert result.kinds() == [faq_clean.CLASS_SIGNOFF]


def test_stacked_label_and_signoff_are_both_stripped():
    result = faq_clean.clean_faq_answer("- TRẢ LỜI: Nghỉ 12 ngày. Trân trọng.")
    assert result.text == "Nghỉ 12 ngày."
    assert result.kinds() == [faq_clean.CLASS_LABEL, faq_clean.CLASS_SIGNOFF]


@pytest.mark.parametrize("raw", [
    # FAQ 1046 in the kind DB: a colon-terminated line that INTRODUCES the facts.
    "Tất cả điện thoại di động do công ty đang kinh doanh, bao gồm:\niPhone\nAndroid",
    # a colon-terminated lead-in carrying a NUMBER is content, never scaffolding
    "Mức phụ cấp gồm 3 loại sau:\n- Ăn trưa 730.000đ",
    "Nhân viên được nghỉ 12 ngày phép, cụ thể:\n- Phép năm: 12 ngày",
    # "Anh/Chị" folds to anh/chi — not an answer label
    "Anh/Chị: vui lòng gửi mail đến phòng nhân sự.",
    # a sign-off-looking sentence that carries a fact is kept
    "Cảm ơn anh chị đã nộp đủ 6 tháng BHXH trong 12 tháng trước khi sinh.",
    # nothing to strip
    "Nhân viên được nghỉ 12 ngày phép mỗi năm.",
])
def test_content_is_never_stripped(raw):
    result = faq_clean.clean_faq_answer(raw)
    assert result.text == raw.strip()
    assert result.removed == ()


def test_a_label_only_body_is_left_alone():
    """Cleaning must never empty an answer — there would be nothing to serve."""
    result = faq_clean.clean_faq_answer("- TRẢ LỜI:")
    assert result.text == "- TRẢ LỜI:"
    assert result.removed == ()


@pytest.mark.parametrize("raw", [
    "- TRẢ LỜI: Bạn thực hiện trên máy tính.",
    "Tím xin trả lời anh chị ạ:\n- Nhân viên nhận lương ngày 10.",
    "Nghỉ 12 ngày.\nTrân trọng.",
    "Tất cả điện thoại, bao gồm:\niPhone",
    "- TRẢ LỜI: Nghỉ 12 ngày. Trân trọng.",
])
def test_result_stays_a_contiguous_extract(raw):
    """R-24 condition 1 survives cleaning: the body is still an exact substring."""
    assert faq_clean.clean_faq_answer(raw).text in raw


def test_contiguity_breach_raises(monkeypatch):
    """The invariant is ASSERTED, not assumed — a stripper that rewrote the body
    (rather than cutting a prefix) must fail loud instead of shipping prose.

    Patched at ``ALL_RULES`` (the tuple the pass actually walks) rather than at a
    module attribute: the strippers moved to :mod:`faq_clean_rules` and are bound
    into that tuple at import, so patching the function alone would be a no-op and
    this test would pass while proving nothing.
    """
    monkeypatch.setattr(faq_clean, "ALL_RULES", (
        (faq_clean.CLASS_LABEL,
         lambda body, **kw: ("Nghỉ mười hai ngày.", "- TRẢ LỜI: ")),))
    with pytest.raises(ValueError, match="đoạn trích liền"):
        faq_clean.clean_faq_answer("- TRẢ LỜI: Nghỉ 12 ngày.")


def test_the_rules_split_kept_every_public_name(monkeypatch):
    """``faq_clean_rules`` is an internal split, not a new import surface.

    ``faq_publish`` / ``faq_promote`` / ``faq_gen`` and these tests reach the rules
    through ``faq_clean``; this pins the re-export so the split cannot quietly
    break a caller (``faq_gen`` does ``from .faq_clean import fold_label``).
    """
    from services.runtime.knowledge import faq_clean_rules as rules

    for name in ("CLASS_LABEL", "CLASS_LEADIN", "CLASS_SALUTATION", "CLASS_SIGNOFF",
                 "ANSWER_LABELS", "LEADIN_MARKERS", "LEADIN_SELF_REFS",
                 "SIGNOFF_MARKERS", "MAX_SIGNOFF_WORDS", "MAX_SALUTATION_WORDS",
                 "SALUTATION_ADDRESSEES", "fold_label", "removed_kind",
                 "salutation_span"):
        assert getattr(faq_clean, name) is getattr(rules, name), name
    assert faq_gen._fold_label("TRẢ LỜI") == rules.fold_label("TRẢ LỜI") == "tra loi"


# ── span lists (what the router actually serves) ────────────────────────────


def test_spans_clean_head_and_tail_only():
    spans, removed = faq_clean.clean_answer_spans(
        ["- TRẢ LỜI: Nghỉ 12 ngày.", "Áp dụng từ 2026.", "Trân trọng."])
    assert spans == ["Nghỉ 12 ngày.", "Áp dụng từ 2026."]
    assert [faq_clean.removed_kind(r) for r in removed] == [
        faq_clean.CLASS_LABEL, faq_clean.CLASS_SIGNOFF]


def test_a_span_that_is_only_a_label_is_dropped():
    spans, removed = faq_clean.clean_answer_spans(["- TRẢ LỜI:", "Nghỉ 12 ngày."])
    assert spans == ["Nghỉ 12 ngày."]
    assert [faq_clean.removed_kind(r) for r in removed] == [faq_clean.CLASS_LABEL]


def test_a_mid_answer_signoff_like_line_is_kept():
    """Only the LAST span may lose a sign-off; a middle line is content."""
    spans, removed = faq_clean.clean_answer_spans(
        ["Nghỉ 12 ngày.", "Trân trọng.", "Áp dụng từ 2026."])
    assert spans == ["Nghỉ 12 ngày.", "Trân trọng.", "Áp dụng từ 2026."]
    assert removed == []


def test_spans_are_never_all_dropped():
    spans, removed = faq_clean.clean_answer_spans(["Trân trọng."])
    assert spans == ["Trân trọng."] and removed == []


# ── the pronoun decision (observe, never rewrite — R-2) ────────────────────


def test_banned_pronoun_is_observed_instead_of_rewritten():
    body = "Bạn cần truy cập trang dichvucong để cập nhật số CCCD."
    result = faq_clean.clean_faq_answer(f"- TRẢ LỜI: {body}")
    assert result.text == body, "the fact sentence must survive byte-for-byte"
    assert faq_clean.pronoun_issues(result.text) == ["wrong_pronoun:bạn"]


@pytest.mark.parametrize("body", [
    "Nhân viên được nghỉ 12 ngày phép mỗi năm.",
    # kb_tone.PRONOUN_EXCEPTIONS: "bạn đời" is a spouse, not an address
    "Chế độ áp dụng cho bạn đời của người lao động.",
])
def test_clean_bodies_have_no_tone_finding(body):
    assert faq_clean.pronoun_issues(body) == []


# ── the real publish path on Postgres ───────────────────────────────────────


def _scope(conn, tenant=TENANT, business_unit=None) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (tenant, business_unit, f"{tenant}·{business_unit or 'all'}"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, *, markdown=SHEET_DOC, code="HRQA-2026-001", scope_ids=None,
            title="Sổ tay hỏi đáp") -> int:
    result = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title=title, doc_code=code,
        scope_ids=scope_ids, audience=[{"kind": "all"}])
    # v2 R-25: a document belongs to a category with an owning department, else no one
    # may act on its FAQ — file it the way every FAQ suite does.
    file_under_hr(conn, int(result["document_id"]))
    conn.commit()
    return int(result["document_id"])


def _sections(conn, document_id: int):
    from services.runtime.knowledge import faq_gate as gate
    from services.runtime.knowledge.structure import split_sections

    doc = gate.load_document(conn, TENANT, document_id)
    eligible = gate.load_sections(conn, TENANT, document_id, doc["content"])
    return [s for s in split_sections(doc["content"]) if int(s.ord) in eligible]


def _derive(conn, document_id: int, **kwargs):
    proposals = faq_gen.propose_for_sections(
        _sections(conn, document_id), tenant_id=TENANT, mock=True)
    report = faq_publish.publish_derived(conn, TENANT, document_id, proposals,
                                         actor="test", **kwargs)
    conn.commit()
    _release(conn, report.published_faq_ids)
    return proposals, report


def _release(conn, faq_ids) -> None:
    """R-19: the gate now ADMITS into the approval chain; walk it to ``published``.

    Each step is taken by the role its ``kb_approval_stage`` row names and the loop
    length comes from the chain, so a 2-level chain works unchanged (the chain is data).
    The chain itself is covered by ``test_kb_faq_approval.py``.
    """
    from services.runtime.knowledge import faq_approval

    chain = faq_approval.load_chain(conn, TENANT)
    for faq_id in list(faq_ids or ()):
        for _ in range(len(chain) + 1):
            row = faq_store.get_faq(conn, TENANT, faq_id)
            stage = faq_approval.pending_stage(chain, row)
            if stage is None:
                break
            if stage.granularity == faq_approval.GRANULARITY_PER_DOCUMENT:
                faq_approval.approve_document(
                    conn, TENANT, int(row["source_document_id"]), actor="test",
                    roles=as_hr(stage.role), stage_key=stage.stage_key)
            else:
                faq_approval.approve(conn, TENANT, faq_id, actor="test",
                                     roles=as_hr(stage.role))
    conn.commit()


def _published(conn):
    return faq_store.list_faq(conn, TENANT, status="published", limit=50)


def test_publish_strips_the_sheet_label_from_answer_and_spans(pg_conn):
    doc = _ingest(pg_conn, scope_ids=[_scope(pg_conn)])
    proposals, report = _derive(pg_conn, doc)
    # the proposer really did carry the artefact — otherwise this test proves nothing
    assert any(s.startswith("- TRẢ LỜI")
               for faq in proposals.faqs for s in faq.answer_spans)
    assert report.published_faq_ids
    rows = _published(pg_conn)
    assert rows, "nothing published"
    for row in rows:
        assert not row["answer"].lstrip().startswith("- TRẢ LỜI")
        assert "TRẢ LỜI" not in row["answer"]
        for span in row["answer_spans"]:
            text = span if isinstance(span, str) else span.get("text", "")
            assert "TRẢ LỜI" not in text
        # answer and spans must agree — the router prefers the spans
        assert row["answer"] == "\n".join(
            (s if isinstance(s, str) else s.get("text", "")).strip()
            for s in row["answer_spans"])


def test_published_answers_are_still_verbatim_in_the_source(pg_conn):
    """Cleaning may not break the gate's own guarantee (R-24 condition 1)."""
    from services.runtime.knowledge import faq_gate as gate

    doc = _ingest(pg_conn, scope_ids=[_scope(pg_conn)])
    _derive(pg_conn, doc)
    loaded = gate.load_sections(pg_conn, TENANT, doc,
                                gate.load_document(pg_conn, TENANT, doc)["content"])
    by_id = {int(s["id"]): s["text"] for s in loaded.values()}
    rows = _published(pg_conn)
    assert rows
    for row in rows:
        source = by_id[int(row["section_id"])]
        spans = [s if isinstance(s, str) else s.get("text", "")
                 for s in row["answer_spans"]]
        assert gate.verify_spans(source, spans).ok
        for span in spans:
            assert span.strip() in source, "span is no longer a contiguous extract"


def test_a_pronoun_answer_publishes_servable(pg_conn):
    """R-2: the tone finding does not reach ``needs_review`` (nothing is withdrawn)."""
    doc = _ingest(pg_conn, scope_ids=[_scope(pg_conn)])
    _derive(pg_conn, doc)
    rows = {row["question"]: row for row in _published(pg_conn)}
    dirty = [r for r in rows.values() if "Bạn" in r["answer"]]
    clean = [r for r in rows.values() if "Bạn" not in r["answer"]]
    assert dirty and clean, f"need both cases, got {[r['answer'][:40] for r in rows.values()]}"
    for row in dirty + clean:
        assert row["status"] == "published", "the answer is kept, not thrown away"
        assert row["needs_review"] is False
        assert row["needs_review_reason"] is None


def test_the_serving_flag_is_never_set_for_tone(pg_conn):
    """Boundary check: the flag the serving SQL honours is NOT the tone signal.

    Asserted against ``kb_answer_router._FAQ_SQL`` itself (read-only) so this cannot
    silently rot if the router's T1 predicate is ever changed.
    """
    from services.runtime.ai import kb_answer_router

    assert "NOT f.needs_review" in kb_answer_router._FAQ_SQL
    assert "f.status = 'published'" in kb_answer_router._FAQ_SQL

    doc = _ingest(pg_conn, scope_ids=[_scope(pg_conn)])
    _derive(pg_conn, doc)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT answer FROM kb_faq WHERE tenant_id = %s AND source_document_id = %s "
            "AND status = 'published' AND NOT needs_review", (TENANT, doc))
        servable = [r["answer"] for r in cur.fetchall()]
    assert servable, "the clean answer must still be servable"
    assert any("Bạn" in a for a in servable), (
        "R-2: a verbatim-correct 'Bạn…' answer must stay in T1 — tone is observed only")


def test_rerunning_the_publish_gate_is_still_idempotent(pg_conn):
    """Cleaning must not make every run look like a change (dedupe still works)."""
    doc = _ingest(pg_conn, scope_ids=[_scope(pg_conn)])
    _derive(pg_conn, doc)
    before = {r["id"]: r["revision"] for r in _published(pg_conn)}
    _p, second = _derive(pg_conn, doc)
    after = {r["id"]: r["revision"] for r in _published(pg_conn)}
    assert second.published_faq_ids == [], "a clean row was republished"
    assert second.conflict_ids == [], "cleaning created a false value conflict"
    assert before == after


# ── the backfill CLI (rows published before this gate existed) ──────────────


def _legacy_row(conn, *, answer: str, question: str, document_id: int,
                section_id: int) -> int:
    """A row written the pre-G3 way: dirty answer + dirty spans, published."""
    faq_id = faq_store.insert_faq(
        conn, TENANT, question=question, answer=answer, answer_spans=[answer],
        document_id=document_id, section_id=section_id, origin="generated",
        status="published", published_by="test:legacy")
    conn.commit()
    return faq_id


def test_backfill_cleans_observes_and_is_idempotent(pg_conn):
    doc = _ingest(pg_conn, scope_ids=[_scope(pg_conn)])
    section_id = int(_published_section(pg_conn, doc))
    dirty = _legacy_row(
        pg_conn, question="Cập nhật CCCD thế nào?", document_id=doc,
        section_id=section_id,
        answer="- TRẢ LỜI: Bạn cần truy cập trang dichvucong để cập nhật số CCCD.")
    tidy = _legacy_row(
        pg_conn, question="Nghỉ phép bao nhiêu ngày?", document_id=doc,
        section_id=section_id,
        answer="Nhân viên được nghỉ 12 ngày phép mỗi năm.")

    # 1. dry-run reports but writes NOTHING
    report = faq_clean.clean_published_faqs(pg_conn, TENANT, apply=False)
    pg_conn.rollback()
    assert report.cleaned >= 1
    assert report.by_class.get(faq_clean.CLASS_LABEL, 0) >= 1
    assert report.tone_observed >= 1
    assert faq_store.get_faq(pg_conn, TENANT, dirty)["answer"].startswith("- TRẢ LỜI")

    # 2. apply cleans the body, keeps the fact, and leaves the row IN T1 (R-2)
    applied = faq_clean.clean_published_faqs(pg_conn, TENANT, apply=True)
    pg_conn.commit()
    assert applied.cleaned >= 1
    row = faq_store.get_faq(pg_conn, TENANT, dirty)
    assert row["answer"] == "Bạn cần truy cập trang dichvucong để cập nhật số CCCD."
    assert row["answer_spans"] == [row["answer"]]
    assert row["status"] == "published" and row["needs_review"] is False
    assert row["needs_review_reason"] is None
    # an already-clean row is untouched (no revision churn)
    assert faq_store.get_faq(pg_conn, TENANT, tidy)["needs_review"] is False

    # 3. a second run changes nothing (the finding is still REPORTED, never written)
    again = faq_clean.clean_published_faqs(pg_conn, TENANT, apply=True)
    pg_conn.commit()
    assert again.cleaned == 0 and again.tone_observed >= 1


def test_backfill_strips_a_legacy_salutation_and_keeps_the_fact(pg_conn):
    """The 150 live ``long_chau`` rows: greeting inline, fact right behind it."""
    doc = _ingest(pg_conn, scope_ids=[_scope(pg_conn)])
    section_id = int(_published_section(pg_conn, doc))
    greeted = _legacy_row(
        pg_conn, question="Giờ công hiển thị ở đâu?", document_id=doc,
        section_id=section_id,
        answer="Chào Anh/Chị, Giờ công trên App RSA có hiển thị chi tiết, "
               "Anh/Chị vui lòng vào mục báo cáo giờ công.")
    welcome = _legacy_row(
        pg_conn, question="Ngày 8/3 có quà không?", document_id=doc,
        section_id=section_id,
        answer="Chào mừng ngày 8/3, công ty tặng mỗi CBNV nữ 1 phần quà.")

    report = faq_clean.clean_published_faqs(pg_conn, TENANT, apply=True)
    pg_conn.commit()
    assert report.by_class.get(faq_clean.CLASS_SALUTATION, 0) == 1, report.as_dict()

    row = faq_store.get_faq(pg_conn, TENANT, greeted)
    assert row["answer"] == ("Giờ công trên App RSA có hiển thị chi tiết, "
                             "Anh/Chị vui lòng vào mục báo cáo giờ công.")
    assert row["answer_spans"] == [row["answer"]]
    assert row["needs_review"] is False, "no banned pronoun ⇒ still servable at T1"
    # "Chào mừng …" reaches no addressee ⇒ content, left exactly as it was
    assert faq_store.get_faq(pg_conn, TENANT, welcome)["answer"].startswith(
        "Chào mừng ngày 8/3")

    again = faq_clean.clean_published_faqs(pg_conn, TENANT, apply=True)
    pg_conn.commit()
    assert again.cleaned == 0 and again.by_class == {}


def test_backfill_never_clears_a_source_changed_flag(pg_conn):
    """ADR-0055 §6b: a flag a human must resolve is not ours to reset."""
    from services.runtime.knowledge import faq_gate as gate

    doc = _ingest(pg_conn, scope_ids=[_scope(pg_conn)])
    faq_id = _legacy_row(pg_conn, question="Nghỉ phép bao nhiêu ngày?",
                         document_id=doc, section_id=int(_published_section(pg_conn, doc)),
                         answer="Nhân viên được nghỉ 12 ngày phép mỗi năm.")
    faq_store.update_faq(pg_conn, TENANT, faq_id, needs_review=True,
                         needs_review_reason=gate.REASON_SOURCE_CHANGED)
    pg_conn.commit()

    faq_clean.clean_published_faqs(pg_conn, TENANT, apply=True)
    pg_conn.commit()
    row = faq_store.get_faq(pg_conn, TENANT, faq_id)
    assert row["needs_review"] is True
    assert row["needs_review_reason"] == gate.REASON_SOURCE_CHANGED


def _published_section(conn, document_id: int) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_section WHERE document_id = %s ORDER BY ord "
                    "LIMIT 1", (int(document_id),))
        return int(cur.fetchone()["id"])
