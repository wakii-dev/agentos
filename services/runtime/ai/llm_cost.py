"""LLM cost estimation — turn token usage into a money figure.

LLMService captures token *counts* but never monetises them, so there was no way
to see, attribute, or govern AI spend. This module owns the price table + the
``estimate_cost`` function the gateway uses to put a USD figure on every call
(and, later, a budget/governance layer can build on).

Prices are per 1,000,000 tokens, USD — the published Claude tier rates (approximate;
treat as the default — a Settings override can be added when finance needs to tune
them). Cache reads are far cheaper than fresh input; cache writes a bit dearer.
Kept as plain module constants (no env reads) per the config-hygiene rule.
"""
from __future__ import annotations

# (input, output, cache_read, cache_write) USD per 1M tokens, by capability tier.
_PRICES_PER_M: dict[str, tuple[float, float, float, float]] = {
    "light":    (1.00,  5.00,  0.10,  1.25),   # Haiku-class
    "standard": (3.00, 15.00,  0.30,  3.75),   # Sonnet-class
    "heavy":   (15.00, 75.00,  1.50, 18.75),   # Opus-class
}


#: Exact-model rows that override the class heuristic below (published API price list).
#: claude-opus-5-5 (#2306): $4 / $20, cache read $0.20, 5-minute cache write 1.25× = $5.
_MODEL_PRICES_PER_M: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
}


def _tier_of(model: str) -> str:
    m = (model or "").lower()
    if "haiku" in m:
        return "light"
    if "opus" in m:
        return "heavy"
    return "standard"  # sonnet + unknown default to the middle tier


#: Provider whose calls have no per-token price: a self-hosted OpenAI-compatible
#: endpoint (ollama / vLLM on the company's own GPU, ADR-0057). Its cost is the GPU,
#: which is a capacity figure, not a per-call one — pricing those tokens at Sonnet
#: rates (the previous behaviour, TD-0291) inflated every self-hosted dashboard.
SELF_HOSTED_PROVIDER = "openai_compat"


def estimate_cost_usd(model: str, usage: dict | None, *, provider: str = "") -> float:
    """Estimate the USD cost of one call from its ``model`` + token ``usage``.

    ``provider='openai_compat'`` (self-hosted) ⇒ ``0.0``: tokens are still recorded
    in ``ai_invocations`` for capacity planning, but carry no marginal price.

    ``usage`` keys (as LLMService emits them): ``input_tokens``, ``output_tokens``,
    ``cache_read``, ``cache_creation``. Missing keys count as 0. Returns a float
    rounded to 6 decimals (sub-cent precision); 0.0 when usage is empty.
    """
    if not usage or provider == SELF_HOSTED_PROVIDER:
        return 0.0
    in_p, out_p, cr_p, cw_p = (_MODEL_PRICES_PER_M.get((model or "").lower())
                               or _PRICES_PER_M[_tier_of(model)])
    cost = (
        usage.get("input_tokens", 0) * in_p
        + usage.get("output_tokens", 0) * out_p
        + usage.get("cache_read", 0) * cr_p
        + usage.get("cache_creation", 0) * cw_p
    ) / 1_000_000.0
    return round(cost, 6)


__all__ = ["SELF_HOSTED_PROVIDER", "estimate_cost_usd"]
