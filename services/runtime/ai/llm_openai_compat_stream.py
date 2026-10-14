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
from typing import Any

import httpx

from .llm_openai_compat import (
    DEFAULT_TIMEOUT,
    anthropic_tool_choice_to_openai,
    anthropic_tools_to_openai,
    build_messages,
)
from .llm_stream_usage import empty_usage, usage_from_openai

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
            payload["tool_choice"] = anthropic_tool_choice_to_openai(tool_choice)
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


class _ToolState:
    """Tracks whether the ``tool_use`` open event has been emitted for a call."""

    def __init__(self) -> None:
        self.name: str | None = None
        self.started = False


def _tool_events(delta: dict[str, Any], state: _ToolState) -> Iterator[dict[str, Any]]:
    """Map OpenAI ``delta.tool_calls`` fragments onto canonical tool_use events."""
    for call in delta.get("tool_calls") or []:
        if not isinstance(call, dict):
            continue
        fn = call.get("function") or {}
        name = fn.get("name")
        if name and not state.started:
            state.name = str(name)
            state.started = True
            yield {"type": "tool_use", "name": state.name,
                   "partial_json": "", "started": True}
        args = fn.get("arguments")
        if args:
            yield {"type": "tool_use", "name": state.name,
                   "partial_json": str(args), "started": False}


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
    tool_state = _ToolState()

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
                        text_parts.append(str(content))
                        yield {"type": "text", "text": str(content)}
                    yield from _tool_events(delta, tool_state)

    yield {
        "type": END_EVENT,
        "usage": usage,
        "text": "".join(text_parts),
        "stop_reason": stop_reason,
    }


__all__ = ["END_EVENT", "stream_openai_compat"]
