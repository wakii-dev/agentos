"""R-1 / R-2 (spec ``kb-role-clarify-conflict-precision``) — branches of a pool.

CI 2026-10-29, tenant long_chau: "Nhân viên bán thuốc được thưởng FriendSell thế
nào?" was answered from the TVDVKH document (G-1: naming the case stopped the
ask-back but did not narrow the evidence), and "tính thưởng FriendSell thế nào"
was never asked back because the cases lived in DIFFERENT documents (G-2).

Synthetic documents only (no real figures, no PII). The pure half runs on hit
dicts; the cascade half runs the real retrieval + verifier on PG with the composer
scripted at ``LLMService.complete_stream``.
"""
from __future__ import annotations

import json

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_branch as branch
from services.runtime.ai import kb_clarify as clarify
from services.tests.test_kb_answer_cascade import (  # noqa: F401 - autouse fixtures
    ScriptedLLM, _chunk_with, _conversation, _done, _ingest, _no_ambient_mock,
    _no_rewrite, _scope, _turn,
)

TENANT = "long_chau"

TITLE_SELL = "Thưởng FriendSell nhân viên bán thuốc"
TITLE_CARE = "Thưởng FriendSell tư vấn dịch vụ khách hàng"

DOC_SELL = """Quy định QĐ-2026-811 thưởng FriendSell.

Điều 2. Mức thưởng FriendSell
Nhân viên bán thuốc được tính thưởng FriendSell 2% doanh số đơn giới thiệu.
"""

DOC_CARE = """Quy định QĐ-2026-812 thưởng FriendSell.

Điều 2. Mức thưởng FriendSell
Tư vấn dịch vụ khách hàng được tính thưởng FriendSell 5% doanh số đơn giới thiệu.
"""

NAMED_Q = "Nhân viên bán thuốc được thưởng FriendSell thế nào?"
UNNAMED_Q = "thưởng FriendSell tính thế nào"


def _hit(section_id, document_id, title, path, text, score, chunk_id=None) -> dict:
    return {"section_id": section_id, "document_id": document_id, "title": title,
            "section_path": path, "text": text, "score": score,
            "chunk_id": chunk_id or section_id}


def _cross_doc_hits() -> list[dict]:
    """The incident shape: the WRONG case (TVDVKH) ranks first."""
    return [
        _hit(21, 2, TITLE_CARE, "Điều 2. Mức thưởng FriendSell",
             "Điều 2. Mức thưởng FriendSell\nTư vấn dịch vụ khách hàng được tính "
             "thưởng FriendSell 5% doanh số đơn giới thiệu.", 0.033),
        _hit(11, 1, TITLE_SELL, "Điều 2. Mức thưởng FriendSell",
             "Điều 2. Mức thưởng FriendSell\nNhân viên bán thuốc được tính thưởng "
             "FriendSell 2% doanh số đơn giới thiệu.", 0.031),
        _hit(20, 2, TITLE_CARE, "", "Quy định QĐ-2026-812 thưởng FriendSell.", 0.020, 19),
        # a GENERAL rule: its heading names no case, so it is neutral, never a branch
        _hit(31, 3, "Thưởng FriendSell", "Điều 1",
             "Điều 1. Quy định chung\nThưởng FriendSell áp dụng cho đơn giới thiệu "
             "hợp lệ.", 0.018),
    ]


def _cases(options):
    return [o for o in options if not clarify.is_escape(o.section_id)]


# ── R-1: a named branch narrows the pool ────────────────────────────────────


def test_named_branch_narrows_to_that_branch_and_neutral_sections():
    decision = clarify.decide(_cross_doc_hits(), question=NAMED_Q)
    assert decision.options == ()
    assert decision.narrowed is not None
    kept = {h["section_id"] for h in decision.narrowed}
    # the named case + the neutral general rule; the TVDVKH sections are gone
    assert kept == {11, 31}


def test_named_branch_is_honoured_below_the_score_tie():
    """The user said which case; a lower rank does not overrule that (AD-1)."""
    hits = _cross_doc_hits()
    hits[1]["score"] = 0.010  # far below SCORE_RATIO × top
    narrowed = branch.narrow_named(hits, question=NAMED_Q)
    assert narrowed is not None and {h["document_id"] for h in narrowed} == {1, 3}


def test_branch_words_are_not_the_topic():
    """The TVDVKH section must still be a CANDIDATE for a question naming the
    other case — otherwise nothing is ever narrowed (the incident)."""
    hits = _cross_doc_hits()
    found = branch.branches(hits, question=NAMED_Q, score_ratio=None)
    assert found is not None
    assert {c.section_id for c in found.candidates} == {21, 11}


