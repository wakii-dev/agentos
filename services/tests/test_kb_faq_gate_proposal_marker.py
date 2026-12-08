"""#2769 review of !1134 — the gate's verdict on a row has ONE marker and ONE derivation.

Pure (no database): ``faq_gate_proposal.proposal_of`` is the only reader of the marker
``needs_review_reason = gate_cancel:<reason>``; ``reject_reason`` (also written by a
human cancel) never decides it, and a flag another check wrote is never read as the
gate's. A ``rejected`` row no person cancelled is "Cổng chặn" (``blocked``), never "Huỷ".
An edit is judged on its new text; an override on the edit decides the proposal.
"""

from __future__ import annotations

from services.runtime.knowledge import faq_gate as gate
from services.runtime.knowledge import faq_gate_proposal as p
from services.runtime.knowledge.faq_review_state import (
    REVIEW_BLOCKED, REVIEW_CANCELLED, review_state,
)

FLAGGED = {
    "id": 7,
    "status": "candidate",
    "approval_stage_id": 1,
    **p.flag_fields(gate.REASON_ANSWER_HEADING_ONLY, "đáp án chỉ là tiêu đề"),
}


def test_the_marker_is_written_and_read_by_one_pair():
    assert FLAGGED["needs_review_reason"] == p.MARKER + gate.REASON_ANSWER_HEADING_ONLY
    assert p.proposal_of(FLAGGED) == {
        "kind": p.KIND_PROPOSED, "reason": gate.REASON_ANSWER_HEADING_ONLY,
        "detail": "đáp án chỉ là tiêu đề"}
    assert p.is_proposed_cancel(FLAGGED)


def test_another_checks_flag_is_never_read_as_the_gates_even_with_a_reject_reason():
    """Before: needs_review + a non-empty reject_reason ⇒ "Đề xuất huỷ" — so a source
    change / rebind / regen flag showed the gate's stale reason and a release cleared it."""
    for reason in (gate.REASON_SOURCE_CHANGED, "unbound", "source_not_effective"):
        other = {**FLAGGED, "needs_review_reason": reason}
        assert p.proposal_of(other) is None, reason
        assert p.cleared_fields(other) == {} and p.release_verdict(other, None) is None
        assert _edit(other, q=True, a=True) is None
        assert p.fields_after_edit(other, None, overridden=True) == {}


def test_a_human_cancel_is_cancelled_and_a_gate_quarantine_is_blocked():
    human = {"status": "rejected", "cancel_reason_code": "SAI_NOI_DUNG",
             "reject_reason": "Câu trả lời sai: x"}
    assert p.proposal_of(human) is None
    assert review_state(human, ()) == REVIEW_CANCELLED
    quarantined = {"status": "rejected", "cancel_reason_code": None,
                   "reject_reason": f"{gate.REASON_SECTION_MISSING}: không tìm thấy mục"}
    assert p.proposal_of(quarantined) == {
        "kind": p.KIND_BLOCKED, "reason": gate.REASON_SECTION_MISSING,
        "detail": "không tìm thấy mục"}
    assert review_state(quarantined, ()) == REVIEW_BLOCKED
    assert review_state({**quarantined, "reject_reason": None}, ()) == REVIEW_BLOCKED
    # A row that does not carry the fact is not guessed about.
    unknown = {"status": "rejected", "reject_reason": "x: y"}
    assert p.proposal_of(unknown) is None and review_state(unknown, ()) == REVIEW_CANCELLED


def _boom() -> gate.GateOutcome:
    raise AssertionError("this check does not own the refusal and must not be asked")


OK = gate.GateOutcome(True)
D10_FAIL = gate.GateOutcome(False, gate.REASON_CLAIM_NOT_IN_SOURCE, "số 31 không có")


def _flagged(reason: str) -> dict:
    return {**FLAGGED, **p.flag_fields(reason, "lời cổng")}


def _edit(row: dict, *, q: bool = False, a: bool = False, grounded=OK, in_context=_boom,
          rivals=_boom) -> gate.GateOutcome | None:
    return p.edit_verdict(row, question_changed=q, answer_changed=a, grounded=grounded,
                          in_context=in_context, rivals=rivals)


def test_an_unchanged_text_replays_for_every_reason():
    for reason in (gate.REASON_ANSWER_HEADING_ONLY, gate.REASON_ANSWER_NOT_VERBATIM,
                   gate.REASON_CONFLICT, "some_future_reason"):
        replay = _edit(_flagged(reason))
        assert replay is not None and not replay.ok and replay.reason == reason
        fields = p.fields_after_edit(_flagged(reason), replay, overridden=False)
        assert fields["needs_review_reason"] == p.MARKER + reason


