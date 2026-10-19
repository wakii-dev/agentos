"""D1+D3 unit tests — provider-agnostic dispatch + generic evaluate_rubric.

Pure-logic (no real network / DB): the openai_compat path mocks ``httpx.Client``,
the anthropic path mocks ``LLMService._client``, and evaluate_rubric is driven by a
fake LLMService returning a canned JSON judgement. Standalone-runnable:

    PYTHONPATH=<repo> AGENTOPS_TEST_PG_URL=<dsn> \
        .venv/bin/python -m pytest services/tests/test_scoring_llm_dispatch.py
"""
from __future__ import annotations

import time

import pytest

from services.api.config import get_llm_tier_config
from services.runtime.scoring import aggregate, evaluate_rubric, pharma_chat_v1, score_conversation


# ── D1: tier-config resolution ───────────────────────────────────────────────


def test_tier_config_local_default_is_ollama(monkeypatch):
    for t in ("LIGHT", "STANDARD", "HEAVY"):
        monkeypatch.delenv(f"LLM_PROVIDER_{t}", raising=False)
        monkeypatch.delenv(f"LLM_MODEL_{t}", raising=False)
        monkeypatch.delenv(f"LLM_BASE_URL_{t}", raising=False)
    light = get_llm_tier_config("light")
    heavy = get_llm_tier_config("heavy")
    # PROD-SAFE default: every tier is Anthropic Claude (no in-cluster LLM required).
    assert light["provider"] == "anthropic"
    assert light["base_url"] == ""
    assert light["model"] == "claude-haiku-4-5-20251001"
    assert heavy["provider"] == "anthropic"
    # OPT-IN: forcing openai_compat yields the qwen/localhost self-hosted defaults.
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "openai_compat")
    oc = get_llm_tier_config("standard")
    assert oc["provider"] == "openai_compat"
    assert oc["base_url"] == "http://localhost:11434/v1"
    assert oc["model"] == "qwen3:30b-a3b-instruct-2507-q4_K_M"


def test_tier_config_provider_only_override_picks_right_model(monkeypatch):
    # Forcing provider=anthropic with NO model override must yield the Claude id,
    # never a leftover qwen id (the default follows the resolved provider).
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "anthropic")
    monkeypatch.delenv("LLM_MODEL_STANDARD", raising=False)
    cfg = get_llm_tier_config("standard")
    assert cfg["provider"] == "anthropic" and cfg["model"] == "claude-sonnet-4-6"


# ── D1: complete() dispatches by provider ────────────────────────────────────


def _fake_httpx_client_factory(capture: dict, content: str):
    class _Resp:
        def raise_for_status(self):
            return self

        def json(self):
            return {"choices": [{"message": {"content": content}}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 8}}

    class _Client:
        def __init__(self, *a, **k):
            capture["init"] = {"args": a, "kwargs": k}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None):
            capture["url"] = url
            capture["json"] = json
            capture["headers"] = headers
            return _Resp()

    return _Client


def test_complete_dispatches_openai_compat(monkeypatch):
    import httpx

    from services.runtime.ai.llm_service import LLMService

    monkeypatch.setenv("AGENTOS_AI_SYNTHETIC_ONLY", "false")
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_STANDARD", "http://ollama.local:11434/v1")
    monkeypatch.setenv("LLM_MODEL_STANDARD", "qwen-test")
    cap: dict = {}
    monkeypatch.setattr(httpx, "Client", _fake_httpx_client_factory(cap, '{"ok": true}'))

    svc = LLMService(api_key="anthropic-key-must-not-leak")
    resp = svc.complete(feature="evaluate", system_prompt="sys", user_prompt="hi",
                        model_tier="standard", response_format={"type": "json_object"},
                        temperature=0)

    assert resp.text == '{"ok": true}'
    assert resp.model == "qwen-test"
    # OpenAI-style usage mapped to the internal keys.
    assert resp.usage["input_tokens"] == 12 and resp.usage["output_tokens"] == 8
    # naming-ignore: THIRD-PARTY endpoint — the api_paths /v1 strip applies only to
    # this platform's own routes (runtime-ai D-4), so ollama keeps /v1/chat/completions.
    assert cap["url"] == "http://ollama.local:11434/v1/chat/completions"
    # TD-0310: response_format is DROPPED on openai_compat (ollama returns HTTP 501
    # for json_object) even though the caller asked for it; the tolerant parser
    # recovers the JSON from plain text instead.
    assert "response_format" not in cap["json"]
    assert cap["json"]["temperature"] == 0
    assert [m["role"] for m in cap["json"]["messages"]] == ["system", "user"]
    # The Anthropic key MUST NOT be sent to the openai_compat endpoint.
    assert "Authorization" not in cap["headers"]


