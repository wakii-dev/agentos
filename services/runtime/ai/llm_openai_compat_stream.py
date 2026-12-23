"""Streaming for the OpenAI-compatible provider (ollama / vLLM) — TD-0286.

Companion of :mod:`llm_openai_compat` (the blocking call) and the provider half of
:mod:`llm_streaming`: ``LLMService.complete_stream()`` dispatches here when the
resolved tier's provider is ``openai_compat``, exactly as ``complete()`` dispatches
to ``invoke_openai_compat``. Before this module the streaming path ALWAYS built an
anthropic client, so a deploy that pointed the standard tier at ollama/vLLM (which
the worker chart does by default) would stream against the wrong API with a model
id the endpoint does not know — a silent-wrong boundary.

Wire contract (Context7-verified 2026-10-09, ollama ``docs/api/openai-compatibility.mdx``
+ ``openai/openai.go``):

* ``POST {base_url}/chat/completions`` with ``stream: true`` returns SSE lines
  ``data: {chunk}``, terminated by ``data: [DONE]``.
* ``stream_options: {"include_usage": true}`` is REQUIRED to get token counts:
  without it a streamed response carries no ``usage`` at all (the field is only
  attached to the final chunk, "where ``done`` is true"). That missing usage is
  half of TD-0286 — no tokens means no cost, for every streamed call.
* Each chunk: ``choices[0].delta.{content, tool_calls[].function.{name,arguments}}``
  and, on the last one, ``usage.{prompt_tokens, completion_tokens,
  prompt_tokens_details.cached_tokens}``.
* httpx 0.28.x sync streaming: ``with client.stream("POST", url, json=…) as resp:``
  → ``resp.read()`` before ``raise_for_status()`` on an error body, then
  ``resp.iter_lines()``.

Event contract — the SAME ``text`` / ``tool_use`` dicts the anthropic path yields,
plus ONE terminal :data:`END_EVENT` (``{"type": "_end", …}``) carrying the
accumulated usage/text/stop_reason. ``llm_streaming`` consumes that sentinel and
turns it into the public ``final`` event (adding model, cost and latency), so the
caller-visible envelope is provider-agnostic.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx

from .llm_openai_compat import (
    DEFAULT_TIMEOUT,
    anthropic_tool_choice_to_openai,
    anthropic_tools_to_openai,
    build_messages,
)
from .llm_stream_usage import empty_usage, usage_from_openai
from .llm_thinking_markers import ThinkingMarkerFilter

logger = logging.getLogger(__name__)

#: Internal sentinel event type (never reaches a ``complete_stream`` caller).
END_EVENT = "_end"

_SSE_DATA_PREFIX = "data:"
_SSE_DONE = "[DONE]"


def _build_payload(
    *, model: str, system_prompt: str, user_prompt: str,
    history: list[dict[str, Any]] | None, max_tokens: int,
    tools: list[dict] | None, tool_choice: Any, temperature: float | None,
    extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        # Endpoint-specific fields FIRST so the gateway-owned keys below always win
        # (config already rejects a clash; this is the defence in depth).
        **(extra_body or {}),
        "model": model,
        "messages": build_messages(system_prompt, user_prompt, history),
        "max_tokens": max_tokens,
        "stream": True,
        # Without this the streamed response carries NO usage → no cost (TD-0286).
        "stream_options": {"include_usage": True},
    }
    if temperature is not None:
        payload["temperature"] = temperature
    oai_tools = anthropic_tools_to_openai(tools)
    if oai_tools:
        payload["tools"] = oai_tools
        if tool_choice:
            payload["tool_choice"] = anthropic_tool_choice_to_openai(tool_choice, oai_tools)
    return payload


def _iter_chunks(resp: httpx.Response) -> Iterator[dict[str, Any]]:
    """Decode the SSE body into chunk dicts, skipping keep-alives and ``[DONE]``."""
    for line in resp.iter_lines():
        raw = (line or "").strip()
        if not raw or not raw.startswith(_SSE_DATA_PREFIX):
            continue
        data = raw[len(_SSE_DATA_PREFIX):].strip()
        if not data or data == _SSE_DONE:
            continue
        try:
            chunk = json.loads(data)
        except (json.JSONDecodeError, ValueError):
            # One malformed frame must not abort a stream that is otherwise fine;
            # the terminal usage frame is what matters for cost.
            logger.warning("openai_compat stream: skipping malformed SSE frame")
            continue
        if isinstance(chunk, dict):
            yield chunk


#: OpenAI ``finish_reason`` → the anthropic ``stop_reason`` vocabulary the gateway
#: and every caller already branch on (``chat_worker._agentic_turn`` tests for
#: ``"tool_use"``). Passing ``"tool_calls"`` through raw made that test ALWAYS
#: false on this provider, so no streamed tool call ever executed.
_FINISH_REASON_TO_STOP_REASON = {
    "tool_calls": "tool_use",
    "stop": "end_turn",
    "length": "max_tokens",
    "content_filter": "refusal",
    "function_call": "tool_use",
}


@dataclass(frozen=True)
class CompatTextBlock:
    """Anthropic-shaped ``text`` content block (duck-typed, not the SDK type)."""

    text: str
    type: str = "text"


@dataclass(frozen=True)
class CompatToolUseBlock:
    """Anthropic-shaped ``tool_use`` content block.

    Field names match what the agentic loop reads off an anthropic block
    (``.type`` / ``.id`` / ``.name`` / ``.input``), so one loop drives both
    providers without a provider branch.
    """

    id: str
    name: str
    input: dict[str, Any]
    type: str = "tool_use"


@dataclass(frozen=True)
class CompatMessage:
    """Anthropic-shaped final message assembled from the OpenAI delta stream."""

    content: list[Any]
    stop_reason: str | None
    role: str = "assistant"


class _ToolAccumulator:
    """Re-assembles ``delta.tool_calls`` fragments into whole tool calls.

    OpenAI streams a tool call as fragments addressed by ``index``: the first
    carries ``id`` + ``function.name``, later ones append ``function.arguments``
    JSON text. Several calls can interleave, so fragments are keyed by index —
    the previous single-call state machine dropped every call after the first and
    kept none of them past the stream.
    """

    def __init__(self) -> None:
        self._calls: dict[int, dict[str, Any]] = {}
        self._order: list[int] = []

    def feed(self, delta: dict[str, Any]) -> Iterator[dict[str, Any]]:
        """Absorb one delta; yield the canonical ``tool_use`` progress events."""
        for raw in delta.get("tool_calls") or []:
            if not isinstance(raw, dict):
                continue
            raw_index = raw.get("index")
            if isinstance(raw_index, int):
                index = raw_index
            elif self._order:
                # ollama omits `index` entirely and streams ONE call: later
                # argument fragments belong to the call already open, never a new
                # one (starting a new call here lost the name → empty tool input).
                index = self._order[-1]
            else:
                index = 0
            call = self._calls.get(index)
            if call is None:
                call = {"id": "", "name": "", "args": []}
                self._calls[index] = call
                self._order.append(index)
            if raw.get("id"):
                call["id"] = str(raw["id"])
            fn = raw.get("function") or {}
            name = fn.get("name")
            if name and not call["name"]:
                call["name"] = str(name)
                yield {"type": "tool_use", "name": call["name"],
                       "partial_json": "", "started": True}
            args = fn.get("arguments")
            if args:
                call["args"].append(str(args))
                yield {"type": "tool_use", "name": call["name"],
                       "partial_json": str(args), "started": False}

    def blocks(self) -> list[CompatToolUseBlock]:
        """Finished calls as canonical blocks.

        Argument handling is deliberately split:

        * **absent / whitespace-only** arguments → the call is KEPT with ``{}``.
          A no-argument call is legal, and when the tool DOES require arguments
          its own schema check rejects it loudly — validation belongs to the tool
          layer, not to the transport (TD-0350's whitespace runaway lands here).
        * **present but unparsable** arguments (a truncated object) → the call is
          DROPPED with a warning. Passing ``{}`` on would run the tool with
          silently different arguments than the model asked for.
        """
        out: list[CompatToolUseBlock] = []
        for index in self._order:
            call = self._calls[index]
            if not call["name"]:
                continue
            raw_args = "".join(call["args"]).strip()
            parsed: Any = {}
            if raw_args:
                try:
                    parsed = json.loads(raw_args)
                except (json.JSONDecodeError, ValueError):
                    # Lenient second pass: the shared repo parser tolerates fenced
                    # or prose-wrapped JSON (DRY with llm_structured_fallback).
                    from .llm_structured_fallback import extract_json_object

                    parsed = extract_json_object(raw_args)
                if not isinstance(parsed, dict):
                    logger.warning(
                        "openai_compat stream: dropping tool call %r — arguments are "
                        "not a JSON object (%d chars)", call["name"], len(raw_args),
                    )
                    continue
            out.append(CompatToolUseBlock(
                id=call["id"] or f"call_{index}", name=call["name"], input=parsed,
            ))
        return out


def stream_openai_compat(
    *,
    base_url: str,
    model: str,
    api_key: str | None = None,
    system_prompt: str,
    user_prompt: str,
    history: list[dict[str, Any]] | None = None,
    max_tokens: int = 4096,
    tools: list[dict] | None = None,
    tool_choice: Any = None,
    temperature: float | None = None,
    timeout: httpx.Timeout | float | None = None,
    extra_body: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    """Stream an OpenAI-compatible completion; yields deltas then :data:`END_EVENT`.

    Raises ``httpx.HTTPStatusError`` on a non-2xx response (its
    ``.response.status_code`` drives the gateway's retry classification, same as the
    blocking call) and ``httpx.RequestError`` on a transport failure.
    """
    if not base_url:
        raise ValueError("openai_compat provider requires a base_url")
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = _build_payload(
        model=model, system_prompt=system_prompt, user_prompt=user_prompt,
        history=history, max_tokens=max_tokens, tools=tools,
        tool_choice=tool_choice, temperature=temperature, extra_body=extra_body,
    )

    usage = empty_usage()
    text_parts: list[str] = []
    stop_reason: str | None = None
    tools_acc = _ToolAccumulator()
    # AD-6: a reasoning model can leak its channel control tokens into the visible
    # deltas, and a marker can be SPLIT across two SSE chunks — so filtering runs
    # through one stateful filter for the whole stream (the gateway's single place;
    # the blocking call uses the same module).
    markers = ThinkingMarkerFilter(path="stream")

    with httpx.Client(timeout=timeout or DEFAULT_TIMEOUT) as client:
        with client.stream("POST", url, json=payload, headers=headers) as resp:
            if resp.status_code >= 400:
                # The body is needed for a useful message; httpx requires an
                # explicit read on a streaming response before touching .text.
                resp.read()
            resp.raise_for_status()
            for chunk in _iter_chunks(resp):
                chunk_usage = chunk.get("usage")
                if isinstance(chunk_usage, dict):
                    usage = usage_from_openai(chunk_usage)
                for choice in chunk.get("choices") or []:
                    if not isinstance(choice, dict):
                        continue
                    if choice.get("finish_reason"):
                        stop_reason = str(choice["finish_reason"])
                    delta = choice.get("delta")
                    if not isinstance(delta, dict):
                        continue
                    content = delta.get("content")
                    if content:
                        emit = markers.feed(str(content))
                        if emit:
                            text_parts.append(emit)
                            yield {"type": "text", "text": emit}
                    yield from tools_acc.feed(delta)

    tail = markers.flush()
    if tail:
        text_parts.append(tail)
        yield {"type": "text", "text": tail}
    text = "".join(text_parts)
    tool_blocks = tools_acc.blocks()
    canonical_stop = _FINISH_REASON_TO_STOP_REASON.get(
        stop_reason or "", stop_reason,
    )
    if tool_blocks:
        # A recovered tool call is authoritative: some endpoints label the chunk
        # "stop" even while emitting tool_calls, and the agentic loop must still run.
        canonical_stop = "tool_use"
    elif canonical_stop == "tool_use":
        # The endpoint announced a tool call but nothing usable arrived (the
        # openai_compat empty-turn failure mode, TD-0310/TD-0350). Say so loudly
        # and do NOT claim tool_use — otherwise the caller breaks its loop on an
        # empty block list and silently returns an empty answer.
        logger.warning(
            "openai_compat stream: finish_reason=%r but no usable tool call was "
            "recovered (text=%d chars) — reporting an unproductive turn",
            stop_reason, len(text),
        )
        canonical_stop = "end_turn"

    blocks: list[Any] = []
    if text:
        blocks.append(CompatTextBlock(text=text))
    blocks.extend(tool_blocks)

    yield {
        "type": END_EVENT,
        "usage": usage,
        "text": text,
        "stop_reason": canonical_stop,
        # The provider-agnostic final message the agentic loop reads (.content /
        # .stop_reason). Before this the openai_compat path carried message=None,
        # so EVERY streamed tool call was dropped on the floor.
        "message": CompatMessage(content=blocks, stop_reason=canonical_stop),
    }


__all__ = [
    "END_EVENT",
    "CompatMessage",
    "CompatTextBlock",
    "CompatToolUseBlock",
    "stream_openai_compat",
]
