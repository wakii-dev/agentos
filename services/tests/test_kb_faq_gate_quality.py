"""kb-faq-admin-restore T-3 (R-3, R-4; RCA F-6, §2.2): the gate checks what an answer SAYS
and whether a question stands alone, and one document never releases two near-duplicates.

Fixtures are minimal SYNTHETIC strings modelled on v3 doc 308 (no HR text):

* FAQ 3998 / 4003 — the answer is only the clause heading ``"Đối với CBNV level 2:"`` /
  ``"Đối với CBNV level 4 trở lên:"`` ⇒ ``answer_heading_only``;
* FAQ 3999 — "Điều kiện để được hưởng chế độ FPT Care là gì?" answered from the level-2
  block: the question lost "level 2" ⇒ ``question_missing_qualifier``;
* the lô of 9 FAQs, 7 of them near-duplicates (0.92–0.975) published together ⇒ only the
  distinct ones are released (R-4).

And the OQ-8 condition: v2 Sonnet-era FAQs of the same contents (doc 13 / 59 shapes from
the RCA) pass — 0 false-block. The full corpus check runs in the FAQ golden (T-11).

Every test is red when its piece is reverted (the reasons / detectors / hold are new).
"""
from __future__ import annotations

import math

import pytest

from services.api._kb_db import kb_connection
from services.api.config import get_embedding_dim
from services.runtime.knowledge import faq_derived, faq_gate as gate, faq_gate_text, faq_store
from services.runtime.knowledge.faq_gen import PROPOSER_CURATED, PROPOSER_LLM, FaqProposal
from services.runtime.knowledge.structure import split_sections
from services.tests._kb_doc_fixtures import TENANT, doc, scope, section_of

#: v3 doc 308 shape: a PDF clause per audience inside one Điều.
FPT_CARE = """Điều 2. Đối tượng và điều kiện áp dụng
1. Đối với CBNV level 2:
- Có thâm niên làm việc tại công ty từ 5 năm trở lên.
2. Đối với CBNV level 4 trở lên:
- Có thâm niên làm việc tại công ty từ 3 năm trở lên.
Điều 3. Hiệu lực thi hành
Quyết định có hiệu lực kể từ ngày 01/06/2023.
Trưởng các phòng ban chịu trách nhiệm thi hành Quyết định này.
"""


def _sections() -> dict[int, dict]:
    return {s.ord: {"id": s.ord + 1, "ord": s.ord, "section_path": s.section_path,
                    "text": s.text} for s in split_sections(FPT_CARE)}


def _ord_of(needle: str) -> int:
    return next(o for o, s in _sections().items() if needle in s["text"])


def _proposal(question: str, *spans: str, needle: str | None = None,
              proposer: str = PROPOSER_LLM) -> FaqProposal:
    return FaqProposal(section_ord=_ord_of(needle or spans[0]), question=question,
                       answer_spans=tuple(spans), proposer=proposer)


# ── vocabulary of the journal ────────────────────────────────────────────────


def test_both_new_reasons_are_bounded_vocabulary_and_revisable():
    for reason in (gate.REASON_ANSWER_HEADING_ONLY, gate.REASON_QUESTION_MISSING_QUALIFIER):
        assert reason in gate.REASONS and reason in gate.REVISABLE_REASONS
        assert reason.isascii() and reason == reason.lower()


# ── R-3 detectors (pure) ─────────────────────────────────────────────────────


@pytest.mark.parametrize("answer", [
    "Đối với CBNV level 2:",            # FAQ 3998
    "Đối với CBNV level 4 trở lên:",    # FAQ 4003
    "1. Đối với CBNV level 2:",
    "Điều 3. Hiệu lực thi hành",        # repeats a heading line
    "Hiệu lực",                         # equals a heading line (2 words: not the word rule)
])
def test_heading_only_answers_are_caught(answer):
    headings = ["Điều 3. Hiệu lực thi hành", "Hiệu lực"]
    assert faq_gate_text.is_heading_only(answer, context_lines=headings, min_words=2)


def test_a_single_bare_token_is_below_the_minimum_word_count():
    assert faq_gate_text.is_heading_only("Có.", min_words=2)
    assert not faq_gate_text.is_heading_only("Có.", min_words=1)


