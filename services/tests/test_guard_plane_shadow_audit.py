"""S3b: the condition audit's appended delta is shadowed, and a blocked delta still returns None."""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_condition_audit as audit
from services.runtime.ai.guard import GuardVerdict
from services.runtime.ai.guard.prompt import build_output_prompt, format_output_shown
from services.runtime.ai.kb_answer_verify import VerifyResult
from services.tests._guard_plane_shadow_support import (
    QUESTION,
    RecordingShadow,
    TURN_ID,
    fake_turn,
    install_shadow,
)

ANSWER = "Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm [c:812]."
CLAUSE = "Nhân viên thử việc không thuộc đối tượng áp dụng"


@pytest.mark.parametrize(("action", "category"), [("allow", "none"), ("block", "politics")])
def test_kb_condition_audit_shadowed(monkeypatch, action, category):
    events: list = []
    shadow = RecordingShadow(events)
    install_shadow(monkeypatch, shadow)
    monkeypatch.setattr(audit, "enabled", lambda: True)
    monkeypatch.setattr(audit, "audit_passages",
                        lambda hits, cited: [{"id": 812, "text": CLAUSE}])
    monkeypatch.setattr(audit, "_ask", lambda turn, display, passages: {"items": [812]})
    monkeypatch.setattr(audit, "accepted_quotes", lambda payload, passages, **kw: [(812, CLAUSE)])
    monkeypatch.setattr(audit, "verify_answer",
                        lambda text, hits, **kw: VerifyResult(ok=True, cited_ids=(812,)))

    def fake_check_output(question, text, **kw):
        events.append(("legacy", text, question, kw.get("shown")))
        return GuardVerdict(action, category, "output", "model", 3)

    monkeypatch.setattr(audit, "check_output", fake_check_output)
    turn = fake_turn(search_question=QUESTION)
    result = VerifyResult(ok=True, cited_ids=(812,))

    outcome = audit.augment(turn, [], answer=ANSWER, result=result)

    assert [e[0] for e in events] == ["legacy", "shadow"]
    delta = events[0][1]
    assert len(shadow.calls) == 1
    call = shadow.calls[0]
    assert call["check_id"] == f"{TURN_ID}:audit"
    assert call["hook"] == "output"
    assert call["surface"] == "kb_chat"
    # The shadow judges the SAME text the legacy guard judged: shown tail + delta.
    user = build_output_prompt({}, QUESTION, delta, shown=format_output_shown(events[0][3]))[1]
    assert f"<cau_tra_loi>{call['text']}</cau_tra_loi>" in user
    assert call["context"] == QUESTION
    if action == "block":
        assert outcome is None
    else:
        assert outcome is not None and outcome.delta == delta


def test_kb_condition_audit_context_is_the_resolved_question(monkeypatch):
    shadow = RecordingShadow()
    install_shadow(monkeypatch, shadow)
    monkeypatch.setattr(audit.formulations, "resolved_question", lambda turn: "RESOLVED-QUESTION")
    monkeypatch.setattr(audit, "enabled", lambda: True)
    monkeypatch.setattr(audit, "audit_passages",
                        lambda hits, cited: [{"id": 812, "text": CLAUSE}])
    monkeypatch.setattr(audit, "_ask", lambda turn, display, passages: {"items": [812]})
    monkeypatch.setattr(audit, "accepted_quotes", lambda payload, passages, **kw: [(812, CLAUSE)])
    monkeypatch.setattr(audit, "verify_answer",
                        lambda text, hits, **kw: VerifyResult(ok=True, cited_ids=(812,)))
    monkeypatch.setattr(audit, "check_output",
                        lambda *a, **kw: GuardVerdict("allow", "none", "output", "model", 3))

    audit.augment(fake_turn(search_question=QUESTION), [], answer=ANSWER,
                  result=VerifyResult(ok=True, cited_ids=(812,)))

    assert shadow.calls[0]["context"] == "RESOLVED-QUESTION"
