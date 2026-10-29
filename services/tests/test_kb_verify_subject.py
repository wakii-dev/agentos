"""R-3 + R-6 (spec ``kb-role-clarify-conflict-precision``) — offence ``subject_mismatch``
and the branch / gate / offence metrics.

CI 2026-10-29: "Nhân viên bán thuốc được thưởng FriendSell thế nào?" was answered
from the TVDVKH passage and PASSED the verifier — grounded, cited, wrong case. The
pure half drives :func:`kb_answer_verify.verify_answer` on hit dicts; the cascade
half runs real retrieval + verifier on PG with the composer scripted and the R-1
narrowing switched off, so the verifier is the only thing between the employee
and the wrong case. Synthetic documents only (no real figures, no PII).
"""
from __future__ import annotations

from prometheus_client import REGISTRY

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_verify as verify
from services.runtime.ai import kb_branch as branch
from services.runtime.ai import kb_branch_family as branch_family
from services.runtime.ai import kb_clarify as clarify
from services.runtime.ai import kb_verify_salvage as salvage
from services.runtime.ai import kb_verify_subject as subject
from services.runtime.knowledge import conflict_gate
from services.tests.test_kb_answer_cascade import (  # noqa: F401 - autouse fixtures
    ScriptedLLM, _chunk_with, _conversation, _done, _ingest, _no_ambient_mock,
    _no_rewrite, _scope, _turn,
)
from services.tests.test_kb_branch import (
    NAMED_Q, ONE_DOC, UNNAMED_Q, _cross_doc_hits, _friendsell_kb,
)
from services.tests.test_kb_conflict_gate_evidence import (
    LEAVE_DOC_B, ONLINE_A, ONLINE_B, TENANT, _flag, _kb,
)

#: The wrong case (TVDVKH, chunk 21), the named case (chunk 11), a neutral rule (31).
WRONG = ("Tư vấn dịch vụ khách hàng được tính thưởng FriendSell 5% doanh số đơn "
         "giới thiệu [c:21].")
RIGHT = ("Nhân viên bán thuốc được tính thưởng FriendSell 2% doanh số đơn giới "
         "thiệu [c:11].")
NEUTRAL = "Thưởng FriendSell áp dụng cho đơn giới thiệu hợp lệ [c:31]."


def _count(name: str, **labels) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


# ── R-3: the rule ───────────────────────────────────────────────────────────


def test_answer_citing_the_wrong_case_is_subject_mismatch():
    result = verify.verify_answer(WRONG, _cross_doc_hits(), question=NAMED_Q)
    assert not result.ok
    assert result.reason == subject.REASON_SUBJECT_MISMATCH
    assert [(o.line_index, o.sentence_index) for o in result.offending] == [(0, 0)]
    assert result.detail and "Tư vấn dịch vụ khách hàng" in result.detail[0]


def test_answer_from_the_named_case_or_a_neutral_rule_passes():
    hits = _cross_doc_hits()
    for text in (RIGHT, NEUTRAL, f"{RIGHT} {NEUTRAL}"):
        assert verify.verify_answer(text, hits, question=NAMED_Q).ok, text


def test_no_named_case_means_the_rule_does_not_run():
    hits = _cross_doc_hits()
    assert verify.verify_answer(WRONG, hits, question=UNNAMED_Q).ok
    # pre-R-3 callers (no question) keep their verdict byte-for-byte
    assert verify.verify_answer(WRONG, hits).ok


def test_trailing_marker_belongs_to_the_sentence_before_it():
    text = ("Tư vấn dịch vụ khách hàng được tính 5% doanh số. [c:21] "
            "Nhân viên bán thuốc được tính thưởng FriendSell 2% doanh số. [c:11]")
    result = verify.verify_answer(text, _cross_doc_hits(), question=NAMED_Q)
    assert result.reason == subject.REASON_SUBJECT_MISMATCH
    # "[c:21]" opens sentence 1's fragment but is sentence 0's marker: only 0 offends
    assert [o.sentence_index for o in result.offending] == [0]


def test_offence_codes_pin_the_verifier_reasons():
    assert subject.OFFENCE_CODES == {
        verify.REASON_NO_MARKER, verify.REASON_UNKNOWN_CITATION,
        verify.REASON_UNGROUNDED_CLAIM, verify.REASON_LEFTOVER_SENTINEL,
        verify.REASON_UNCITED_SENTENCE, subject.REASON_SUBJECT_MISMATCH,
    }


# ── R-3: the held / salvage path ────────────────────────────────────────────


def test_salvage_drops_the_wrong_case_sentence_and_keeps_the_right_one():
    hits = _cross_doc_hits()
    text = f"{RIGHT}\n{WRONG}"
    failure = verify.verify_answer(text, hits, question=NAMED_Q)
    before = _count("agentos_kb_verify_offence_total", code="subject_mismatch")
    rescue = salvage.salvage(text, hits, failure, question=NAMED_Q)
    assert rescue.ok and rescue.result.ok
    assert "5%" not in rescue.text and "2%" in rescue.text
    assert _count("agentos_kb_verify_offence_total", code="subject_mismatch") == before + 1


