"""Token-usage normalisation for the LLM gateway (TD-0286).

Why this exists: ``ai_invocations.cost_usd`` was 0 for every STREAMED call
(1 443 ``kb_answer`` rows with 4.49 M input tokens recorded but zero cost), so
AgentOps cost attribution silently under-reported the whole T2 answer path. The
root cause was an omitted ``cost_usd`` kwarg in the stream's audit call, but the
usage extraction itself was also fragile: the anthropic ``Usage`` /
``MessageDeltaUsage`` cache fields are ``Optional[int]`` (Context7-verified,
anthropic-sdk-python 0.103 ``types/usage.py`` + ``types/message_delta_usage.py``),
so a ``None`` flowed straight into ``estimate_cost_usd``'s arithmetic.

This module is the ONE place that turns a provider's usage payload into the
gateway-internal dict (``input_tokens`` / ``output_tokens`` / ``cache_read`` /
``cache_creation``, always ``int``) — used by both the anthropic and the
openai_compat streaming paths so cost is computed identically for every provider.
"""
from __future__ import annotations

from typing import Any

#: The gateway-internal usage keys. ``llm_cost.estimate_cost_usd`` reads exactly
#: these; ``LLMService._audit`` maps them onto the ``ai_invocations`` columns.
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read", "cache_creation")

#: anthropic attribute name → gateway-internal key.
_ANTHROPIC_FIELDS = {
    "input_tokens": "input_tokens",
    "output_tokens": "output_tokens",
    "cache_read_input_tokens": "cache_read",
    "cache_creation_input_tokens": "cache_creation",
}


def empty_usage() -> dict[str, int]:
    """A zeroed usage dict — never ``{}``, so callers can always index the keys."""
    return dict.fromkeys(USAGE_KEYS, 0)


def _as_int(value: Any) -> int | None:
    """Coerce a usage field to ``int``; ``None`` for absent/unusable values.

    ``None`` is MEANINGFUL on the wire: the anthropic cache counters are
    ``Optional[int]`` and a ``message_delta`` omits the ones that do not apply, in
    which case the ``message_start`` value must survive (so "absent" must not be
    confused with "zero")."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def normalise_usage(usage_obj: Any) -> dict[str, int]:
    """anthropic ``Usage`` / ``MessageDeltaUsage``-like object → usage dict.

    Missing or non-numeric fields become ``0`` so the result is always safe for
    ``estimate_cost_usd``'s arithmetic (the pre-TD-0286 code passed ``None``
    straight through from the Optional cache counters)."""
    usage = empty_usage()
    if usage_obj is None:
        return usage
    for attr, key in _ANTHROPIC_FIELDS.items():
        coerced = _as_int(getattr(usage_obj, attr, None))
        if coerced is not None:
            usage[key] = coerced
    return usage


def merge_delta_usage(acc: dict[str, int], usage_obj: Any) -> dict[str, int]:
    """Fold one anthropic streaming usage snapshot into ``acc``, IN PLACE.

    Counts on ``message_start`` / ``message_delta`` are CUMULATIVE totals, so they
    OVERWRITE rather than add, and an omitted optional field must leave the earlier
    (``message_start``) value untouched — the same rule the SDK's own accumulator
    applies (Context7: ``anthropic/lib/streaming/_messages.py``). This is the
    fallback that keeps usage (and therefore cost) correct even when
    ``get_final_message()`` is unavailable, e.g. a provider/SDK shape change or a
    test double that only emits raw events.
    """
    if usage_obj is None:
        return acc
    for attr, key in _ANTHROPIC_FIELDS.items():
        coerced = _as_int(getattr(usage_obj, attr, None))
        if coerced is not None:
            acc[key] = coerced
    return acc


def usage_from_openai(payload: Any) -> dict[str, int]:
    """OpenAI-compatible ``usage`` object → usage dict.

    Wire shape (Context7-verified, ollama ``openai/openai.go`` ``Usage``):
    ``{prompt_tokens, completion_tokens, total_tokens,
    prompt_tokens_details:{cached_tokens}}``. Cached prompt tokens map to
    ``cache_read`` so a prompt-cache hit is priced like the anthropic one;
    OpenAI-compat has no cache-WRITE counter, so ``cache_creation`` stays 0.
    """
    usage = empty_usage()
    if not isinstance(payload, dict):
        return usage
    usage["input_tokens"] = _as_int(payload.get("prompt_tokens")) or 0
    usage["output_tokens"] = _as_int(payload.get("completion_tokens")) or 0
    details = payload.get("prompt_tokens_details")
    if isinstance(details, dict):
        cached = _as_int(details.get("cached_tokens")) or 0
        if cached:
            usage["cache_read"] = cached
            # prompt_tokens INCLUDES the cached ones on this wire shape; the
            # gateway prices cache_read separately, so do not bill them twice.
            usage["input_tokens"] = max(0, usage["input_tokens"] - cached)
    return usage


def has_tokens(usage: dict[str, int] | None) -> bool:
    """True when ``usage`` carries any billable token count."""
    return bool(usage) and any(int(usage.get(k) or 0) for k in USAGE_KEYS)


__all__ = [
    "USAGE_KEYS", "empty_usage", "has_tokens", "merge_delta_usage",
    "normalise_usage", "usage_from_openai",
]
