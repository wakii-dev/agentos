"""#2883 — a thread's document that refers a part of its subject to another document.

Golden chain ``mt_followup_dossier_02`` (reproduced 3/3 on ci, image dev-263eeaad9abf):
t0 "Nhân viên nam có vợ sinh con được nghỉ mấy ngày?" is answered from GMT-SC-01
only; t1 "thủ tục hồ sơ gồm những gì?" binds to that document, whose Điều 2 ends
with "Hồ sơ và thời hạn nộp hồ sơ xem văn bản GMT-HS-01." — and R-4 anchoring
dropped GMT-HS-01 from the pool, so the reply was the referral line alone (api log:
"follow-up anchored to document(s) [409] (1/5 passages)"). Asked on its own the
same question answers HS-02 + 10 ngày from GMT-HS-01 Mục 2 (3/3).

``the_document_the_thread_refers_to_stays_in_the_pool`` is red when
``kb_followup_topic.restrict_to`` stops calling ``kb_followup_referral.widen``.
Pure unit tests: hit dicts + transcript rows, no PG.
"""
from __future__ import annotations

from services.runtime.ai import kb_evidence_admit as admit
from services.runtime.ai import kb_followup_referral as referral
from services.runtime.ai import kb_followup_topic as followup

DOC_SC = 409   # the thread's document (birth leave by gender)
DOC_HS = 412   # the dossier/deadline document it refers to by code
DOC_TR = 777   # an unrelated document in the same pool

SC_TEXT = (
    "Điều 2. Nhân viên nam có vợ sinh con 1. Vợ sinh thường: nhân viên nam được nghỉ "
    "6 ngày làm việc hưởng nguyên lương. Hồ sơ và thời hạn nộp hồ sơ xem văn bản "
    "GMT-HS-01."
)
HS_TEXT = (
    "Mục 2. Chế độ khi vợ sinh của nhân viên nam 1. Hồ sơ gồm: đơn đề nghị theo mẫu "
    "HS-02 và bản sao giấy chứng sinh của con. 2. Hồ sơ nộp trong 10 ngày làm việc."
)
TR_TEXT = "Mục 1. Hồ sơ quyết toán công tác phí gồm quyết định cử đi công tác."


def _hit(document_id: int, doc_code: str, *, score: float, text: str) -> dict:
    return {"chunk_id": document_id * 10, "document_id": document_id, "doc_code": doc_code,
            "score": score, "fts_rank": 1, "vector_rank": 1, "vector_score": 0.8,
            "text": text, "title": doc_code, "section_path": "Điều 2"}


def _rows() -> list[dict]:
    return [
        {"role": "user", "content": "Nhân viên nam có vợ sinh con được nghỉ mấy ngày?",
         "verdict": None, "citations": None, "standalone_question": None},
        {"role": "assistant", "verdict": "answered", "content": "…",
         "citations": [{"document_id": DOC_SC}], "standalone_question": ""},
        {"role": "user", "content": "thủ tục hồ sơ gồm những gì?", "verdict": None,
         "citations": None, "standalone_question": None},
    ]


class _Turn:
    def __init__(self, question: str) -> None:
        self.turn_id = "kbt_test"
        self.clean_question = question
        self.search_question = question
        self.standalone_question = ""
        self._kb_history_rows = _rows()


def _pool(hs_code: str = "GMT-HS-01") -> list[dict]:
    # The thread's document leads (its referral line names "hồ sơ"), so R-4 binds.
    return [_hit(DOC_SC, "GMT-SC-01", score=0.0328, text=SC_TEXT),
            _hit(DOC_HS, hs_code, score=0.0320, text=HS_TEXT),
            _hit(DOC_TR, "GMT-CT-01", score=0.0310, text=TR_TEXT)]


def test_the_document_the_thread_refers_to_stays_in_the_pool():
    """Red when reverted: without the widening only GMT-SC-01 survives, and the
    composer can only repeat "xem văn bản GMT-HS-01"."""
    got = admit.candidates(_Turn("Thủ tục hồ sơ nghỉ khi vợ sinh con gồm những gì?"),
                           _pool())

    assert got.reason is None
    assert {h["document_id"] for h in got.hits} == {DOC_SC, DOC_HS}


def test_a_document_the_thread_does_not_name_is_still_dropped():
    """#16 holds: the unrelated document is in the pool but never named — dropped."""
    found = followup.Anchor(frozenset({DOC_SC}))

    kept = followup.restrict_to(_pool(), found)

    assert DOC_TR not in {h["document_id"] for h in kept}