def test_narrow_never_widens_and_keeps_pool_order():
    hits = _cross_doc_hits()
    narrowed = branch.narrow_named(hits, question=NAMED_Q)
    assert [h["section_id"] for h in narrowed] == [
        h["section_id"] for h in hits if h in narrowed]


def test_the_case_named_by_the_most_question_words_wins():
    """A third case lacking "thưởng" makes "thưởng" distinguishing for the other
    two; it must not make the TVDVKH case count as NAMED by it."""
    hits = _cross_doc_hits()[:2] + [
        _hit(51, 5, "Phụ cấp FriendSell quản lý cửa hàng", "Điều 2. Mức phụ cấp",
             "Điều 2. Mức phụ cấp\nQuản lý cửa hàng được tính phụ cấp FriendSell 1% "
             "doanh số đơn giới thiệu, không phải thưởng.", 0.030)]
    found = branch.branches(hits, question=NAMED_Q, score_ratio=None)
    assert found is not None and len(found.candidates) == 3
    narrowed = branch.narrow_named(hits, question=NAMED_Q)
    assert narrowed is not None and {h["section_id"] for h in narrowed} == {11}


def test_a_topic_word_in_only_one_title_does_not_name_that_case():
    """Review Pass 2: "thưởng" sits in ONE title only, but the other document's
    body says "thưởng" too — it is the topic, not a case. Narrowing on it would
    answer an unnamed question from one case (silent-wrong); it must ask back."""
    hits = [
        _hit(11, 1, TITLE_SELL, "Điều 2", "Điều 2. Mức FriendSell\nNhân viên bán "
             "thuốc được tính thưởng FriendSell 2% doanh số.", 0.03),
        _hit(21, 2, "Chính sách FriendSell tư vấn dịch vụ khách hàng", "Điều 2",
             "Điều 2. Mức FriendSell\nTư vấn dịch vụ khách hàng được tính thưởng "
             "FriendSell 5% doanh số.", 0.03),
    ]
    question = "Thưởng FriendSell tính thế nào?"
    assert branch.narrow_named(hits, question=question) is None
    assert len(_cases(clarify.decide(hits, question=question).options)) == 2
    # the case-only words still name it
    assert {h["section_id"] for h in branch.narrow_named(hits, question=NAMED_Q)} == {11}


def test_naming_several_cases_still_asks_between_them():
    """Review Pass 2 (bench ``role_referral_unnamed``): an off-topic candidate makes
    the topic words "name" all three referral documents at once. Narrowing drops
    the off-topic one, but the three cases are still a choice — ask back."""
    title = "Thưởng giới thiệu nhân sự - {}"
    hits = [
        _hit(95, 38, title.format("Kỹ thuật viên"), "", "Quyết định số QĐ-REF-43 về "
             "thưởng giới thiệu nhân sự áp dụng cho kỹ thuật viên.", 0.0302),
        _hit(89, 36, title.format("Cửa hàng trưởng"), "Điều 2", "Điều 2. Mức thưởng "
             "giới thiệu\nCửa hàng trưởng giới thiệu ứng viên được thưởng 2.350.000 "
             "đồng.", 0.0281),
        _hit(93, 37, title.format("Nhân viên bán hàng"), "Điều 2", "Điều 2. Mức thưởng "
             "giới thiệu\nNhân viên bán hàng giới thiệu ứng viên được thưởng 860.000 "
             "đồng.", 0.0164),
        _hit(37, 12, "Hỗ trợ học phí đào tạo", "Hỗ trợ học phí cho nhân sự chính thức",
             "## Hỗ trợ học phí cho nhân sự chính thức\nNhân sự chính thức được hỗ trợ "
             "học phí.", 0.0161),
    ]
    decision = clarify.decide(hits, question="thưởng giới thiệu nhân sự là bao nhiêu")
    assert decision.narrowed is None
    assert {o.section_id for o in _cases(decision.options)} == {95, 89}


# ── R-2: unnamed branches across documents ask back ─────────────────────────


def test_unnamed_branch_across_documents_asks_back():
    decision = clarify.decide(_cross_doc_hits(), question=UNNAMED_Q)
    assert decision.narrowed is None
    cases = _cases(decision.options)
    assert len(cases) >= 2 and clarify.may_ask(decision.options)
    labels = {o.label for o in cases}
    assert labels == {"nhân viên bán thuốc", "tư vấn dịch vụ khách hàng"}
    assert {o.document_title for o in cases} == {TITLE_SELL, TITLE_CARE}


