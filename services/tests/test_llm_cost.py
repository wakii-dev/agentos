"""LLM cost estimation — price tiers by model + token usage."""
from __future__ import annotations

from services.runtime.ai.llm_cost import estimate_cost_usd


def test_tier_resolution_by_model_name():
    u = {"input_tokens": 1_000_000, "output_tokens": 0}
    assert estimate_cost_usd("claude-haiku-4-5-20251001", u) == 1.0      # light
    assert estimate_cost_usd("claude-sonnet-4-6", u) == 3.0              # standard
    assert estimate_cost_usd("claude-opus-4-7", u) == 15.0              # heavy
    assert estimate_cost_usd("some-unknown-model", u) == 3.0            # default standard


def test_combines_input_output_and_cache():
    # sonnet: in 3, out 15, cache_read 0.30, cache_write 3.75 (per 1M)
    cost = estimate_cost_usd("claude-sonnet-4-6", {
        "input_tokens": 1000, "output_tokens": 500,
        "cache_read": 2000, "cache_creation": 100,
    })
    expected = (1000*3 + 500*15 + 2000*0.30 + 100*3.75) / 1_000_000
    assert cost == round(expected, 6)


def test_empty_usage_is_zero():
    assert estimate_cost_usd("claude-opus-4-7", {}) == 0.0
    assert estimate_cost_usd("claude-opus-4-7", None) == 0.0
