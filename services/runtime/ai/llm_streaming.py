"""Streaming engine behind ``LLMService.complete_stream()`` (T-1.1, AC-1.1/AC-1.4).

Lives in its own module because ``llm_service.py`` already sits past the 500-LOC
guardrail — the public door stays ``LLMService.complete_stream()`` (a thin
delegate), while the stream loop, retry policy and mock generator live here.
Shares the SAME breaker / metrics / audit / cost internals as ``complete()`` so
streamed calls are observed identically to blocking ones.

Provider dispatch mirrors ``complete()``: the resolved tier config
(``config_infra.get_llm_tier_config``) decides anthropic vs ``openai_compat``
(ollama / vLLM), so a deploy swaps providers with no code change. Both halves end
their event sequence with an internal ``_end`` dict carrying ``usage`` / ``text`` /
``stop_reason``, which this module turns into the single public ``final`` event —
that is the one place token usage becomes a USD cost and reaches
``ai_invocations`` (TD-0286: the audit call used to omit ``cost_usd``, so 1 443
streamed ``kb_answer`` turns recorded 4.49 M input tokens at zero cost).

Event contract (sync generator of dicts — caller wraps with ``asyncio.to_thread``
or an executor; tokens go on the HTTP response, NEVER through sse_bus per AC-8.1):

- ``{"type": "text", "text": <delta>}`` — one text delta per SDK ``text`` event.
- ``{"type": "tool_use", "name": <tool>, "partial_json": <delta>, "started": bool}``
  — ``started=True`` once when the model opens a tool_use block, then one event
  per ``input_json`` delta (Context7-verified: anthropic-sdk-python 0.103,
  ``client.messages.stream()`` → MessageStream events ``text`` / ``input_json``
  with ``partial_json``; ``get_final_message()`` for the accumulated message).
- ``{"type": "final", "message": <Message|None>, "mock": bool, "model": str,
  "usage": dict, "latency_ms": float, "cost_usd": float, "text": str,
  "stop_reason": str|None}`` — exactly once, after full consumption; carries the
  audited usage/cost so callers never re-derive them.

Retry applies ONLY before the first streamed event (a retried call after tokens
reached the caller would duplicate visible output) — mid-stream failures are
recorded (breaker + metric + audit) and re-raised as-is.
"""
from __future__ import annotations