@pytest.mark.parametrize("answer", [
    "- Có thâm niên làm việc tại công ty từ 5 năm trở lên.",
    "Quyết định có hiệu lực kể từ ngày 01/06/2023.",
    # A bare clause line is CONTENT, not a heading (no false block on "1. …" answers).
    "1. Nhân viên được nghỉ 12 ngày phép mỗi năm.",
    # A heading followed by its content is an answer.
    "Đối với CBNV level 2:\n- Có thâm niên làm việc tại công ty từ 5 năm trở lên.",
])
def test_informative_answers_are_not_heading_only(answer):
    assert not faq_gate_text.is_heading_only(
        answer, context_lines=["Điều 2. Đối tượng và điều kiện áp dụng",
                               "1. Đối với CBNV level 2:"], min_words=2)


def test_the_word_minimum_is_a_setting_not_a_constant(monkeypatch):
    from services.runtime import kb_settings_store

    monkeypatch.setattr(kb_settings_store, "effective",
                        lambda key, store=None: 6 if key == "kb.faq.answer_min_words" else None)
    assert faq_gate_text.is_heading_only("Nghỉ 12 ngày mỗi năm.")
    monkeypatch.setattr(kb_settings_store, "effective",
                        lambda key, store=None: 2 if key == "kb.faq.answer_min_words" else None)
    assert not faq_gate_text.is_heading_only("Nghỉ 12 ngày mỗi năm.")


def test_missing_level_is_reported_and_any_spelling_of_it_satisfies():
    context = "Điều 2. Đối tượng và điều kiện áp dụng\n1. Đối với CBNV level 2:"
    assert faq_gate_text.missing_qualifiers(
        "Điều kiện để được hưởng chế độ FPT Care là gì?", context) == ["level 2"]   # 3999
    for complete in ("Nhân viên level 2 có thâm niên bao nhiêu năm được hưởng FPT Care?",
                     "CBNV cấp 2 cần thâm niên bao lâu?", "nv lv2 can tham nien bao lau"):
        assert faq_gate_text.missing_qualifiers(complete, context) == [], complete
    assert faq_gate_text.missing_qualifiers(
        "Nhân viên level 4 cần thâm niên bao lâu?", context) == ["level 2"], "wrong level"


def test_an_enumeration_is_satisfied_by_any_of_its_values():
    assert faq_gate_text.missing_qualifiers(
        "Lương cấp 3 là bao nhiêu?", "Phụ lục 1. Bảng lương cấp 1 đến cấp 5") == []
    assert faq_gate_text.missing_qualifiers(
        "Nhân viên thử việc có được nghỉ phép không?",
        "Đối với nhân viên chính thức và thử việc:") == []


def test_ordinary_heading_words_are_not_qualifiers():
    for heading in ("Điều 3. Quản lý hồ sơ nhân sự FPT Shop", "Đối tượng áp dụng",
                    "Vai trò và trách nhiệm", "Đối với CBNV:"):
        assert faq_gate_text.missing_qualifiers("Hồ sơ gồm những gì?", heading) == [], heading


# ── R-3 in the gate (pure + PG for the visible scopes) ───────────────────────


def _quality(question: str, *spans: str, needle: str | None = None) -> gate.GateOutcome:
    from services.runtime.knowledge import faq_gen_context as ctx_mod

    sections = _sections()
    proposal = _proposal(question, *spans, needle=needle)
    text = sections[proposal.section_ord]["text"]
    ctx = ctx_mod.build_context(sections, proposal.section_ord)
    return gate.verify_answer_quality(
        question, spans, heading_lines=ctx_mod.heading_lines(ctx, text, spans),
        qualifier_context=ctx_mod.qualifier_context(ctx, text, spans), min_words=2)


def test_faq_3998_and_4003_shape_answer_heading_only():
    out = _quality("Chế độ này áp dụng cho đối tượng nào?", "1. Đối với CBNV level 2:")
    assert not out.ok and out.reason == gate.REASON_ANSWER_HEADING_ONLY
    out = _quality("Đối tượng nào được hưởng chế độ FPT Care?",
                   "2. Đối với CBNV level 4 trở lên:")
    assert not out.ok and out.reason == gate.REASON_ANSWER_HEADING_ONLY


