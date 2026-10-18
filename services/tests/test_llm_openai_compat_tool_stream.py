"""openai_compat STREAMING tool-call bridge (found by the v3-teach-byot E2E).

Why this file exists — the failure it pins (rules §0 invariant 4, fail-loud never
silent-wrong): ``complete_stream()`` on provider ``openai_compat`` used to drop
every streamed tool call. The adapter emitted ``tool_use`` *progress* events but
its terminal sentinel carried ``message=None`` and the raw OpenAI
``finish_reason="tool_calls"``. The agentic loop
(``chat_worker._agentic_turn``) decides whether to run tools with::

    if final.get("stop_reason") != "tool_use" or message is None: break

…so on the self-hosted provider mandated by ADR-0057 that branch was ALWAYS
taken: no tool ever executed, and the turn ended with ``reply == ""``. Measured
through the real ingress before the fix: 5 of 6 "Dạy việc" chat turns returned an
empty assistant bubble, and ``team_proposal`` stayed ``{}`` forever because
``build_team`` could never run.

These tests drive the adapter with a recorded SSE body (no endpoint, no GPU) so
they are deterministic, and each one goes RED if the bridge is reverted.
"""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from services.runtime.ai.llm_openai_compat import (
    anthropic_history_to_openai,
    build_messages,
)
from services.runtime.ai.llm_openai_compat_stream import (
    END_EVENT,
    stream_openai_compat,
)


def _sse(chunks: list[dict[str, Any]]) -> bytes:
    lines = [f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks]
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode()


