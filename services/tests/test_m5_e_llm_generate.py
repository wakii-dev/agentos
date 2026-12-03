"""M5 lát (e), #2692: a machine value is substituted into an ``llm_generate`` prompt with
no label and no guard.

Repro from Pha 1 (T-0: moved, asserts unchanged). Green = the gap reproduces; lát (e)
inverts it."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from ._m5_support import INJECTION

# ── G-3 ──────────────────────────────────────────────────────────────────────


def test_repro_g3_llm_generate_prompt_has_injection_and_no_guard(monkeypatch):
    """Gốc: operations/llm_generate.py:225 `_substitute` rồi :284 `complete_text`
    (ai/gateway.py:234, không defended_prompt / check_input). Pha 3 sẽ đảo assert này."""
    from services.runtime.ai import gateway, guard, llm_service
    from services.runtime.operations import llm_generate
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    captured: dict = {}

    def fake_complete_text(llm, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(text="Tóm tắt giả")

    guard_calls: list = []
    monkeypatch.setattr(gateway, "complete_text", fake_complete_text)
    monkeypatch.setattr(llm_service, "LLMService", lambda *a, **k: object())
    monkeypatch.setattr(guard, "check_input", lambda *a, **k: guard_calls.append(1))
    monkeypatch.setattr(llm_generate, "_is_trial_or_mock", lambda *a, **k: None)
    monkeypatch.setattr(llm_generate, "_budget_ceiling", lambda params: 0.0)

    ctx = OpContext(expr=ExprEngine(), extra={
        "_current_op_id": "sum", "_blackboard": {"read": {"caption": INJECTION}},
        "tenant_id": "t1"})
    out = asyncio.run(llm_generate.execute(
        {"prompt": "Tóm tắt: ${read.caption}"}, None, ctx))
    assert out == "Tóm tắt giả"
    assert INJECTION in captured["user_prompt"]
    assert "<du_lieu_ben_ngoai" not in captured["user_prompt"]
    assert guard_calls == []