def test_faq_3999_shape_question_missing_qualifier():
    out = _quality("Điều kiện để được hưởng chế độ FPT Care là gì?",
                   "- Có thâm niên làm việc tại công ty từ 5 năm trở lên.")
    assert not out.ok and out.reason == gate.REASON_QUESTION_MISSING_QUALIFIER
    assert "level 2" in out.detail


@pytest.mark.parametrize("question,span", [
    # v2 doc 13 (Sonnet) shapes
    ("Quyết định này có hiệu lực từ ngày nào?", "Quyết định có hiệu lực kể từ ngày 01/06/2023."),
    ("Ai chịu trách nhiệm thi hành quyết định?",
     "Trưởng các phòng ban chịu trách nhiệm thi hành Quyết định này."),
    # v2 doc 59 (Sonnet): the question always kept its level
    ("Nhân viên level 2 có thâm niên bao nhiêu năm được hưởng chế độ FPT Care?",
     "- Có thâm niên làm việc tại công ty từ 5 năm trở lên."),
    ("CBNV level 4 trở lên cần thâm niên bao lâu để hưởng FPT Care?",
     "- Có thâm niên làm việc tại công ty từ 3 năm trở lên."),
])
def test_v2_sonnet_faqs_are_not_false_blocked(question, span):
    out = _quality(question, span)
    assert out.ok, out.detail


def test_verify_proposal_runs_spans_then_quality_and_spares_curated_rows():
    with kb_connection() as conn:
        sections = _sections()
        bad = _proposal("Điều kiện để được hưởng chế độ FPT Care là gì?",
                        "- Có thâm niên làm việc tại công ty từ 5 năm trở lên.")
        out = gate.verify_proposal(conn, TENANT, sections, bad)
        assert out.reason == gate.REASON_QUESTION_MISSING_QUALIFIER
        paraphrased = _proposal("Điều kiện level 2?", "Thâm niên 5 năm",
                                needle="5 năm trở lên")
        assert gate.verify_proposal(conn, TENANT, sections, paraphrased).reason == \
            gate.REASON_ANSWER_NOT_VERBATIM, "spans are checked first, against section_text"
        curated = _proposal("Điều kiện để được hưởng chế độ FPT Care là gì?",
                            "- Có thâm niên làm việc tại công ty từ 5 năm trở lên.",
                            proposer=PROPOSER_CURATED)
        assert gate.verify_proposal(conn, TENANT, sections, curated).ok, \
            "HR-approved wording is not second-guessed"


def _bu(code: str, label: str, parent: int) -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO kb_scope (tenant_id, business_unit, label, parent_id) "
                    "VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                    "DO UPDATE SET label = EXCLUDED.label RETURNING id",
                    (TENANT, code, label, parent))
        scope_id = int(cur.fetchone()["id"])
        conn.commit()
    return scope_id


def test_a_business_unit_is_a_qualifier_unless_it_is_the_documents_own():
    own = scope(TENANT, label="FPTShop · Toàn công ty")
    child = _bu("dien_may_xl", "Điện máy XL", own)
    _bu("nha_thuoc_abc", "Nhà thuốc ABC", own)
    text = ("Phụ cấp xăng xe cho nhân viên Điện máy XL:\n- 300.000 đồng mỗi tháng.\n"
            "Phụ cấp xăng xe cho nhân viên Nhà thuốc ABC:\n- 500.000 đồng mỗi tháng.")
    sections = {0: {"id": 1, "ord": 0, "section_path": "", "text": text}}
    proposal = FaqProposal(section_ord=0, question="Phụ cấp xăng xe bao nhiêu?",
                           answer_spans=("- 300.000 đồng mỗi tháng.",), proposer=PROPOSER_LLM)
    with kb_connection() as conn:
        out = gate.verify_proposal(conn, TENANT, sections, proposal, [own])
        assert out.reason == gate.REASON_QUESTION_MISSING_QUALIFIER and "Điện máy XL" in out.detail
        assert gate.verify_proposal(conn, TENANT, sections, proposal, [child]).ok, \
            "the document's own unit is carried by applicability, not by each question"


# ── OQ-8: the three causes of the 16 v2-Sonnet false blocks (golden 2026-10-22) ──
# Each test is red when its fix is reverted; the strings are synthetic, modelled on the
# flagged FAQs (doc 8 FAQ 160–172, doc 92 FAQ 1672–1673, FAQ 737, FAQ 1047).


