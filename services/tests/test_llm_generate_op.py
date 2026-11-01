"""Tests for the ``llm_generate`` operation — the pure-LLM op kind (W4 T-4.1).

Covers the SHARED CONTRACT for this lane:

* registration   — ``llm_generate`` is in the op registry AND the schema enum
                    (builder palette + interpreter dispatch both see it);
* schema          — the operation schema validates a well-formed ``llm_generate``
                    step and rejects a malformed one (fail-closed params);
* real call       — the op calls the gateway via ``LLMService`` (mocked) with the
                    ``${ref}``-substituted prompt and returns the generated text;
* ${ref} subst    — blackboard refs (upstream op outputs / inputs) are resolved
                    into the prompt before the call; a missing REQUIRED ref fails;
* trial mock      — in a trial (``ctx.extra['trial']``) / global mock / no-key the
                    op returns a deterministic mock and NEVER touches the real LLM;
* cost budget     — a call whose estimated cost exceeds the budget fails closed.

The real LLM is NEVER called in these tests — every "real-path" test monkeypatches
``LLMService.complete`` so a regression that bypasses the gateway is caught by the
``called`` assertions, not by a live API hit.
"""

import asyncio
import json

import pandas as pd
import pytest

from services.runtime.operations import (
    CostBudgetExceeded,
    OperationError,
    known_kinds,
)
from services.runtime.operations import llm_generate
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.validator import validate_skill_spec


# ── helpers ──────────────────────────────────────────────────────────────────


def _ctx(**extra) -> OpContext:
    return OpContext(expr=ExprEngine(), extra=dict(extra))


def _run(params, data, ctx):
    return asyncio.run(llm_generate.execute(params, data, ctx))


class _FakeResp:
    def __init__(self, text):
        self.text = text


def _patch_complete(monkeypatch, *, text="GENERATED", api_key="sk-test"):
    """Make a real-path call deterministic: a configured API key (so the op does
    NOT short-circuit to the no-key mock) + a stubbed ``LLMService.complete`` that
    records that it was called and with what."""
    calls: list[dict] = []

    from services.runtime.ai import llm_service as svc_mod

    def _fake_complete(self, **kwargs):
        calls.append(kwargs)
        return _FakeResp(text)

    monkeypatch.setattr(svc_mod.LLMService, "complete", _fake_complete)
    # A non-empty key so _is_trial_or_mock() does not force the no-key mock.
    from services.api import config as cfg
    monkeypatch.setattr(cfg.settings, "anthropic_api_key", api_key, raising=False)
    # Ensure the global mock env switch is off for the real-path tests.
    monkeypatch.setattr(cfg, "llm_mock_enabled", lambda override=None: False)
    return calls


# ── registration ─────────────────────────────────────────────────────────────


def test_llm_generate_registered_kind():
    assert "llm_generate" in known_kinds()


def test_llm_generate_in_builder_palette():
    from services.runtime.specs.kinds import builder_kinds

    assert "llm_generate" in builder_kinds()["op_kinds"]


# ── schema validation ────────────────────────────────────────────────────────


def _spec(op_params):
    return {
        "skill_id": "an_tom_luoc",
        "name": "An Tóm Lược",
        "skill_type": "narrative",
        "version": 1,
        "inputs": [{"name": "doc", "type": "text"}],
        "outputs": [{"name": "summary", "type": "text"}],
        "operations": [
            {"id": "summary", "kind": "llm_generate", "input_ref": "doc", "params": op_params}
        ],
    }


def test_schema_validates_llm_generate_step():
    spec = _spec({"prompt": "Tóm tắt: ${doc}", "max_tokens": 256, "model_tier": "light"})
    result = validate_skill_spec(spec)
    assert result.ok, [str(e) for e in result.errors]


def test_schema_rejects_missing_prompt():
    # `prompt` is required by params_llm_generate.
    spec = _spec({"max_tokens": 256})
    result = validate_skill_spec(spec)
    assert not result.ok


