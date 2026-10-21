"""TD-0342 — when T1 answers from the employee's OWN wording, the "Mình hiểu câu hỏi
là …" line must not show the rewrite (the FE keeps the ``rewrite`` frame's text unless
``done.standalone_question`` replaces it). Stage-level double, no DB, no model.

kb-v2-port T-11: the seams are v2's — T1 looks the FAQ up through
``kb_faq_grounding.faq_for_turn`` and displays it through ``kb_display.display_reply``;
the matched FAQ is near-exact here, so it stays the answer (not parked as grounds).
"""
from __future__ import annotations

from types import SimpleNamespace

from services.runtime.ai import kb_answer_stages as stages


def _run(monkeypatch, *, matched: str, standalone: str) -> SimpleNamespace:
    faq = SimpleNamespace(id=7, answer="12 ngày.", matched_question=matched, scope_ids=[],
                          owner_contact=None, matched_text=matched, question=matched)
    monkeypatch.setattr(stages.faq_grounding, "faq_for_turn", lambda *a, **k: faq)
    monkeypatch.setattr(stages.faq_evidence, "is_near_exact", lambda *a, **k: True)
    monkeypatch.setattr(stages.closure, "retrieval_scope_ids", lambda *a, **k: [])
    monkeypatch.setattr(stages.scope_mod, "resolve_from_candidates",
                        lambda *a, **k: SimpleNamespace(status="resolved"))
    monkeypatch.setattr(stages.kb_display, "display_reply", lambda answer, **k: answer)
    monkeypatch.setattr(stages, "prior_assistant_replies", lambda turn: [])
    monkeypatch.setattr(stages, "citation_from_faq", lambda f, **k: {"faq_id": f.id})
    monkeypatch.setattr(stages, "emit_done", lambda turn, **k: {"event": "done"})
    turn = SimpleNamespace(
        conn=None, tenant_id="t", turn_id="tt", groups=[], roles=[],
        clean_question="nghỉ phép năm mấy ngày", search_question=standalone or
        "nghỉ phép năm mấy ngày", standalone_question=standalone, intent=None)
    stages.t1_faq(turn, [0.0], requested=SimpleNamespace(scope=None), visible=[])
    return SimpleNamespace(turn=turn)


def test_own_wording_match_replaces_the_rewrite_in_done(monkeypatch):
    out = _run(monkeypatch, matched="nghỉ phép năm mấy ngày",
               standalone="nghỉ phép năm của khối vaccine mấy ngày")
    assert out.turn.standalone_question == "nghỉ phép năm mấy ngày"


def test_rewrite_match_keeps_the_rewrite(monkeypatch):
    rewrite = "nghỉ phép năm của khối vaccine mấy ngày"
    out = _run(monkeypatch, matched=rewrite, standalone=rewrite)
    assert out.turn.standalone_question == rewrite


def test_no_rewrite_stays_without_an_understood_as_line(monkeypatch):
    out = _run(monkeypatch, matched="nghi phep nam may ngay", standalone="")
    assert out.turn.standalone_question == ""