def _quality_in(markdown: str, question: str, span: str) -> gate.GateOutcome:
    from services.runtime.knowledge import faq_gen_context as ctx_mod

    sections = {s.ord: {"section_path": s.section_path, "text": s.text}
                for s in split_sections(markdown)}
    ord_ = next(o for o, s in sections.items() if span in s["text"])
    text = sections[ord_]["text"]
    ctx = ctx_mod.build_context(sections, ord_)
    return gate.verify_answer_quality(
        question, [span], heading_lines=ctx_mod.heading_lines(ctx, text, [span]),
        qualifier_context=ctx_mod.qualifier_context(ctx, text, [span]), min_words=2)


#: doc 8 shape: ONE article is for managers; the rest of the document names no other role.
MANAGER_ARTICLE = """Điều 5. Những điều CBNV Công ty không được phép làm
1. Không được phép chia sẻ thông tin mật của Công ty.
Điều 6. Quy định với cán bộ quản lý Công ty từ cấp L4 trở lên
1. Không bình luận, chia sẻ quan điểm trái ngược với quan điểm chính thức của Công ty.
"""

#: doc 92 shape: a one-section salary table that is entirely about pharmacists.
PHARMACIST_TABLE = """Chính sách tăng/hạ lương theo Level dược sĩ và thâm niên:
- Tăng 1 level: tăng 1 bậc lương tương ứng mức 600.000 đồng/tháng
- Hạ 1 level: hạ 1 bậc lương tương ứng mức 600.000 đồng/tháng
"""


def test_an_audience_the_whole_article_is_about_is_not_a_missing_qualifier():
    out = _quality_in(MANAGER_ARTICLE,
                      "Nhân viên được phép bình luận quan điểm gì về hoạt động của Công ty?",
                      "1. Không bình luận, chia sẻ quan điểm trái ngược với quan điểm chính "
                      "thức của Công ty.")
    assert out.ok, out.detail
    out = _quality_in(PHARMACIST_TABLE, "Khi tăng 1 level sẽ tăng bao nhiêu bậc lương?",
                      "- Tăng 1 level: tăng 1 bậc lương tương ứng mức 600.000 đồng/tháng")
    assert out.ok, out.detail


def test_an_audience_the_document_contrasts_is_still_required():
    contrasted = MANAGER_ARTICLE + ("Điều 7. Quy định với dược sĩ\n"
                                    "1. Dược sĩ không đại diện Công ty phát ngôn.\n")
    out = _quality_in(contrasted,
                      "Nhân viên được phép bình luận quan điểm gì về hoạt động của Công ty?",
                      "1. Không bình luận, chia sẻ quan điểm trái ngược với quan điểm chính "
                      "thức của Công ty.")
    assert out.reason == gate.REASON_QUESTION_MISSING_QUALIFIER and "quản lý" in out.detail


def test_a_label_value_line_ending_in_a_colon_is_content():
    """FAQ 737 shape: ``"<label>: <content> … theo quy định:"`` carries the answer."""
    assert not faq_gate_text.is_heading_only(
        "Đối tượng áp dụng: CBNV nữ có thời điểm sinh con từ ngày 01/01/2025 trở đi và được "
        "Công ty tham gia chế độ bảo hiểm sức khỏe theo quy định:", min_words=2)
    assert faq_gate_text.is_heading_only(
        "Nhân viên được hưởng khi đáp ứng các điều kiện sau:", min_words=2)
    assert faq_gate_text.is_heading_only("Đối tượng áp dụng:", min_words=2)


def test_a_short_value_listed_under_a_lead_in_is_content():
    """FAQ 1047 shape: "Có hỗ trợ iPhone không?" → "iPhone" under "… bao gồm:"."""
    doc_text = """Điều 4: Phạm vi sản phẩm hỗ trợ
Tất cả điện thoại di động do công ty đang kinh doanh, bao gồm:
iPhone
Samsung
"""
    assert _quality_in(doc_text, "Có hỗ trợ iPhone không?", "iPhone").ok
    assert faq_gate_text.is_heading_only("iPhone", min_words=2), \
        "on its own a one-word answer is still below the minimum"