def _run(monkeypatch: pytest.MonkeyPatch, chunks: list[dict[str, Any]],
         **kwargs: Any) -> list[dict[str, Any]]:
    """Drive the adapter against a recorded body; return every yielded event."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, content=_sse(chunks),
                              headers={"content-type": "text/event-stream"})

    real_client = httpx.Client

    def fake_client(*_a: Any, **kw: Any) -> httpx.Client:
        kw.pop("timeout", None)
        return real_client(transport=httpx.MockTransport(handler), timeout=5.0)

    monkeypatch.setattr(httpx, "Client", fake_client)
    events = list(stream_openai_compat(
        base_url="http://stub/v1", model="gemma-4-26B-A4B-it",
        system_prompt="sys", user_prompt="hi", max_tokens=128, **kwargs,
    ))
    events[-1]["_payload"] = captured.get("payload")
    return events


def _tool_call_chunks() -> list[dict[str, Any]]:
    """A tool call streamed the way vLLM/ollama do: id+name first, args in pieces."""
    return [
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "id": "call_abc",
             "function": {"name": "apply_draft_operations", "arguments": ""}}]}}]},
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "function": {"arguments": '{"summary_vi":'}}]}}]},
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "function": {"arguments": ' "Đặt ngưỡng lệch"}'}}]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}],
         "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
    ]


def test_streamed_tool_call_reaches_the_agentic_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """The exact contract ``_agentic_turn`` reads: stop_reason + tool_use block."""
    end = _run(monkeypatch, _tool_call_chunks())[-1]

    assert end["type"] == END_EVENT
    # 1. anthropic vocabulary, NOT the raw OpenAI "tool_calls".
    assert end["stop_reason"] == "tool_use"
    # 2. a real message object (was None ⇒ loop broke immediately).
    message = end["message"]
    assert message is not None
    blocks = [b for b in message.content if getattr(b, "type", "") == "tool_use"]
    assert len(blocks) == 1
    # 3. arguments re-assembled from the fragments and parsed.
    assert blocks[0].name == "apply_draft_operations"
    assert blocks[0].input == {"summary_vi": "Đặt ngưỡng lệch"}
    assert blocks[0].id == "call_abc"


def test_parallel_tool_calls_are_all_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fragments are addressed by ``index`` — the old state machine kept only the
    first call, so a two-tool round silently lost one."""
    chunks = [
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "id": "c0", "function": {"name": "ask_user", "arguments": "{}"}},
            {"index": 1, "id": "c1", "function": {"name": "build_team", "arguments": ""}},
        ]}}]},
        {"choices": [{"delta": {"tool_calls": [
            {"index": 1, "function": {"arguments": '{"confirm": true}'}}]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ]
    blocks = [b for b in _run(monkeypatch, chunks)[-1]["message"].content
              if getattr(b, "type", "") == "tool_use"]
    assert [(b.name, b.input) for b in blocks] == [
        ("ask_user", {}), ("build_team", {"confirm": True}),
    ]


def test_text_turn_is_unchanged_and_carries_a_text_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plain prose turn keeps streaming deltas and reports ``end_turn``."""
    chunks = [
        {"choices": [{"delta": {"content": "Chào "}}]},
        {"choices": [{"delta": {"content": "anh chị"}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ]
    events = _run(monkeypatch, chunks)
    assert [e["text"] for e in events if e["type"] == "text"] == ["Chào ", "anh chị"]
    end = events[-1]
    assert end["stop_reason"] == "end_turn"
    assert end["text"] == "Chào anh chị"
    assert [b.text for b in end["message"].content if getattr(b, "type", "") == "text"] \
        == ["Chào anh chị"]


def test_empty_turn_observed_on_the_cluster_degrades_loudly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The production symptom: ``finish_reason=tool_calls``, ZERO content blocks.

    Captured in-pod against the real endpoint before the fix::

        attempt 0: text_chars=0 stop_reason='tool_calls' blocks=0

    The turn produced nothing at all. The adapter must NOT report ``tool_use``
    (the caller would break on an empty block list and emit ``reply=""`` — the
    empty assistant bubble users saw); it reports an ordinary finished turn so the
    caller's own empty-reply handling takes over.
    """
    chunks = [{"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}]
    end = _run(monkeypatch, chunks)[-1]

    assert end["stop_reason"] == "end_turn"
    assert end["text"] == ""
    assert end["message"].content == []


def test_unparsable_tool_arguments_are_dropped_not_guessed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Arguments PRESENT but truncated ⇒ drop the call and do not claim tool_use.

    Passing ``{}`` on would run the tool with silently different arguments than
    the model asked for; claiming ``tool_use`` with no block would send the caller
    into its tool branch, break, and return an empty reply. It must degrade loudly.
    """
    chunks = [
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "id": "c0",
             "function": {"name": "build_team", "arguments": '{"confirm": tr'}}]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ]
    end = _run(monkeypatch, chunks)[-1]
    assert end["stop_reason"] == "end_turn"
    assert [b for b in end["message"].content if getattr(b, "type", "") == "tool_use"] == []


def test_tool_call_without_arguments_is_kept_for_the_tool_layer_to_judge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No-argument call ⇒ KEEP with ``{}``.

    A no-arg call is legal, and when the tool does require arguments its own
    schema check rejects it loudly — validation belongs to the tool layer, not the
    transport. (TD-0350's whitespace-runaway shape lands here.)
    """
    chunks = [
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "id": "c0",
             "function": {"name": "build_team", "arguments": "   "}}]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ]
    end = _run(monkeypatch, chunks)[-1]
    assert end["stop_reason"] == "tool_use"
    blocks = [b for b in end["message"].content if getattr(b, "type", "") == "tool_use"]
    assert [(b.name, b.input) for b in blocks] == [("build_team", {})]


def test_tool_transcript_is_translated_to_openai_messages() -> None:
    """Round ≥2 of the loop: anthropic tool turns must become OpenAI messages.

    Sent verbatim (the old behaviour) an OpenAI-compatible endpoint sees an
    assistant message with no ``tool_calls`` and a user message full of unknown
    blocks — the model never sees its own tool round.
    """
    history = [
        {"role": "user", "content": "đổi ngưỡng"},
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "call_1", "name": "apply_draft_operations",
             "input": {"summary_vi": "x"}},
        ]},
    ]
    tool_results = [
        {"type": "tool_result", "tool_use_id": "call_1", "content": '{"ok": true}'},
    ]
    messages = build_messages("sys", tool_results, history)

    assert messages[0] == {"role": "system", "content": "sys"}
    assert messages[1] == {"role": "user", "content": "đổi ngưỡng"}
    assistant = messages[2]
    assert assistant["role"] == "assistant"
    assert assistant["content"] is None          # tool-only turn
    assert assistant["tool_calls"] == [{
        "id": "call_1", "type": "function",
        "function": {"name": "apply_draft_operations",
                     "arguments": '{"summary_vi": "x"}'},
    }]
    # The results become role="tool" messages keyed by tool_call_id.
    assert messages[3] == {
        "role": "tool", "tool_call_id": "call_1", "content": '{"ok": true}',
    }


def test_plain_history_passes_through_untouched() -> None:
    """The non-tool path must be byte-identical (no behaviour change for chat)."""
    history = [
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
    ]
    assert anthropic_history_to_openai(history) == history
    assert build_messages("sys", "q", history) == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
        {"role": "user", "content": "q"},
    ]
