"""Vision budget on the wire (spec ocr-core-quality R-2, §Design "Hợp đồng ở biên").

Each test is red when its piece is reverted:
  * an image request on openai_compat carries ``mm_processor_kwargs.max_soft_tokens`` =
    the call's ``image_tokens``, keeping the other ``mm_processor_kwargs`` keys an
    operator set in ``LLM_EXTRA_BODY_<TIER>``;
  * no image part on the wire (none given, or dropped by the fetch guard) ⇒ no key;
  * ``image_tokens=None`` ⇒ the body is byte-for-byte what it was before R-2;
  * through ``LLMService``: ``complete`` and ``complete_with_tool`` (incl. its recovery
    retry) send it; an anthropic tier sends no such key.
"""
from __future__ import annotations

import base64
import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services.runtime.ai import llm_openai_compat as oai
from services.runtime.ai import llm_service as mod

#: The smallest thing the shared image guard decodes as a PNG (magic bytes + padding).
_PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 32).decode()
_SYNTH = {"dataset_kind": "synthetic"}


def _ok_body(content: str = "ok", tool_args: str | None = None) -> dict:
    msg: dict = {"content": content}
    if tool_args is not None:
        msg["tool_calls"] = [{"function": {"name": "t", "arguments": tool_args}}]
    return {"choices": [{"message": msg, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


@pytest.fixture
def wire(monkeypatch):
    """Fake ``httpx.Client`` for the chat POST: records every JSON body, answers in turn."""
    sent: list[dict] = []
    answers: list[dict] = []

    class _Resp:
        def __init__(self, body: dict) -> None:
            self._body = body

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._body

    class _Client:
        def __init__(self, *a, **k) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a) -> bool:
            return False

        def post(self, url, json=None, headers=None):  # noqa: A002 — httpx's own name
            sent.append(json)
            return _Resp(answers.pop(0) if answers else _ok_body())

    monkeypatch.setattr(oai.httpx, "Client", _Client)
    return SimpleNamespace(sent=sent, answers=answers)


def _invoke(**kw):
    base = dict(base_url="http://vllm.test/v1", model="m", system_prompt="s", user_prompt="u")
    return oai.invoke_openai_compat(**{**base, **kw})


# ── adapter ─────────────────────────────────────────────────────────────────

def test_image_call_carries_the_budget_and_keeps_operator_keys(wire):
    _invoke(images=[_PNG], image_tokens=560,
            extra_body={"mm_processor_kwargs": {"do_pan_and_scan": True, "max_soft_tokens": 70},
                        "reasoning_effort": "none"})
    body = wire.sent[0]
    assert body["mm_processor_kwargs"] == {"do_pan_and_scan": True, "max_soft_tokens": 560}
    assert body["reasoning_effort"] == "none"


def test_image_call_without_extra_body_gets_only_the_budget(wire):
    _invoke(images=[_PNG], image_tokens=1120)
    assert wire.sent[0]["mm_processor_kwargs"] == {"max_soft_tokens": 1120}


def test_text_call_never_gets_the_key(wire):
    _invoke(image_tokens=560)
    assert "mm_processor_kwargs" not in wire.sent[0]


def test_image_dropped_by_the_guard_sends_no_key(wire, monkeypatch):
    from services.runtime.ai import image_fetch

    monkeypatch.setattr(image_fetch, "fetch_image_as_data_uri", lambda url: None)
    _invoke(images=["https://img.test/a.png"], image_mode="inline", image_tokens=560)
    body = wire.sent[0]
    assert isinstance(body["messages"][-1]["content"], str)  # fell back to the text path
    assert "mm_processor_kwargs" not in body


def test_none_leaves_the_body_unchanged(wire):
    extra = {"mm_processor_kwargs": {"do_pan_and_scan": True}}
    _invoke(images=[_PNG], extra_body=extra)
    _invoke(images=[_PNG], extra_body=extra, image_tokens=None)
    assert wire.sent[0] == wire.sent[1]
    assert wire.sent[0]["mm_processor_kwargs"] == {"do_pan_and_scan": True}


@pytest.mark.parametrize("bad", [0, -280, True, "280", 280.0])
def test_a_bad_budget_fails_loud(wire, bad):
    with pytest.raises(ValueError, match="image_tokens"):
        _invoke(images=[_PNG], image_tokens=bad)
    assert wire.sent == []


def test_a_non_object_operator_value_fails_loud(wire):
    with pytest.raises(ValueError, match="mm_processor_kwargs"):
        _invoke(images=[_PNG], image_tokens=280, extra_body={"mm_processor_kwargs": [1]})


# ── through the gateway ─────────────────────────────────────────────────────

def _gateway(monkeypatch, provider: str) -> mod.LLMService:
    cfg = {"model": "m", "provider": provider, "base_url": "http://vllm.test/v1",
           "extra_body": {"mm_processor_kwargs": {"do_pan_and_scan": True}}}
    monkeypatch.setattr(mod, "_resolve_tier_config", lambda *a, **k: ("vision", dict(cfg)))
    monkeypatch.setattr(mod, "_check_opt_in_route", lambda *a, **k: None)
    monkeypatch.setattr(mod, "llm_slot", lambda *_: nullcontext())
    monkeypatch.setattr(mod.LLMService, "_audit", lambda self, **k: None)
    return mod.LLMService(api_key="test-key")


def test_complete_sends_the_budget_on_openai_compat(wire, monkeypatch):
    svc = _gateway(monkeypatch, mod._LLM_PROVIDER_OPENAI_COMPAT)
    svc.complete(feature="evaluate", system_prompt="s", user_prompt="u", model_tier="vision",
                 images=[_PNG], image_tokens=560, metadata=_SYNTH)
    svc.complete(feature="evaluate", system_prompt="s", user_prompt="u", model_tier="vision",
                 images=[_PNG], metadata=_SYNTH)
    assert wire.sent[0]["mm_processor_kwargs"] == {"do_pan_and_scan": True, "max_soft_tokens": 560}
    assert wire.sent[1]["mm_processor_kwargs"] == {"do_pan_and_scan": True}  # None ⇒ as before


def test_complete_with_tool_keeps_the_budget_on_its_recovery_retry(wire, monkeypatch):
    svc = _gateway(monkeypatch, mod._LLM_PROVIDER_OPENAI_COMPAT)
    wire.answers.extend([_ok_body(content=""), _ok_body(content='{"a": "x"}')])
    tool = {"name": "t", "description": "d",
            "input_schema": {"type": "object", "properties": {"a": {"type": "string"}}}}
    resp = svc.complete_with_tool(feature="evaluate", system_prompt="s", user_prompt="u",
                                  tools=[tool], model_tier="vision", images=[_PNG],
                                  image_tokens=1120, metadata=_SYNTH)
    assert resp.tool_input == {"a": "x"}
    assert len(wire.sent) == 2  # first call + the TD-0310 retry
    assert [b["mm_processor_kwargs"]["max_soft_tokens"] for b in wire.sent] == [1120, 1120]


def test_anthropic_tier_sends_no_budget_key(monkeypatch):
    svc = _gateway(monkeypatch, "anthropic")
    seen: list[dict] = []

    def _create(**kwargs):
        seen.append(kwargs)
        return SimpleNamespace(content=[SimpleNamespace(text="ok")], model="m",
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1,
                                                     cache_read_input_tokens=0,
                                                     cache_creation_input_tokens=0))

    client = MagicMock()
    client.messages.create = _create
    monkeypatch.setattr(svc, "_client", lambda: client)
    svc.complete(feature="evaluate", system_prompt="s", user_prompt="u", model_tier="vision",
                 images=[_PNG], image_tokens=560, metadata=_SYNTH)
    wire_text = json.dumps(seen[0], default=str)
    assert "mm_processor_kwargs" not in wire_text and "max_soft_tokens" not in wire_text
    assert "image_tokens" not in seen[0]