def test_every_fixture_label_reads_back_as_its_own_qualifier():
    """``qualifier_context`` renders labels that ``missing_qualifiers`` re-reads."""
    numbered, terms = faq_gate_text.load_vocabulary()
    for group in terms:
        found = faq_gate_text.qualifiers_of(group.label)
        assert group.key in found.get(group.category, {}), group.label
    for group in numbered:
        assert "7" in faq_gate_text.qualifiers_of(f"{group.label} 7").get(group.category, {})


# ── R-4: one document never releases two near-duplicates ────────────────────


def _vec(axis: int, cos: float) -> list[float]:
    """Unit vector at exactly ``cos`` from basis vector ``axis`` (tilted into axis+1)."""
    vec = [0.0] * get_embedding_dim()
    vec[axis] = float(cos)
    vec[axis + 1] = math.sqrt(max(0.0, 1.0 - cos * cos))
    return vec


def _insert(conn, document_id: int, section_id: int, question: str, answer: str,
            vec: list[float]) -> int:
    return faq_store.insert_faq(
        conn, TENANT, question=question, answer=answer, answer_spans=[answer],
        document_id=document_id, section_id=section_id, status="published",
        published_by="gate:test", origin="generated", embedding=vec)


def _row(faq_id: int) -> dict:
    with kb_connection() as conn:
        return faq_store.get_faq(conn, TENANT, faq_id) or {}


@pytest.fixture()
def document():
    scope_id = scope(TENANT)
    document_id = doc(scope_id=scope_id, title="Chính sách FPT Care", doc_code="FC-01")
    section_id, _ = section_of(document_id)
    return {"id": document_id, "section_id": section_id}


def test_doc_308_batch_releases_only_the_distinct_faqs(document):
    """9 FAQs, 7 of them near-duplicates (0.92–0.975) ⇒ 1 of the 7 + the 2 distinct ones."""
    long_answer = "Chế độ FPT Care áp dụng cho CBNV có thâm niên từ 5 năm trở lên, kể cả CTV."
    with kb_connection() as conn:
        twins = ("Chế độ FPT Care áp dụng cho ai?", "Chế độ FPT Care áp dụng cho ai vậy?",
                 "Chế độ FPT Care này áp dụng cho ai?", "Chế độ FPT Care áp dụng cho ai ạ?",
                 "Chế độ FPT Care thì áp dụng cho ai?", "Chế độ FPT Care là áp dụng cho ai?")
        dups = [_insert(conn, document["id"], document["section_id"], q,
                        "Chế độ FPT Care áp dụng cho CBNV.", _vec(0, c))
                for q, c in zip(twins, (1.0, 0.99, 0.985, 0.98, 0.975, 0.97))]
        best = _insert(conn, document["id"], document["section_id"],
                       "Chế độ FPT Care áp dụng cho những ai?", long_answer, _vec(0, 0.995))
        distinct = [
            _insert(conn, document["id"], document["section_id"],
                    "Quyết định có hiệu lực từ ngày nào?",
                    "Quyết định có hiệu lực kể từ ngày 01/06/2023.", _vec(2, 1.0)),
            _insert(conn, document["id"], document["section_id"],
                    "Ai thi hành quyết định?", "Trưởng các phòng ban thi hành.", _vec(4, 1.0)),
        ]
        report = gate.GateReport(published_faq_ids=[*dups, best, *distinct])
        held = faq_derived.hold_batch_duplicates(
            conn, TENANT, {"id": document["id"]}, report, actor="system", version="test")
        conn.commit()
    assert sorted(held) == sorted(dups), "the better gate score (longer answer) is kept"
    assert sorted(report.published_faq_ids) == sorted([best, *distinct])
    assert sorted(report.needs_review_ids) == sorted(dups)
    for faq_id in dups:
        row = _row(faq_id)
        assert (row["status"], row["approval_stage_id"]) == ("candidate", None)
        assert row["needs_dup_review"] is True and row["near_dup_of"] == best
        assert row["near_dup_score"] >= 0.9
    assert {_row(i)["status"] for i in (best, *distinct)} == {"published"}
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT decision, reason_code FROM kb_gate_log WHERE tenant_id = %s "
                    "AND subject_id = ANY(%s) AND decision = 'superseded'", (TENANT, dups))
        assert {(r["decision"], r["reason_code"]) for r in cur.fetchall()} == {
            ("superseded", gate.REASON_DUPLICATE)}