def test_r3_reasons_are_rejudged_by_r3_on_the_new_text():
    row = _flagged(gate.REASON_QUESTION_MISSING_QUALIFIER)
    passed = _edit(row, q=True, in_context=lambda: OK, rivals=lambda: OK)
    assert passed is not None and passed.ok
    assert p.fields_after_edit(row, passed, overridden=False) == {
        "needs_review": False, "needs_review_reason": None, "reject_reason": None}
    still = gate.GateOutcome(False, gate.REASON_ANSWER_HEADING_ONLY, "chỉ là tiêu đề")
    kept = p.fields_after_edit(row, _edit(row, a=True, in_context=lambda: still), overridden=False)
    assert kept["needs_review_reason"] == p.MARKER + gate.REASON_ANSWER_HEADING_ONLY
    assert kept["reject_reason"].endswith("chỉ là tiêu đề"), "the flag describes the text HR reads"


def test_a_not_verbatim_refusal_survives_a_question_only_edit():
    """Review P1: R-3 alone used to clear a span refusal on a question edit."""
    row = _flagged(gate.REASON_ANSWER_NOT_VERBATIM)
    kept = _edit(row, q=True, in_context=lambda: OK)
    assert kept is not None and kept.reason == gate.REASON_ANSWER_NOT_VERBATIM
    assert _edit(row, a=True, grounded=D10_FAIL, in_context=lambda: OK).reason == (
        gate.REASON_ANSWER_NOT_VERBATIM), "an ungrounded new answer answers nothing"
    assert _edit(row, a=True, grounded=OK, in_context=lambda: OK, rivals=lambda: OK).ok


def test_a_conflict_ends_only_when_no_disagreeing_rival_is_published():
    """Review P1: a question edit on a conflict-flagged row used to clear it via R-3."""
    row = _flagged(gate.REASON_CONFLICT)
    rival = gate.GateOutcome(False, gate.REASON_CONFLICT, "mâu thuẫn")
    assert _edit(row, q=True, in_context=lambda: OK, rivals=lambda: rival).reason == (
        gate.REASON_CONFLICT)
    assert _edit(row, q=True, in_context=lambda: OK, rivals=lambda: OK).ok


def test_an_unknown_reason_is_kept_whatever_the_edit():
    row = _flagged("some_future_reason")
    kept = _edit(row, q=True, a=True, in_context=lambda: OK, rivals=lambda: OK)
    assert kept is not None and not kept.ok and kept.reason == "some_future_reason"


def test_an_override_on_the_edit_decides_the_proposal_and_records_both_refusals():
    replay = _edit(FLAGGED)
    assert p.fields_after_edit(FLAGGED, replay, overridden=True)["needs_review"] is False
    both = p.override_outcome(D10_FAIL, replay, "bản giấy")
    assert both is not None and D10_FAIL.detail in both.detail and replay.reason in both.detail
    assert p.override_outcome(OK, replay, "bản giấy") == replay
    assert p.override_outcome(OK, replay, "") is None
    assert p.override_outcome(OK, OK, "bản giấy") is None


def test_a_release_that_moved_nothing_names_the_held_back_proposals():
    waiting = [FLAGGED, {**FLAGGED, "id": 8}]
    err = p.nothing_released(waiting, True, 3, "Cấp 2")
    assert getattr(err, "code", "") == p.CODE_ONLY_PROPOSALS
    assert getattr(p.nothing_released([], True, 3, "Cấp 2"), "code", "") == "NOTHING_PENDING"
    plain = {**FLAGGED, "needs_review": False}
    assert getattr(p.nothing_released([FLAGGED, plain], True, 3, "Cấp 2"), "code", "") == (
        "NOTHING_PENDING")


def test_every_cleared_refusal_passes_r3_then_the_rival_check():
    """Review P3: the publish order on the new text — R-3 first, then condition 4 — for
    every reason, so a conflict edit that broke R-3 (or an R-3 fix that now meets a
    published rival) keeps the flag."""
    broke_r3 = gate.GateOutcome(False, gate.REASON_QUESTION_MISSING_QUALIFIER, "mất phạm vi")
    conflict = _flagged(gate.REASON_CONFLICT)
    kept = _edit(conflict, q=True, in_context=lambda: broke_r3, rivals=_boom)
    assert kept is not None and kept.reason == gate.REASON_QUESTION_MISSING_QUALIFIER
    rival = gate.GateOutcome(False, gate.REASON_CONFLICT, "mâu thuẫn")
    r3_row = _flagged(gate.REASON_QUESTION_MISSING_QUALIFIER)
    assert _edit(r3_row, q=True, in_context=lambda: OK, rivals=lambda: rival).reason == (
        gate.REASON_CONFLICT)


def test_the_rival_recheck_keeps_the_flag_without_a_source_to_compare(monkeypatch):
    """Review P2: a deleted document / no scope used to read as "no rival" and clear it."""
    monkeypatch.setattr(p, "_context", lambda conn, tenant_id, row: ({}, {}, []))
    out = p.recheck_rivals(None, "t", {"id": 1, "source_document_id": 9}, question="q", answer="a")
    assert not out.ok and out.reason == gate.REASON_CONFLICT
    monkeypatch.setattr(p, "_context", lambda conn, tenant_id, row: ({"id": 9}, {}, []))
    assert not p.recheck_rivals(None, "t", {"id": 1}, question="q", answer="a").ok