def test_salvage_refuses_when_only_the_wrong_case_was_said():
    hits = _cross_doc_hits()
    failure = verify.verify_answer(WRONG, hits, question=NAMED_Q)
    assert not salvage.salvage(WRONG, hits, failure, question=NAMED_Q).ok


def test_salvage_remainder_still_faces_the_subject_rule():
    """More wrong-case sentences than the drop cap: what is left must not ship."""
    hits = _cross_doc_hits()
    text = "\n".join([RIGHT] + [WRONG] * (salvage.MAX_DROPS + 1))
    failure = verify.verify_answer(text, hits, question=NAMED_Q)
    assert not salvage.salvage(text, hits, failure, question=NAMED_Q).ok


# ── R-6: the branch metric ──────────────────────────────────────────────────


def test_clarify_metric_counts_narrowed_cross_and_same_document():
    def kind(k: str) -> float:
        return _count("agentos_kb_clarify_total", kind=k)

    narrowed, cross, same = kind("narrowed"), kind("cross_document"), kind("same_document")
    clarify.decide(_cross_doc_hits(), question=NAMED_Q)
    clarify.decide(_cross_doc_hits(), question=UNNAMED_Q)
    clarify.decide(ONE_DOC, question="phụ cấp trực cuối tuần bao nhiêu")
    clarify.decide(ONE_DOC[:1], question="phụ cấp trực cuối tuần bao nhiêu")  # no branch
    assert (kind("narrowed"), kind("cross_document"), kind("same_document")) == (
        narrowed + 1, cross + 1, same + 1)


# ── R-6: the conflict-gate metric (PG) ──────────────────────────────────────


def test_conflict_gate_metric_counts_each_outcome(pg_conn):
    def outcome(o: str) -> float:
        return _count("agentos_kb_conflict_gate_total", outcome=o)

    scope_id, leave = _kb(pg_conn)
    a = _ingest(pg_conn, TENANT, ONLINE_A, title="Bán hàng online miền Bắc",
                scope_ids=[scope_id])
    b = _ingest(pg_conn, TENANT, ONLINE_B, title="Bán hàng online miền Nam",
                scope_ids=[scope_id])
    leave_b = _ingest(pg_conn, TENANT, LEAVE_DOC_B, title="Phép năm (bản 2)",
                      scope_ids=[scope_id])
    before = {o: outcome(o) for o in ("blocked", "not_in_evidence", "clear")}

    def gate(pool, evidence):
        return conflict_gate.blocking_conflicts(
            pg_conn, TENANT, document_ids=pool, evidence_document_ids=evidence)

    assert gate([leave["document_id"]], None) == []                       # clear
    _flag(pg_conn, a["document_id"], b["document_id"], "QĐ-2026-822")
    assert gate([leave["document_id"], a["document_id"]],
                [leave["document_id"]]) == []                              # not_in_evidence
    _flag(pg_conn, leave["document_id"], leave_b["document_id"], "QĐ-2026-821")
    assert gate([leave["document_id"], a["document_id"]], [leave["document_id"]])  # blocked
    assert {o: outcome(o) - before[o] for o in before} == {
        "blocked": 1, "not_in_evidence": 1, "clear": 1}


# ── the cascade (real retrieval + verifier on PG) ───────────────────────────


def _without_narrowing(monkeypatch) -> None:
    """Switch R-1 off so the WRONG case reaches the composer: the verifier alone
    must keep its text from the employee (defence in depth, spec R-3)."""
    monkeypatch.setattr(branch, "narrow_named", lambda *a, **k: None)
    # Rev 3: the document-level family step narrows too — off for the same reason
    monkeypatch.setattr(branch_family, "decide", lambda *a, **k: None)


def test_cascade_holds_an_answer_about_the_wrong_case(pg_conn, monkeypatch):
    _sell, care = _friendsell_kb(pg_conn)
    chunk = _chunk_with(pg_conn, care["document_id"], "5% doanh số")
    ScriptedLLM([f"Tư vấn dịch vụ khách hàng được tính thưởng FriendSell 5% doanh số "
                 f"đơn giới thiệu [c:{chunk}]."]).install(monkeypatch)
    _without_narrowing(monkeypatch)
    before = _count("agentos_kb_verify_offence_total", code="subject_mismatch")

    events = _turn(pg_conn, NAMED_Q, conversation_id=_conversation(pg_conn))
    data = _done(events)
    assert data["verdict"] == kb_answer.VERDICT_VERIFY_FAILED, data
    shown = " ".join(str(e.get("data")) for e in events)
    assert "5% doanh số" not in shown and "Tư vấn dịch vụ khách hàng được" not in shown
    assert _count("agentos_kb_verify_offence_total", code="subject_mismatch") == before + 1


def test_cascade_answers_from_the_named_case_without_a_false_alarm(pg_conn, monkeypatch):
    sell, _care = _friendsell_kb(pg_conn)
    chunk = _chunk_with(pg_conn, sell["document_id"], "2% doanh số")
    ScriptedLLM([f"Nhân viên bán thuốc được tính thưởng FriendSell 2% doanh số "
                 f"đơn giới thiệu [c:{chunk}]."]).install(monkeypatch)
    _without_narrowing(monkeypatch)

    data = _done(_turn(pg_conn, NAMED_Q, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED, data
    assert {c["document_id"] for c in data["citations"]} == {sell["document_id"]}