def test_alike_questions_that_name_different_levels_are_both_released(document):
    """R-11's reason to keep both: same words, different entitlement."""
    with kb_connection() as conn:
        a = _insert(conn, document["id"], document["section_id"],
                    "CBNV level 2 cần thâm niên bao lâu để hưởng FPT Care?",
                    "Có thâm niên từ 5 năm trở lên.", _vec(0, 1.0))
        b = _insert(conn, document["id"], document["section_id"],
                    "CBNV level 4 cần thâm niên bao lâu để hưởng FPT Care?",
                    "Có thâm niên từ 3 năm trở lên.", _vec(0, 0.97))
        report = gate.GateReport(published_faq_ids=[a, b])
        held = faq_derived.hold_batch_duplicates(conn, TENANT, {"id": document["id"]}, report,
                                                 actor="system")
        conn.commit()
    assert held == [] and {_row(a)["status"], _row(b)["status"]} == {"published"}


def test_cross_document_near_duplicates_keep_the_v2_flag_only_path(document):
    other_doc = doc(title="Chính sách FPT Care LC", doc_code="FC-02", body="Điều 1. X\nY.")
    other_section, _ = section_of(other_doc)
    with kb_connection() as conn:
        a = _insert(conn, document["id"], document["section_id"],
                    "FPT Care áp dụng cho ai?", "Áp dụng cho CBNV.", _vec(0, 1.0))
        b = _insert(conn, other_doc, other_section,
                    "FPT Care áp dụng cho những ai?", "Áp dụng cho CBNV.", _vec(0, 0.98))
        report = gate.GateReport(published_faq_ids=[a, b])
        held = faq_derived.hold_batch_duplicates(conn, TENANT, {"id": document["id"]}, report,
                                                 actor="system")
        conn.commit()
    assert held == []
    assert {_row(a)["status"], _row(b)["status"]} == {"published"}
    assert _row(b)["needs_dup_review"] is True, "v2 flag still raised across documents"


def test_select_batch_holds_is_pure_and_ignores_non_finite_scores():
    rows = [{"id": 1, "question": "Hỏi A?", "answer": "Một câu trả lời đủ dài."},
            {"id": 2, "question": "Hỏi A nhé?", "answer": "Một câu trả lời đủ dài."}]
    assert faq_derived.select_batch_holds(rows, [{"a": 1, "b": 2, "sim": 0.95}], 0.9) == {
        2: (1, 0.95)}, "tie on gate score ⇒ the older row is kept"
    assert faq_derived.select_batch_holds(rows, [{"a": 1, "b": 2, "sim": float("nan")}],
                                          0.9) == {}
    assert faq_derived.select_batch_holds(rows, [{"a": 1, "b": 2, "sim": 0.89}], 0.9) == {}


# ── R-4 fix: a duplicate must ask alike AND answer the same span (golden T-11) ──
# Synthetic text modelled on doc-012 (công tác): different template questions read alike
# to e5 (cosine ≥ τ) but answer different clauses — they are NOT duplicates.

TRAVEL = """Điều 1. Phạm vi và đối tượng
Quy định này áp dụng cho toàn thể CBNV công ty.
Quy định này có hiệu lực kể từ ngày 01/07/2024.
Điều 2. Chi phí công tác
Chi phí ở gồm tiền phòng khách sạn và phụ phí lưu trú.
Chi phí đi lại gồm vé máy bay, tàu xe và taxi.
Điều 3. Phân loại công tác
Công tác ngắn hạn là chuyến đi dưới 30 ngày.
Công tác dài hạn là chuyến đi từ 30 ngày trở lên.
Điều 4. Công tác chuyển vùng
CBNV được điều động chuyển vùng khi có quyết định của Tổng giám đốc.
Phụ cấp chuyển vùng được chi trả vào kỳ lương kế tiếp.
"""
_TRAVEL_PAIRS = [
    ("Quy định này có hiệu lực từ ngày nào?",
     "Quy định này có hiệu lực kể từ ngày 01/07/2024.",
     "Quy định này áp dụng cho đối tượng nào?",
     "Quy định này áp dụng cho toàn thể CBNV công ty."),
    ("Chi phí ở bao gồm những khoản nào?",
     "Chi phí ở gồm tiền phòng khách sạn và phụ phí lưu trú.",
     "Chi phí đi lại bao gồm những gì?", "Chi phí đi lại gồm vé máy bay, tàu xe và taxi."),
    ("Thế nào là công tác ngắn hạn?", "Công tác ngắn hạn là chuyến đi dưới 30 ngày.",
     "Thế nào là công tác dài hạn?", "Công tác dài hạn là chuyến đi từ 30 ngày trở lên."),
    ("Phụ cấp chuyển vùng chi trả khi nào?",
     "Phụ cấp chuyển vùng được chi trả vào kỳ lương kế tiếp.",
     "Điều kiện để được công tác chuyển vùng?",
     "CBNV được điều động chuyển vùng khi có quyết định của Tổng giám đốc."),
]