def test_schema_rejects_unknown_param():
    spec = _spec({"prompt": "hi", "temperature": 0.9})  # additionalProperties:false
    result = validate_skill_spec(spec)
    assert not result.ok


def test_schema_rejects_bad_model_tier():
    spec = _spec({"prompt": "hi", "model_tier": "ultra"})  # not in enum
    result = validate_skill_spec(spec)
    assert not result.ok


# ── real-path execution (gateway mocked) ─────────────────────────────────────


def test_executes_and_returns_text(monkeypatch):
    calls = _patch_complete(monkeypatch, text="Đây là bản tóm tắt.")
    out = _run({"prompt": "Tóm tắt nội dung"}, None, _ctx())
    assert out == "Đây là bản tóm tắt."
    assert len(calls) == 1
    assert calls[0]["user_prompt"] == "Tóm tắt nội dung"


def test_ref_substitution_from_blackboard(monkeypatch):
    calls = _patch_complete(monkeypatch)
    ctx = _ctx(_blackboard={"doc": "Báo cáo quý 1", "prior": "ngữ cảnh"})
    _run({"prompt": "Tóm tắt: ${doc} (bối cảnh ${prior})"}, None, ctx)
    assert calls[0]["user_prompt"] == "Tóm tắt: Báo cáo quý 1 (bối cảnh ngữ cảnh)"


def test_ref_substitution_from_input_ref(monkeypatch):
    calls = _patch_complete(monkeypatch)
    # `data` is the resolved input_ref value; exposed as ${input}.
    _run({"prompt": "Phân loại: ${input}"}, "khiếu nại đơn hàng", _ctx())
    assert calls[0]["user_prompt"] == "Phân loại: khiếu nại đơn hàng"


def test_missing_required_ref_fails_closed(monkeypatch):
    _patch_complete(monkeypatch)
    with pytest.raises(OperationError):
        _run({"prompt": "Tóm tắt: ${doc}"}, None, _ctx(_blackboard={}))


def test_optional_ref_renders_empty(monkeypatch):
    calls = _patch_complete(monkeypatch)
    _run({"prompt": "Bối cảnh:${ctx_note?}END"}, None, _ctx(_blackboard={}))
    assert calls[0]["user_prompt"] == "Bối cảnh:END"


def test_output_field_writes_into_frame(monkeypatch):
    _patch_complete(monkeypatch, text="LABEL")
    frame = pd.DataFrame({"text": ["a", "b"]})
    out = _run({"prompt": "x", "output_field": "label"}, frame, _ctx())
    assert isinstance(out, pd.DataFrame)
    assert out["label"].tolist() == ["LABEL", "LABEL"]
    # Input frame not mutated.
    assert "label" not in frame.columns


# ── trial / mock mode — NEVER calls the real LLM ─────────────────────────────


def test_trial_mode_returns_mock_without_calling_llm(monkeypatch):
    called = {"n": 0}

    from services.runtime.ai import llm_service as svc_mod

    def _boom(self, **kwargs):  # must NOT be reached in a trial
        called["n"] += 1
        raise AssertionError("real LLM called during trial")

    monkeypatch.setattr(svc_mod.LLMService, "complete", _boom)
    from services.api import config as cfg
    monkeypatch.setattr(cfg.settings, "anthropic_api_key", "sk-live", raising=False)
    monkeypatch.setattr(cfg, "llm_mock_enabled", lambda override=None: False)

    out = _run({"prompt": "Tóm tắt báo cáo"}, None, _ctx(trial=True))
    assert called["n"] == 0
    assert isinstance(out, str) and "MÔ PHỎNG" in out


def test_trial_mock_is_deterministic():
    a = _run({"prompt": "Phân loại đơn"}, None, _ctx(trial=True))
    b = _run({"prompt": "Phân loại đơn"}, None, _ctx(trial=True))
    assert a == b