import random
import time
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from .llm_openai_compat_stream import END_EVENT
from .llm_concurrency import llm_slot  # TD-0313: bound concurrent blocking LLM calls
from .llm_stream_usage import (
    empty_usage,
    has_tokens,
    merge_delta_usage,
    normalise_usage,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .llm_service import LLMService

# Deterministic chunk size for the mock stream — small enough that the FE
# renders a believable progressive reply, fixed so tests are reproducible.
MOCK_CHUNK_CHARS = 24
MOCK_MODEL_ID = "mock"
# English fallback only — the user-facing mock reply text is the CALLER's
# responsibility (i18n lives at the route layer, AC-1.4 badge included).
_DEFAULT_MOCK_TEXT = "[mock] AI is not enabled - deterministic reply."


def mock_stream(mock_text: str | None, *, feature: str) -> Iterator[dict[str, Any]]:
    """Deterministic chunked stream for ``llm_mock_enabled`` mode — NO API call.

    Same event envelope as the real stream (AC-1.4) with ``mock=True`` on the
    final event so the caller can render the "automatic reply" badge. No
    breaker / audit / metrics: nothing left the process. ``feature`` is kept in
    the signature for parity + future per-feature mock shaping.
    """
    del feature  # parity with the real path; mock output is feature-agnostic
    t0 = time.time()
    text = mock_text if mock_text is not None else _DEFAULT_MOCK_TEXT
    for i in range(0, len(text), MOCK_CHUNK_CHARS):
        yield {"type": "text", "text": text[i : i + MOCK_CHUNK_CHARS]}
    yield {
        "type": "final",
        "message": None,
        "mock": True,
        "model": MOCK_MODEL_ID,
        "usage": {},
        "latency_ms": (time.time() - t0) * 1000,
        "cost_usd": 0.0,
        "text": text,
        "stop_reason": "end_turn",
    }


def _anthropic_events(
    service: "LLMService", *, model: str, system: Any, messages: list[dict[str, Any]],
    tool_kwargs: dict[str, Any], max_tokens: int, temperature: float | None = None,
    tier_cfg: dict | None = None,
) -> Iterator[dict[str, Any]]:
    """Anthropic Messages stream → canonical events, then the ``_end`` sentinel.

    Sampling/effort follow the tier capability (``anthropic_sampling``, #2358); only SDK
    ``text`` events become text deltas, so ``thinking`` / ``signature`` deltas never reach
    the caller.

    Usage is read from ``get_final_message()`` (the SDK folds the cumulative
    ``message_start`` / ``message_delta`` counts into it) and falls back to the
    counts accumulated from the raw events here when the final message carries
    none — a provider/SDK shape change must degrade to "cost still recorded",
    never to "cost silently zero" (TD-0286).
    """
    from .llm_anthropic_tools import anthropic_sampling

    client = service._client()
    delta_usage = empty_usage()
    with client.messages.stream(
        model=model, max_tokens=max_tokens, system=system,
        messages=messages, **tool_kwargs, **anthropic_sampling(tier_cfg or {}, temperature),
    ) as stream:
        current_tool: str | None = None
        for event in stream:
            etype = getattr(event, "type", "")
            if etype == "text":
                yield {"type": "text", "text": event.text}
            elif etype == "content_block_start":
                block = getattr(event, "content_block", None)
                if getattr(block, "type", "") == "tool_use":
                    current_tool = getattr(block, "name", None)
                    yield {
                        "type": "tool_use",
                        "name": current_tool,
                        "partial_json": "",
                        "started": True,
                    }
            elif etype == "input_json":
                yield {
                    "type": "tool_use",
                    "name": current_tool,
                    "partial_json": event.partial_json,
                    "started": False,
                }
            elif etype in ("message_start", "message_delta"):
                # Cumulative totals: message_start carries input/cache counts,
                # message_delta the running output count (Context7).
                holder = getattr(event, "message", None) if etype == "message_start" else event
                merge_delta_usage(delta_usage, getattr(holder, "usage", None))
        final_msg = stream.get_final_message()

    usage = normalise_usage(getattr(final_msg, "usage", None))
    if not has_tokens(usage) and has_tokens(delta_usage):
        usage = delta_usage
    text = "".join(
        getattr(block, "text", "") or ""
        for block in (getattr(final_msg, "content", None) or [])
        if getattr(block, "type", "") == "text"
    )
    yield {
        "type": END_EVENT,
        "message": final_msg,
        "usage": usage,
        "text": text,
        "stop_reason": getattr(final_msg, "stop_reason", None),
    }


def _openai_compat_events(
    *, tier_cfg: dict, system_prompt: str, user_prompt: str,
    history: list[dict[str, Any]] | None, tools: list | None,
    tool_choice: dict[str, str] | None, max_tokens: int, temperature: float | None = None,
) -> Iterator[dict[str, Any]]:
    """OpenAI-compatible (ollama / vLLM) stream → canonical events + ``_end``."""
    from .llm_openai_compat_stream import stream_openai_compat

    yield from stream_openai_compat(
        base_url=tier_cfg.get("base_url", ""), model=tier_cfg["model"],
        api_key=tier_cfg.get("api_key") or None,
        system_prompt=system_prompt, user_prompt=user_prompt, history=history,
        max_tokens=max_tokens, tools=tools, tool_choice=tool_choice,
        temperature=temperature, extra_body=tier_cfg.get("extra_body") or None,
    )


def _anthropic_request(
    *, system_prompt: str, user_prompt: str, cache_static: bool,
    tools: list | None, tool_choice: dict[str, str] | None,
    history: list[dict[str, Any]] | None,
) -> tuple[Any, list[dict[str, Any]], dict[str, Any]]:
    """Build ``(system, messages, tool_kwargs)`` — identical to ``complete()``:
    prompt-caching breakpoint on the static system block and the LAST tool, the
    dynamic user message never cached."""
    system: Any
    if cache_static:
        system = [{"type": "text", "text": system_prompt,
                   "cache_control": {"type": "ephemeral"}}]
    else:
        system = system_prompt

    tool_kwargs: dict[str, Any] = {}
    if tools:
        if cache_static:
            cached_tools = [dict(t) for t in tools]
            cached_tools[-1]["cache_control"] = {"type": "ephemeral"}
            tool_kwargs["tools"] = cached_tools
        else:
            tool_kwargs["tools"] = tools
    if tool_choice:
        tool_kwargs["tool_choice"] = tool_choice

    messages: list[dict[str, Any]] = list(history or [])
    messages.append({"role": "user", "content": user_prompt})
    return system, messages, tool_kwargs


def stream_completion(
    service: "LLMService", *, feature: str, **kwargs: Any
) -> Iterator[dict[str, Any]]:
    """Public streaming door — holds a process-wide LLM concurrency slot (TD-0313)
    for the WHOLE stream, then delegates. Fail-fast guards (dataset gate, breaker)
    live in the impl, so a saturated pool raises ``LLMUnavailableError`` before the
    first event — the SAME degrade path callers already handle for an outage (KB
    answer → ``LLM_UNAVAILABLE`` refusal). The slot is released when the generator
    is exhausted OR the caller stops reading (``GeneratorExit``)."""
    with llm_slot(feature):
        yield from _stream_completion_impl(service, feature=feature, **kwargs)


def _stream_completion_impl(
    service: "LLMService",
    *,
    feature: str,
    system_prompt: str,
    user_prompt: str,
    model_tier: str = "auto",
    tools: list | None = None,
    tool_choice: dict[str, str] | None = None,
    cache_static: bool = True,
    idempotency_key: str | None = None,
    metadata: dict | None = None,
    history: list[dict[str, Any]] | None = None,
    max_tokens: int = 4096,
    temperature: float | None = None,
) -> Iterator[dict[str, Any]]:
    """Real streaming path — mirrors ``LLMService.complete()`` semantics.

    Same dataset gate, breaker, provider+model routing, cache_control placement,
    retry backoff, metrics, cost observation and ``_audit`` as the blocking call;
    the only divergence is WHEN output is surfaced (per-delta) and the
    retry-before-first-token rule documented in the module docstring.
    """
    # Late imports keep module import light and avoid a circular import at load
    # time (llm_service imports this module lazily inside complete_stream()).
    from . import llm_service as svc
    from .dataset_gate import verify_synthetic_dataset
    from .llm_cost import estimate_cost_usd

    gate_tenant = (metadata or {}).get("tenant_id") or None
    verify_synthetic_dataset(metadata, tenant_id=gate_tenant)

    tenant_id = (metadata or {}).get("tenant_id", "__default__")
    # The tier config is the SINGLE place the gateway learns provider+model, so a
    # streamed call follows the SAME routing as a blocking one (before this, the
    # stream always built an anthropic client regardless of the configured tier).
    _tier, tier_cfg = svc._resolve_tier_config(feature, model_tier, tenant_id)
    svc._check_opt_in_route(_tier, model_tier, metadata)  # ADR-0084: before anything is sent
    from .llm_data_class_guard import check_call  # GOV2: personal data ⇒ self-hosted tier
    check_call(_tier, feature)
    model = tier_cfg["model"]
    provider = tier_cfg["provider"]
    svc._check_breaker(tenant_id)

    system, messages, tool_kwargs = _anthropic_request(
        system_prompt=system_prompt, user_prompt=user_prompt,
        cache_static=cache_static, tools=tools, tool_choice=tool_choice,
        history=history,
    )

    t0 = time.time()
    last_exc: Exception | None = None
    emitted = False  # any event already yielded → retry is no longer safe

    for attempt in range(svc._MAX_RETRIES):
        outcome: dict[str, Any] | None = None
        try:
            if provider == svc._LLM_PROVIDER_OPENAI_COMPAT:
                events = _openai_compat_events(
                    tier_cfg=tier_cfg, system_prompt=system_prompt,
                    user_prompt=user_prompt, history=history, tools=tools,
                    tool_choice=tool_choice, max_tokens=max_tokens,
                    temperature=temperature,
                )
            else:
                events = _anthropic_events(
                    service, model=model, system=system, messages=messages,
                    tool_kwargs=tool_kwargs, max_tokens=max_tokens,
                    temperature=temperature, tier_cfg=tier_cfg,
                )
            for event in events:
                if event.get("type") == END_EVENT:
                    outcome = event
                    break
                emitted = True
                yield event
        except Exception as exc:
            last_exc = exc
            if emitted:
                break  # mid-stream failure → no retry (handled below)
            if not svc._is_retryable(exc):
                break
            if attempt < svc._MAX_RETRIES - 1:
                time.sleep(min(2**attempt * 0.5, 4.0) + random.uniform(0, 0.5))
            continue

        # ── Success: same bookkeeping as complete() ──────────────────────────
        latency_ms = (time.time() - t0) * 1000
        outcome = outcome or {}
        usage = outcome.get("usage") or empty_usage()
        svc._record_success(tenant_id)
        svc._bump_metric(feature, model, "ok")
        cost_usd = estimate_cost_usd(model, usage, provider=provider)
        svc._observe_call(feature, tenant_id, model, usage, cost_usd, latency_ms)
        service._audit(
            feature=feature, model=model, model_tier=model_tier,
            usage=usage, latency_ms=int(latency_ms), status="success",
            cost_usd=cost_usd,
            idempotency_key=idempotency_key, metadata=metadata,
        )
        yield {
            "type": "final",
            "message": outcome.get("message"),
            "mock": False,
            "model": model,
            "usage": usage,
            "latency_ms": latency_ms,
            "cost_usd": cost_usd,
            "text": outcome.get("text") or "",
            "stop_reason": outcome.get("stop_reason"),
        }
        return

    # ── Failure: retries exhausted, non-retryable, or mid-stream error ───────
    svc._record_failure(tenant_id)
    svc._bump_metric(feature, model, "error")
    latency_ms = (time.time() - t0) * 1000
    error_code = str(getattr(last_exc, "status_code", type(last_exc).__name__))
    service._audit(
        feature=feature, model=model, model_tier=model_tier,
        usage={}, latency_ms=int(latency_ms),
        status="failure", error_code=error_code, fallback=False,
        idempotency_key=idempotency_key, metadata=metadata,
    )
    if emitted and last_exc is not None:
        # Tokens already reached the caller — surface the REAL error so the
        # route can terminate its SSE stream with event:error (no retry, no
        # LLMUnavailableError wrap that would suggest a clean fallback exists).
        raise last_exc
    raise svc.LLMUnavailableError(
        f"LLM unavailable after {svc._MAX_RETRIES} attempts: {last_exc}"
    ) from last_exc


__all__ = ["mock_stream", "stream_completion", "MOCK_CHUNK_CHARS", "MOCK_MODEL_ID"]