def _row_of(faq_id: int, question: str, span: str) -> dict:
    return {"id": faq_id, "question": question, "answer": span, "answer_spans": [span]}


@pytest.mark.parametrize("qa,sa,qb,sb", _TRAVEL_PAIRS)
def test_alike_questions_with_different_answers_are_not_duplicates(qa, sa, qb, sb):
    rows = [_row_of(1, qa, sa), _row_of(2, qb, sb)]
    pairs = [{"a": 1, "b": 2, "sim": 0.95}]
    assert faq_derived.select_batch_holds(rows, pairs, 0.9, document_text=TRAVEL) == {}


def test_a_reworded_twin_with_the_same_answer_span_is_held():
    span = "Công tác ngắn hạn là chuyến đi dưới 30 ngày."
    rows = [_row_of(1, "Thế nào là công tác ngắn hạn?", span),
            _row_of(2, "Công tác ngắn hạn được hiểu là gì?", span)]
    assert faq_derived.select_batch_holds(rows, [{"a": 1, "b": 2, "sim": 0.95}], 0.9,
                                          document_text=TRAVEL) == {2: (1, 0.95)}


def test_overlapping_spans_on_the_source_count_as_the_same_answer():
    rows = [_row_of(1, "Công tác ngắn hạn là gì?",
                    "Công tác ngắn hạn là chuyến đi dưới 30 ngày."),
            _row_of(2, "Định nghĩa công tác ngắn hạn?", "dưới 30 ngày")]
    assert faq_derived.select_batch_holds(rows, [{"a": 1, "b": 2, "sim": 0.93}], 0.9,
                                          document_text=TRAVEL) == {2: (1, 0.93)}


def test_the_level_family_is_still_kept_when_answers_overlap():
    span = "Thâm niên từ 5 năm trở lên."
    rows = [_row_of(1, "Điều kiện để CBNV level 2 được hưởng FPT Care là gì?", span),
            _row_of(2, "Điều kiện để CBNV level 3 được hưởng FPT Care là gì?", span)]
    assert faq_derived.select_batch_holds(rows, [{"a": 1, "b": 2, "sim": 0.98}], 0.9) == {}


def test_gate_and_golden_share_one_overlap_definition():
    from services.runtime.ai.eval import kb_faq_golden_metrics as gm
    from services.runtime.knowledge import faq_span_overlap

    assert gm.spans_overlap is faq_span_overlap.spans_overlap


# ── R-4 v2: a duplicate must ask about the SAME thing (kind dry-run 2026-10-23) ──
# Synthetic text modelled on Long Châu doc#253 (return policy listing products), doc#118
# (payroll Q&A), fptshop doc#12 (allowance per role) and doc#266/#275 (conditions).