def test_only_a_whole_token_code_widens():
    """"GMT-HS-01" printed in the thread's text is not a mention of "GMT-HS-012"."""
    found = followup.Anchor(frozenset({DOC_SC}))

    assert referral.referred_documents(_pool("GMT-HS-012"), found) == frozenset()


def test_a_code_that_is_not_an_identifier_never_widens():
    """Letters-only or too-short codes could be prose or a clause number."""
    found = followup.Anchor(frozenset({DOC_SC}))
    text = "Hồ sơ xem văn bản HSCT và mẫu 01."
    pool = [_hit(DOC_SC, "GMT-SC-01", score=0.03, text=text),
            _hit(DOC_HS, "HSCT", score=0.03, text=HS_TEXT),
            _hit(DOC_TR, "01", score=0.03, text=TR_TEXT)]

    assert referral.referred_documents(pool, found) == frozenset()


def test_one_hop_only():
    """A referral's own references are not followed: only the thread's text counts."""
    found = followup.Anchor(frozenset({DOC_SC}))
    hs_refers_on = HS_TEXT + " Công tác phí xem văn bản GMT-CT-01."
    pool = [_hit(DOC_SC, "GMT-SC-01", score=0.03, text=SC_TEXT),
            _hit(DOC_HS, "GMT-HS-01", score=0.03, text=hs_refers_on),
            _hit(DOC_TR, "GMT-CT-01", score=0.03, text=TR_TEXT)]

    assert referral.referred_documents(pool, found) == frozenset({DOC_HS})


def test_a_genuine_move_on_is_unaffected():
    """When the thread's document is not competitive R-4 does not bind, so the
    referral rule never runs and the pool's best document answers."""
    pool = [_hit(DOC_TR, "GMT-CT-01", score=0.0330, text=TR_TEXT),
            _hit(DOC_SC, "GMT-SC-01", score=0.0050, text=SC_TEXT)]

    assert not followup.binds(pool, followup.Anchor(frozenset({DOC_SC})))


def test_a_shorter_code_inside_a_longer_one_is_not_a_mention():
    """Review !1262 P2: "-" and "/" are part of a code, so the look-alike shorter
    code of a DIFFERENT document does not match inside the code the text names."""
    found = followup.Anchor(frozenset({DOC_SC}))
    for text, code in (("Hồ sơ xem văn bản GMT-HS-01.", "HS-01"),
                       ("Căn cứ QĐ-15/2024 của Tổng giám đốc.", "QĐ-15"),
                       ("Căn cứ Luật 45/2019/QH14.", "QH14"),
                       ("Căn cứ QĐ-15.2024 của Tổng giám đốc.", "QĐ-15")):
        pool = [_hit(DOC_SC, "GMT-SC-01", score=0.03, text=text),
                _hit(DOC_HS, code, score=0.03, text=HS_TEXT)]
        assert referral.referred_documents(pool, found) == frozenset(), (text, code)


def test_a_code_ending_a_sentence_still_counts():
    found = followup.Anchor(frozenset({DOC_SC}))
    pool = [_hit(DOC_SC, "GMT-SC-01", score=0.03, text="Căn cứ Luật 45/2019/QH14."),
            _hit(DOC_HS, "45/2019/QH14", score=0.03, text=HS_TEXT)]

    assert referral.referred_documents(pool, found) == frozenset({DOC_HS})


def test_the_anchored_documents_own_code_never_widens():
    """Review !1262 P3: a header printing the thread's own code must not pull
    another version / copy that carries the same code."""
    found = followup.Anchor(frozenset({DOC_SC}))
    pool = [_hit(DOC_SC, "GMT-SC-01", score=0.03, text="Mã hiệu: GMT-SC-01. " + SC_TEXT),
            _hit(DOC_HS, "GMT-SC-01", score=0.03, text="bản cũ")]

    assert referral.referred_documents(pool, found) == frozenset()


def test_the_anchored_passages_stay_first():
    """Review !1262 P3: a referred document ranked above the thread's own keeps
    the anchored passage at result[0]."""
    found = followup.Anchor(frozenset({DOC_SC}))
    pool = [_hit(DOC_HS, "GMT-HS-01", score=0.05, text=HS_TEXT),
            _hit(DOC_SC, "GMT-SC-01", score=0.04, text=SC_TEXT)]

    kept = followup.restrict_to(pool, found)

    assert [h["document_id"] for h in kept] == [DOC_SC, DOC_HS]
