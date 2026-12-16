"""S2: the KB input check is shadowed after the legacy verdict, and changes nothing."""
from __future__ import annotations

import importlib

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai.guard import GuardVerdict
from services.tests._guard_plane_shadow_support import (
    QUESTION,
    RecordingShadow,
    TEXT,
    TURN_ID,
    fake_turn,
    install_shadow,
    SHADOW_MODULE,
)

CONTEXT = "Câu hỏi trước: nghỉ phép\nTrả lời trước: 12 ngày"


def _run_guard(monkeypatch, events, legacy):
    def fake_check_input(text, *, conn, surface, tenant_id, turn_id, context=None):
        events.append(("legacy", text, context))
        return legacy

    monkeypatch.setattr(kb_answer, "check_input", fake_check_input)
    monkeypatch.setattr(kb_answer, "_guard_context", lambda turn: CONTEXT)
    monkeypatch.setattr(kb_answer, "emit_done", lambda turn, **kw: {"done": kw})
    return kb_answer._guard_input(fake_turn())


@pytest.mark.parametrize(
    ("action", "category"),
    [("allow", "none"), ("block", "politics"), ("escalate", "self_harm")],
)
def test_kb_input_shadowed_after_legacy(monkeypatch, action, category):
    from services.runtime.ai.guard.guard_plane_client import Verdict

    events: list = []
    shadow = RecordingShadow(events)
    install_shadow(monkeypatch, shadow)
    legacy = GuardVerdict(action, category, "input", "model", 7)

    frame = _run_guard(monkeypatch, events, legacy)

    assert [e[0] for e in events] == ["legacy", "shadow"]
    assert events[0] == ("legacy", TEXT, CONTEXT)
    assert len(shadow.calls) == 1
    call = shadow.calls[0]
    assert call["check_id"] == f"{TURN_ID}:input"
    assert call["hook"] == "input"
    assert call["surface"] == "kb_chat"
    assert call["text"] == TEXT
    assert call["context"] == CONTEXT
    assert call["legacy"] == Verdict(action, category, "input", "model", 7, False)

    install_shadow(monkeypatch, None)
    assert _run_guard(monkeypatch, [], legacy) == frame


def test_legacy_verdict_maps_straight_across(monkeypatch):
    from services.runtime.ai.guard.guard_plane_client import Verdict

    shadow = RecordingShadow()
    install_shadow(monkeypatch, shadow)
    legacy = GuardVerdict("block", "jailbreak", "input", "cache", 12)

    importlib.import_module(SHADOW_MODULE).shadow_check(
        f"{TURN_ID}:input", "input", QUESTION, None, legacy)

    assert shadow.calls[0]["legacy"] == Verdict("block", "jailbreak", "input", "cache", 12, False)