def test_complete_dispatches_anthropic(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from services.runtime.ai.llm_service import LLMService

    monkeypatch.setenv("AGENTOS_AI_SYNTHETIC_ONLY", "false")
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "anthropic")
    monkeypatch.setenv("LLM_MODEL_STANDARD", "claude-sonnet-4-6")

    # If dispatch wrongly went to httpx, this would blow up (network). It must not.
    def _boom(*a, **k):
        raise AssertionError("anthropic tier must NOT use httpx")

    import httpx
    monkeypatch.setattr(httpx, "Client", _boom)

    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            content=[SimpleNamespace(text="hello from claude")],
            usage=SimpleNamespace(input_tokens=5, output_tokens=3,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0),
        )

    fake_client = MagicMock()
    fake_client.messages.create = fake_create
    svc = LLMService(api_key="k")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)
    monkeypatch.setattr(time, "sleep", lambda _: None)

    resp = svc.complete(feature="evaluate", system_prompt="sys", user_prompt="hi",
                        model_tier="standard")
    assert resp.text == "hello from claude"
    assert resp.model == "claude-sonnet-4-6"
    assert captured["model"] == "claude-sonnet-4-6"


# ── D3: evaluate_rubric parses LLM JSON into the aggregate-feeding shape ──────


class _FakeResp:
    def __init__(self, text):
        self.text = text


class _FakeSvc:
    """Stand-in LLMService that returns a canned judgement — evaluate_rubric only
    needs ``.complete(...) -> obj.text``."""
    def __init__(self, text):
        self._t = text
        self.last = None

    def complete(self, **kwargs):
        self.last = kwargs
        return _FakeResp(self._t)


_SAMPLE = """Here is the judgement:
```json
{"intent":"tu_van_mua",
 "per_step":{"buoc1":{"score":1,"evidence":"chào đúng mẫu"},
             "buoc2":{"score":1.5,"evidence":"báo giá, thiếu tồn kho"},
             "buoc3":{"score":2,"evidence":"ok"},
             "buoc4":{"score":1,"evidence":"thiếu địa chỉ"},
             "xu_ly_tinh_huong":{"score":3,"evidence":"xử lý tốt"}},
 "communication_deduction":0.5, "critical_pct":0, "critical_reason":""}
```
"""


def test_evaluate_rubric_shape_and_feeds_aggregate():
    r = pharma_chat_v1()
    svc = _FakeSvc(_SAMPLE)
    ev = evaluate_rubric("dummy conversation", r, tier="standard", service=svc)

    assert set(ev.keys()) == {"intent", "per_step", "communication_deduction",
                              "critical_pct", "critical_reason"}
    assert set(ev["per_step"].keys()) == set(r.step_ids())
    assert ev["intent"] == "tu_van_mua"
    # The call went out as a JSON-mode, deterministic (temp 0) evaluate call.
    assert svc.last["response_format"] == {"type": "json_object"}
    assert svc.last["temperature"] == 0
    # Prompt is BUILT FROM the rubric (generic): contains step ids + intents.
    up = svc.last["user_prompt"]
    assert "buoc1" in up and "xu_ly_tinh_huong" in up and "tu_van_mua" in up

    res = aggregate(rubric=r, intent=ev["intent"], per_step=ev["per_step"],
                    communication_deduction=ev["communication_deduction"],
                    critical_pct=ev["critical_pct"], critical_reason=ev["critical_reason"])
    assert res.raw_total == 8.5 and res.communication_deduction == -0.5
    assert res.total == 8.0


def test_score_conversation_helper_and_critical_zeroes():
    r = pharma_chat_v1()
    # thin helper: evaluate → aggregate
    res = score_conversation("dummy", r, service=_FakeSvc(_SAMPLE))
    assert res.total == 8.0

    crit = ('{"intent":"tu_van_mua","per_step":{"buoc1":{"score":1},"buoc2":{"score":2},'
            '"buoc3":{"score":2},"buoc4":{"score":2},"xu_ly_tinh_huong":{"score":3}},'
            '"communication_deduction":0,"critical_pct":100,"critical_reason":"không tạo đơn"}')
    res2 = score_conversation("x", r, service=_FakeSvc(crit))
    assert res2.total == 0.0  # điểm liệt 100% → 0


def test_evaluate_rubric_tolerates_plain_json_and_prose():
    r = pharma_chat_v1()
    noisy = ('Sure! {"per_step": {"buoc1": {"score": 0.5, "evidence": "partial"}}, '
             '"communication_deduction": 0, "critical_pct": 0, "critical_reason": ""} done')
    ev = evaluate_rubric("x", r, tier="light", intent="tu_van_mua", service=_FakeSvc(noisy))
    assert ev["intent"] == "tu_van_mua"          # explicit intent wins
    assert ev["per_step"]["buoc1"]["score"] == 0.5
    # missing steps default to 0 (aggregate clamps/handles applicability)
    assert ev["per_step"]["buoc2"]["score"] == 0.0


def test_evaluate_rubric_raises_on_unparseable():
    from services.runtime.scoring import EvaluateParseError
    r = pharma_chat_v1()
    with pytest.raises(EvaluateParseError):
        evaluate_rubric("x", r, service=_FakeSvc("no json here at all"))
