"""The input shadow steps aside in enforce, and the outbound-write check is Guard Plane-decided."""
from __future__ import annotations

import pytest

from services.runtime.ai import guard, kb_answer
from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
from services.runtime.tools import mcp_egress_guard as egress
from services.tests._guard_plane_input_support import (
    CONN,
    fallback_count,
    gp_verdict,
    install,
    legacy_verdict,
)
from services.tests._guard_plane_shadow_support import (
    RecordingShadow,
    fake_turn,
    install_shadow,
)

CONTEXT = "Câu hỏi trước: nghỉ phép\nTrả lời trước: 12 ngày"
EGRESS_TEXT = "Nội dung gửi ra ngoài"


def _kb_input_guard(monkeypatch, shadow, mode):
    from services.runtime.ai.guard import guard_plane_input

    monkeypatch.setattr(guard_plane_input, "input_mode", lambda: mode)
    monkeypatch.setattr(kb_answer, "check_input", lambda text, **kw: legacy_verdict(
        action="allow", source="model", category="none"))
    monkeypatch.setattr(kb_answer, "_guard_context", lambda turn: CONTEXT)
    monkeypatch.setattr(kb_answer, "emit_done", lambda turn, **kw: {"done": kw})
    install_shadow(monkeypatch, shadow)
    return kb_answer._guard_input(fake_turn())


# ── The input shadow steps aside while the Guard Plane decides input ───────

def test_enforce_submits_no_input_shadow(monkeypatch):
    shadow = RecordingShadow()
    _kb_input_guard(monkeypatch, shadow, "enforce")
    assert shadow.calls == []


def test_off_still_submits_the_input_shadow(monkeypatch):
    shadow = RecordingShadow()
    _kb_input_guard(monkeypatch, shadow, "off")
    assert [c["check_id"] for c in shadow.calls] == ["turn-42:input"]


def _drain(gen):
    while True:
        try:
            next(gen)
        except StopIteration as stop:
            return stop.value


def test_enforce_still_submits_the_output_shadow(monkeypatch):
    from services.runtime.ai import kb_answer_progressive as progressive
    from services.runtime.ai.guard import guard_plane_input
    from services.runtime.ai.kb_answer_verify import VerifyResult

    monkeypatch.setattr(guard_plane_input, "input_mode", lambda: "enforce")
    shadow = RecordingShadow()
    install_shadow(monkeypatch, shadow)
    monkeypatch.setattr(progressive, "check_output", lambda q, t, **kw: legacy_verdict(
        action="allow", source="model", category="none"))
    monkeypatch.setattr(progressive, "verify_answer",
                        lambda body, hits, **kw: VerifyResult(ok=True, cited_ids=(1,)))
    monkeypatch.setattr(progressive, "_batch_size", lambda: 1)

    def stream():
        yield {"type": "text", "text": "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "}

    _drain(progressive._emit_verified(fake_turn(search_question="q"), [], stream(),
                                      mock=False, prior_replies=[]))
    assert [c["hook"] for c in shadow.calls] == ["output"]


# ── Outbound-write content is decided by the Guard Plane in enforce ────────

def _req():
    from types import SimpleNamespace

    return SimpleNamespace(server_key="crm", tool_name="post", tenant_id="t-1",
                           policy=SimpleNamespace(audience="customer"))


def test_engine_block_on_external_publish_stops_the_egress(monkeypatch):
    rec = install(monkeypatch, verdict=gp_verdict("block", "judge", "politics", direction="output"))
    with pytest.raises(egress.EgressBlocked) as exc:
        egress._check_guard(CONN, _req(), [EGRESS_TEXT], "hash-1")
    assert exc.value.stage == egress.STAGE_GUARD
    assert exc.value.reason == "politics"
    assert rec.legacy == []


def test_engine_gets_the_egress_context_and_the_text_verbatim(monkeypatch):
    rec = install(monkeypatch, verdict=gp_verdict(direction="output"))
    with pytest.raises(egress.EgressBlocked):
        egress._check_guard(CONN, _req(), [EGRESS_TEXT], "hash-1")
    assert len(rec.client.calls) == 1
    call = rec.client.calls[0]
    assert call["hook"] == "output"
    assert call["text"] == EGRESS_TEXT
    assert call["context"].startswith("Nội dung sắp gửi ra ngoài qua crm.post")


def test_kb_chat_output_makes_no_guard_plane_call_in_enforce(monkeypatch):
    rec = install(monkeypatch, verdict=gp_verdict(direction="output"))
    guard.check_output("câu hỏi", "câu trả lời", conn=CONN, surface="kb_chat",
                       tenant_id="t-1", turn_id="u-1")
    assert rec.client.calls == []
    assert [c[0] for c in rec.legacy] == ["output"]
    assert rec.legacy[0][2] == {"conn": CONN, "surface": "kb_chat", "tenant_id": "t-1", "turn_id": "u-1"}


def test_no_verdict_on_external_publish_falls_back_and_counts(monkeypatch):
    rec = install(monkeypatch, error=GuardPlaneError("timeout"))
    before = fallback_count("external_publish", "timeout")
    egress._check_guard(CONN, _req(), [EGRESS_TEXT], "hash-1")
    assert [c[0] for c in rec.legacy] == ["output"]
    assert fallback_count("external_publish", "timeout") == before + 1
