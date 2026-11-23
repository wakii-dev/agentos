"""#2358: an anthropic tier declares its sampling/effort capability by config —
``LLM_SAMPLING_<TIER>=none`` drops the caller's ``temperature`` (Claude 5.5 answers it with
HTTP 400 "temperature is deprecated"), ``LLM_EFFORT_<TIER>`` sends ``output_config.effort``.
A tier without the knobs is sent exactly today's request. Same on the blocking path
(``_invoke_anthropic``) and the stream (``_anthropic_events``); thinking deltas never reach
the caller. No network: the SDK client is a stub that records the request kwargs; each test
is red when its piece is reverted.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services.api.config_llm import LLMTierNotConfiguredError, get_llm_tier_config
from services.runtime.ai.llm_service import LLMService, _breaker_lock, _breakers

HAIKU55 = "claude-haiku-5-5"
TOOL = {"name": "submit", "input_schema": {"type": "object"}}
FORCED = {"type": "tool", "name": "submit"}


def _usage() -> SimpleNamespace:
    return SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                           cache_creation_input_tokens=0)


def _msg(*blocks: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(content=list(blocks), model=HAIKU55, usage=_usage(),
                           stop_reason="end_turn")


def _thinking() -> SimpleNamespace:  # the SDK ThinkingBlock shape: no ``text`` attribute
    return SimpleNamespace(type="thinking", thinking="để em xem…", signature="sig")


def _text(t: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=t)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "anthropic")
    monkeypatch.setenv("LLM_MODEL_STANDARD", HAIKU55)
    monkeypatch.delenv("LLM_MOCK", raising=False)
    for knob in ("SAMPLING", "EFFORT", "TOOL_CHOICE"):
        monkeypatch.delenv(f"LLM_{knob}_STANDARD", raising=False)
    with _breaker_lock:
        _breakers.clear()
    yield
    with _breaker_lock:
        _breakers.clear()


def _blocking(monkeypatch, *replies: SimpleNamespace) -> tuple[LLMService, list[dict]]:
    sent: list[dict] = []
    queue = list(replies)

    def _create(**kw):
        sent.append(kw)
        return queue.pop(0)

    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client",
                        lambda: SimpleNamespace(messages=SimpleNamespace(create=_create)))
    monkeypatch.setattr(svc, "_audit", lambda **kw: None)
    return svc, sent


def _complete(svc: LLMService, **kw):
    return svc.complete(feature="kb_answer", system_prompt="sys", user_prompt="hi",
                        model_tier="standard", cache_static=False, temperature=0.0, **kw)


# ── config: a declared capability, fail-loud on anything else ───────────────────

def test_knobs_default_to_todays_request(monkeypatch):
    cfg = get_llm_tier_config("standard")
    assert (cfg["sampling"], cfg["effort"], cfg["tool_choice"]) == ("default", "", "forced")
    monkeypatch.setenv("LLM_SAMPLING_STANDARD", "None")
    monkeypatch.setenv("LLM_EFFORT_STANDARD", " LOW ")
    cfg = get_llm_tier_config("standard")
    assert (cfg["sampling"], cfg["effort"]) == ("none", "low")


@pytest.mark.parametrize("knob,value", [("SAMPLING", "off"), ("SAMPLING", "zero"),
                                        ("EFFORT", "minimal"), ("EFFORT", "1")])
def test_a_wrong_value_fails_loud(monkeypatch, knob, value):
    monkeypatch.setenv(f"LLM_{knob}_STANDARD", value)
    with pytest.raises(ValueError, match=f"LLM_{knob}_STANDARD"):
        get_llm_tier_config("standard")


@pytest.mark.parametrize("knob,value", [("SAMPLING", "none"), ("EFFORT", "high")])
def test_a_knob_on_a_non_anthropic_tier_fails_loud(monkeypatch, knob, value):
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "openai_compat")
    monkeypatch.setenv(f"LLM_{knob}_STANDARD", value)
    with pytest.raises(ValueError, match="anthropic-only"):
        get_llm_tier_config("standard")


def test_explicit_faq_tier_reads_the_knobs(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_FAQ", "anthropic")
    monkeypatch.setenv("LLM_MODEL_FAQ", HAIKU55)
    monkeypatch.setenv("LLM_SAMPLING_FAQ", "none")
    monkeypatch.setenv("LLM_EFFORT_FAQ", "max")
    cfg = get_llm_tier_config("faq")
    assert (cfg["sampling"], cfg["effort"]) == ("none", "max")
    monkeypatch.setenv("LLM_EFFORT_FAQ", "turbo")
    with pytest.raises(LLMTierNotConfiguredError):
        get_llm_tier_config("faq")


# ── blocking request shape ──────────────────────────────────────────────────────

def test_tier_without_knobs_request_is_unchanged(monkeypatch):
    svc, sent = _blocking(monkeypatch, _msg(_text("ok")))
    _complete(svc)
    (kw,) = sent
    assert kw == {"model": HAIKU55, "max_tokens": 4096, "system": "sys",
                  "messages": [{"role": "user", "content": "hi"}], "temperature": 0.0}


def test_sampling_none_drops_temperature(monkeypatch):
    monkeypatch.setenv("LLM_SAMPLING_STANDARD", "none")
    svc, sent = _blocking(monkeypatch, _msg(_text("ok")))
    _complete(svc)
    assert "temperature" not in sent[0]
    assert "output_config" not in sent[0]


@pytest.mark.parametrize("effort", ["low", "medium", "high", "xhigh", "max"])
def test_effort_is_sent_as_output_config(monkeypatch, effort):
    monkeypatch.setenv("LLM_EFFORT_STANDARD", effort)
    svc, sent = _blocking(monkeypatch, _msg(_text("ok")))
    _complete(svc)
    assert sent[0]["output_config"] == {"effort": effort}
    assert sent[0]["temperature"] == 0.0  # sampling untouched unless its own knob says so


def test_text_after_thinking_is_read_with_the_knobs(monkeypatch):
    monkeypatch.setenv("LLM_SAMPLING_STANDARD", "none")
    monkeypatch.setenv("LLM_EFFORT_STANDARD", "low")
    svc, _ = _blocking(monkeypatch, _msg(_thinking(), _text("xin "), _text("chào")))
    assert _complete(svc).text == "xin chào"


def test_tool_recovery_retry_keeps_the_tier_capability(monkeypatch):
    """The auto-tool recovery retry goes through the same gateway door, so it drops
    ``temperature`` too (a retry that 400s would turn every miss into a hard error)."""
    monkeypatch.setenv("LLM_SAMPLING_STANDARD", "none")
    monkeypatch.setenv("LLM_EFFORT_STANDARD", "low")
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    svc, sent = _blocking(monkeypatch, _msg(_thinking(), _text("sau nhé")),
                          _msg(_text('{"ok": 1}')))
    resp = svc.complete_with_tool(feature="explain", system_prompt="sys", user_prompt="hi",
                                  tools=[TOOL], tool_choice=FORCED, model_tier="standard",
                                  cache_static=False, temperature=0.0)
    assert resp.tool_input == {"ok": 1}
    assert len(sent) == 2
    for kw in sent:
        assert "temperature" not in kw
        assert kw["output_config"] == {"effort": "low"}


# ── stream request shape ────────────────────────────────────────────────────────

class _FakeStreamCM:
    def __init__(self, events, final):
        self._events, self._final = events, final

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._events)

    def get_final_message(self):
        return self._final


def _stream(monkeypatch) -> tuple[list[dict], list[dict]]:
    sent: list[dict] = []
    # MessageStream events of a thinking-on model: a thinking block (thinking + signature
    # deltas) before the text block (anthropic SDK 0.125 ``lib/streaming/_messages.py``).
    events = [
        SimpleNamespace(type="content_block_start",
                        content_block=SimpleNamespace(type="thinking")),
        SimpleNamespace(type="thinking", thinking="để em xem…", snapshot="để em xem…"),
        SimpleNamespace(type="signature", signature="sig"),
        SimpleNamespace(type="content_block_start", content_block=SimpleNamespace(type="text")),
        SimpleNamespace(type="text", text="xin ", snapshot="xin "),
        SimpleNamespace(type="text", text="chào", snapshot="xin chào"),
    ]
    final = _msg(_thinking(), _text("xin chào"))

    def _open(**kw):
        sent.append(kw)
        return _FakeStreamCM(events, final)

    client = MagicMock()
    client.messages.stream = _open
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: client)
    monkeypatch.setattr(svc, "_audit", lambda **kw: None)
    out = list(svc.complete_stream(feature="kb_answer", system_prompt="sys", user_prompt="hi",
                                   model_tier="standard", cache_static=False, temperature=0.0,
                                   mock=False))
    return sent, out


def test_stream_without_knobs_sends_temperature(monkeypatch):
    sent, _ = _stream(monkeypatch)
    assert sent[0]["temperature"] == 0.0
    assert "output_config" not in sent[0]


def test_stream_follows_the_tier_capability_and_skips_thinking(monkeypatch):
    monkeypatch.setenv("LLM_SAMPLING_STANDARD", "none")
    monkeypatch.setenv("LLM_EFFORT_STANDARD", "low")
    sent, out = _stream(monkeypatch)
    assert "temperature" not in sent[0]
    assert sent[0]["output_config"] == {"effort": "low"}
    deltas = [e["text"] for e in out if e["type"] == "text"]
    assert deltas == ["xin ", "chào"]
    assert out[-1]["type"] == "final" and out[-1]["text"] == "xin chào"
    assert not [e for e in out if e["type"] == "tool_use"]