def test_a_flat_document_is_a_branch_by_its_title():
    """A one-block document has no section path; its title is its label."""
    hits = [
        _hit(1, 1, TITLE_SELL, "", "Nhân viên bán thuốc được tính thưởng FriendSell 2%.",
             0.033),
        _hit(2, 2, TITLE_CARE, "", "Tư vấn dịch vụ khách hàng được tính thưởng "
             "FriendSell 5%.", 0.032),
    ]
    assert len(_cases(clarify.detect(hits, question=UNNAMED_Q))) == 2
    assert {h["section_id"] for h in clarify.decide(
        hits, question=NAMED_Q).narrowed} == {1}


# ── the single-document behaviour is unchanged ──────────────────────────────

ONE_DOC = [
    _hit(10, 1, "Quy chế phụ cấp", "Điều 4",
         "Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức là 300.000đ/ca.", 0.90),
    _hit(11, 1, "Quy chế phụ cấp", "Điều 5",
         "Điều 5. Phụ cấp trực cuối tuần cho cộng tác viên là 150.000đ/ca.", 0.88),
]


def test_single_document_cases_still_ask_back_with_the_same_labels():
    options = _cases(clarify.detect(ONE_DOC, question="phụ cấp trực cuối tuần bao nhiêu"))
    assert [o.section_id for o in options] == [10, 11]
    assert "nhân sự chính thức" in options[0].label
    assert "cộng tác viên" in options[1].label


def test_single_document_named_case_now_narrows_to_that_section():
    """Spec R-1 changes the old "naming the case answers from everything": it now
    answers from THAT section (detect still asks nothing)."""
    question = "phụ cấp trực cộng tác viên"
    assert clarify.detect(ONE_DOC, question=question) == ()
    narrowed = clarify.decide(ONE_DOC, question=question).narrowed
    assert narrowed is not None and [h["section_id"] for h in narrowed] == [11]


def test_no_branches_leaves_the_pool_alone():
    decision = clarify.decide(ONE_DOC[:1], question="phụ cấp trực cuối tuần bao nhiêu")
    assert decision == clarify.Clarification()


# ── R-4 helper: which documents are the basis of the turn ───────────────────


def test_evidence_documents_drop_documents_off_the_question_topic():
    hits = _cross_doc_hits() + [
        _hit(41, 4, "Quy trình bán hàng online", "Điều 3. Đơn online",
             "Điều 3. Đơn online được giao trong 2 ngày.", 0.015)]
    assert 4 not in branch.evidence_document_ids(hits, question=UNNAMED_Q)
    assert {1, 2} <= set(branch.evidence_document_ids(hits, question=UNNAMED_Q))


def test_evidence_documents_fail_closed_to_the_whole_pool():
    hits = _cross_doc_hits()
    assert set(branch.evidence_document_ids(hits, question="thế nào ạ?")) == {1, 2, 3}


# ── the cascade (real retrieval + verifier on PG) ───────────────────────────


def _friendsell_kb(conn) -> tuple[dict, dict]:
    scope_id = _scope(conn, TENANT, label="Long Châu")
    sell = _ingest(conn, TENANT, DOC_SELL, title=TITLE_SELL, scope_ids=[scope_id],
                   doc_code="QĐ-2026-811")
    care = _ingest(conn, TENANT, DOC_CARE, title=TITLE_CARE, scope_ids=[scope_id],
                   doc_code="QĐ-2026-812")
    return sell, care


def test_named_branch_answer_cites_only_that_branch(pg_conn, monkeypatch):
    sell, care = _friendsell_kb(pg_conn)
    chunk = _chunk_with(pg_conn, sell["document_id"], "2% doanh số")
    llm = ScriptedLLM([f"Nhân viên bán thuốc được tính thưởng FriendSell 2% doanh số "
                       f"đơn giới thiệu [c:{chunk}]."]).install(monkeypatch)

    data = _done(_turn(pg_conn, NAMED_Q, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED, data
    assert {c["document_id"] for c in data["citations"]} == {sell["document_id"]}
    prompt = json.dumps(llm.calls, ensure_ascii=False, default=str)
    assert "Nhân viên bán thuốc được tính thưởng" in prompt
    # the other case's passage never reached the composer
    assert "5% doanh số" not in prompt and "Tư vấn dịch vụ khách hàng được" not in prompt


def test_unnamed_branch_across_two_documents_asks_back(pg_conn, monkeypatch):
    _friendsell_kb(pg_conn)
    monkeypatch.setattr(
        "services.runtime.ai.llm_service.LLMService.complete_stream",
        lambda self, **kw: (_ for _ in ()).throw(AssertionError("no composer call")))

    data = _done(_turn(pg_conn, UNNAMED_Q, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY, data
    labels = {o["label"] for o in data["clarify_options"]
              if not clarify.is_escape(o["section_id"])}
    assert len(labels) >= 2
    assert "nhân viên bán thuốc" in labels and "tư vấn dịch vụ khách hàng" in labels