RETURNS = """Điều 2. Sản phẩm không áp dụng đổi trả
Thuốc nhỏ mắt, thuốc phun xịt, thuốc bôi răng miệng, siro kháng sinh, siro trị ho cảm,
dầu gội trị gàu và dung dịch súc miệng không được đổi trả sau khi đã mở niêm phong.
Điều 3. Lương
Lương được chuyển khoản qua ngân hàng do công ty chỉ định; đổi số tài khoản ngân hàng khác
gửi về phòng nhân sự. Giám đốc và phó giám đốc cửa hàng được phụ cấp chuyển vùng.
Phiếu khám được hủy khi đơn chưa thanh toán hoặc đã thanh toán trong 3 ngày hoặc sau 3 ngày.
"""
_DISTINCT = [
    ("Thuốc nhỏ mắt có thuộc diện không được đổi trả không?",
     "Siro kháng sinh có thuộc diện không được đổi trả không?"),
    ("Dầu gội trị gàu có thuộc chính sách đổi trả không?",
     "Dung dịch súc miệng có được đổi trả không?"),
    ("Em muốn nhận lương qua ngân hàng khác", "Em muốn đổi số tài khoản nhận lương"),
    ("Phụ cấp chuyển vùng của Phó giám đốc cửa hàng là bao nhiêu?",
     "Phụ cấp chuyển vùng của Giám đốc cửa hàng là bao nhiêu?"),
    ("Làm thế nào để hủy phiếu khám khi đơn chưa thanh toán?",
     "Làm thế nào để hủy phiếu khám khi đơn đã thanh toán?"),
    ("Chính sách hủy phiếu khám sau 3 ngày như thế nào?",
     "Chính sách hủy phiếu khám trong 3 ngày như thế nào?"),
    ("CS INC ECOM dòng 17 cột 2 là gì?", "CS INC ECOM dòng 13 cột 2 là gì?"),  # row no. not in text
    ("Trường hợp thứ hai để sử dụng tăng ca là gì?",                           # kind doc#31
     "Trường hợp thứ nhất để sử dụng tăng ca là gì?"),
]
_TWINS = [
    ("Hệ số thưởng khi đạt trên 100% đến dưới 130% là bao nhiêu?",
     "Hệ số thưởng là bao nhiêu khi đạt trên 100% đến dưới 130%?"),
    ("Định nghĩa công tác ngắn hạn", "Công tác ngắn hạn là gì?"),
    ("Trường hợp ngoại lệ phải được ai phê duyệt?", "Ai phê duyệt các trường hợp ngoại lệ?"),
    ("Thuốc nhỏ mắt có được đổi trả không?", "thuốc nhỏ mắt có được đổi trả không ạ?"),
]


@pytest.mark.parametrize("qa,qb", _DISTINCT)
def test_questions_naming_different_things_are_not_duplicates(qa, qb):
    words = faq_gate_text.document_words(RETURNS)
    assert faq_gate_text.distinct_subjects(qa, qb, words), (qa, qb)
    # same answer passage, cosine ≥ τ: still two questions (the doc#253 regression)
    span = "dung dịch súc miệng không được đổi trả sau khi đã mở niêm phong."
    rows = [_row_of(1, qa, span), _row_of(2, qb, span)]
    assert faq_derived.select_batch_holds(rows, [{"a": 1, "b": 2, "sim": 0.95}], 0.9,
                                          document_text=RETURNS) == {}


@pytest.mark.parametrize("qa,qb", _TWINS)
def test_reworded_twins_are_still_held(qa, qb):
    assert faq_gate_text.distinct_subjects(qa, qb, faq_gate_text.document_words(RETURNS)) == []
    span = "Lương được chuyển khoản qua ngân hàng do công ty chỉ định"
    rows = [_row_of(1, qa, span), _row_of(2, qb, span)]
    assert faq_derived.select_batch_holds(rows, [{"a": 1, "b": 2, "sim": 0.99}], 0.9,
                                          document_text=RETURNS) == {2: (1, 0.99)}


def test_diacritics_keep_medicine_and_belonging_apart():
    """"thuốc" (medicine) and "thuộc" (belongs) fold to the same letters; words are compared
    with their diacritics so a fold cannot merge two subjects."""
    assert faq_gate_text.subject_terms("Thuốc này thuộc nhóm nào?") >= {"thuốc", "thuộc"}


def test_gate_and_golden_share_one_span_overlap_floor():
    """The gate's R-4 floor and the golden's (thresholds.yaml) are one number: a change to
    either alone would measure "same answer" one way and enforce it another."""
    import yaml

    from services.runtime.knowledge import faq_span_overlap

    path = faq_span_overlap.__file__.replace("knowledge/faq_span_overlap.py",
                                             "ai/eval/thresholds.yaml")
    with open(path, encoding="utf-8") as fh:
        matching = yaml.safe_load(fh)["kb_faq_golden"]["matching"]
    assert float(matching["span_token_overlap_min"]) == faq_span_overlap.SPAN_TOKEN_OVERLAP_MIN