def test_no_api_key_in_a_real_run_fails_loud_not_mock(monkeypatch):
    """F-5: a REAL run (no trial flag) with no LLM available must FAIL, never emit a
    labelled placeholder downstream — that placeholder was being written to a Jira
    comment to the requester. A trial still mocks (test_trial_mock_is_deterministic)."""
    from services.runtime.ai import llm_service as svc_mod
    from services.runtime.operations.base import OperationError

    def _boom(self, **kwargs):
        raise AssertionError("real LLM called with no api key")

    monkeypatch.setattr(svc_mod.LLMService, "complete", _boom)
    from services.api import config as cfg
    monkeypatch.setattr(cfg.settings, "anthropic_api_key", "", raising=False)
    monkeypatch.setattr(cfg, "llm_mock_enabled", lambda override=None: False)

    with pytest.raises(OperationError, match="no-api-key"):
        _run({"prompt": "x"}, None, _ctx())  # no trial flag, no key → fail-loud


# ── cost-budget guard ────────────────────────────────────────────────────────


def test_cost_budget_exceeded_fails_closed(monkeypatch):
    calls = _patch_complete(monkeypatch)
    # heavy tier + 8192 output tokens is far over a tiny per-op cap → blocked
    # BEFORE the gateway call (calls stays empty).
    with pytest.raises(CostBudgetExceeded):
        _run(
            {"prompt": "x", "model_tier": "heavy", "max_tokens": 8192, "cost_budget_usd": 0.0001},
            None,
            _ctx(),
        )
    assert calls == []


def test_cost_estimate_prices_the_feature_resolved_model():
    # The pre-call estimate must resolve the model with the SAME feature the
    # real call uses (a hardcoded light-tier feature would underprice a
    # standard-tier call under model_tier="auto" and let it slip the budget).
    from services.runtime.operations.llm_generate import _estimate_pre_call_cost

    _, light_model = _estimate_pre_call_cost(
        prompt="x", system_prompt="", feature="summary",
        model_tier="auto", max_tokens=64, tenant_id=None)
    _, std_model = _estimate_pre_call_cost(
        prompt="x", system_prompt="", feature="chat",
        model_tier="auto", max_tokens=64, tenant_id=None)
    from services.runtime.ai.llm_service import _resolve_model
    assert light_model == _resolve_model("summary", "auto", None)
    assert std_model == _resolve_model("chat", "auto", None)
    assert light_model != std_model  # the tiers genuinely diverge


def test_cost_estimate_is_zero_for_a_self_hosted_tier(monkeypatch):
    # ADR-0057: a self-hosted (openai_compat) tier has no per-token price, so the
    # pre-call estimate must be 0.0 — a USD budget must never block a call that will
    # be recorded as free (the authoritative post-call cost is also 0.0).
    from services.runtime.operations.llm_generate import _estimate_pre_call_cost

    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_STANDARD", "http://ollama.local:11434/v1")
    cost, _model = _estimate_pre_call_cost(
        prompt="x" * 10_000, system_prompt="y" * 10_000, feature="chat",
        model_tier="standard", max_tokens=8192, tenant_id=None)
    assert cost == 0.0


def test_within_budget_calls_gateway(monkeypatch):
    calls = _patch_complete(monkeypatch)
    out = _run(
        {"prompt": "x", "model_tier": "light", "max_tokens": 64, "cost_budget_usd": 1.0},
        None,
        _ctx(),
    )
    assert out == "GENERATED"
    assert len(calls) == 1


# ── end-to-end through the interpreter (blackboard wiring) ───────────────────


def test_interpreter_runs_llm_generate_op(monkeypatch):
    calls = _patch_complete(monkeypatch, text="bản tóm tắt cuối")
    spec = _spec({"prompt": "Tóm tắt: ${doc}"})
    interp = Interpreter()
    result = asyncio.run(interp.run_skill_spec(spec, {"doc": "nội dung dài"}))
    assert result.outputs["summary"] == "bản tóm tắt cuối"
    assert calls[0]["user_prompt"] == "Tóm tắt: nội dung dài"


def test_interpreter_trial_uses_mock(monkeypatch):
    from services.runtime.ai import llm_service as svc_mod

    monkeypatch.setattr(
        svc_mod.LLMService, "complete",
        lambda self, **kw: (_ for _ in ()).throw(AssertionError("real LLM in trial")),
    )
    from services.runtime.specs.trial import contract_trial_runner

    spec = _spec({"prompt": "Tóm tắt: ${doc}"})
    out = asyncio.run(contract_trial_runner(spec, {"doc": "mẫu"}))
    # Trial must NOT error, must NOT have hit the gateway, and must be HONEST:
    # the output is a mock generation → status "simulated" (same contract as
    # fetch/FetchNotAvailable, AC-7.1) — never pass/fail judged on mock text.
    assert out["status"] == "simulated"
    assert out["mode"] == "simulated"
    assert "Mô phỏng" in out["output_summary"]


# ── TD-1341: the op goes through the redacting gateway, fail-closed ─────────

_PII_NAME = "Nguyễn Văn An"
_PII_EMAIL = "an.nguyen@example.com"


def test_pii_never_reaches_the_llm_and_is_restored_in_the_output(monkeypatch):
    """The model sees sentinels only; the op's output carries the real values back."""
    calls = _patch_complete(monkeypatch)
    from services.runtime.ai import llm_service as svc_mod

    def _echo(self, **kwargs):
        calls.append(kwargs)
        return _FakeResp("Tóm tắt: " + kwargs["user_prompt"])

    monkeypatch.setattr(svc_mod.LLMService, "complete", _echo)
    out = _run({"prompt": "khách ${input.name}, email ${input.email}",
                "system_prompt": f"gửi cho {_PII_NAME}"},
               {"name": _PII_NAME, "email": _PII_EMAIL}, _ctx(tenant_id="fptshop"))
    sent = json.dumps(calls, ensure_ascii=False)
    assert _PII_NAME not in sent and _PII_EMAIL not in sent
    assert "«NAME_1»" in calls[0]["user_prompt"] and "«NAME_1»" in calls[0]["system_prompt"]
    assert calls[0]["metadata"]["redaction_applied"] is True
    assert _PII_NAME in out and _PII_EMAIL in out and "«" not in out


def test_redaction_error_fails_closed_before_any_llm_call(monkeypatch):
    calls = _patch_complete(monkeypatch)
    from services.runtime.ai import redactor as red_mod

    def _broken(self, *a, **k):
        raise red_mod.NerUnavailableError("NER layer down")

    monkeypatch.setattr(red_mod.Redactor, "redact", _broken)
    with pytest.raises(llm_generate.OperationError, match="NER layer down"):
        _run({"prompt": f"Khách {_PII_NAME}"}, None, _ctx())
    assert calls == []


def test_unknown_feature_is_rejected_before_any_llm_call(monkeypatch):
    calls = _patch_complete(monkeypatch)
    with pytest.raises(llm_generate.OperationError, match="unknown LLM feature"):
        _run({"prompt": "hi", "feature": "kb_derive_but_typo"}, None, _ctx())
    assert calls == []
    # Also refused in a trial, so the misconfiguration shows before activation.
    with pytest.raises(llm_generate.OperationError, match="unknown LLM feature"):
        _run({"prompt": "hi", "feature": "nope"}, None, _ctx(trial=True))


def test_unrestorable_sentinel_in_the_reply_fails_closed(monkeypatch):
    _patch_complete(monkeypatch, text="Kết quả cho «NAME_9»")
    with pytest.raises(llm_generate.OperationError, match="NAME_9"):
        _run({"prompt": "hi"}, None, _ctx())
