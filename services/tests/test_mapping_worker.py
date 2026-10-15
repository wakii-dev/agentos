"""Unit tests for the LangGraph MappingWorker.

We monkeypatch LLMService.complete so the tests never hit the network and
do not require ANTHROPIC_API_KEY.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.workers import mapping_worker as ma
from services.runtime.workers.mapping_worker import (
    MappingWorker,
    MappingSuggestion,
    get_fallback_count,
    reset_fallback_count,
    suggest,
)
from services.runtime.ai.llm_service import LLMResponse, LLMUnavailableError


SOURCES = ["invoice_no", "invoice_date", "buyer_tax_id", "total_amount"]
TARGETS = ["Invoice Number", "Invoice Date", "Buyer Tax ID", "Total"]


def _patch_llm(monkeypatch: pytest.MonkeyPatch, response: str | Exception) -> None:
    """Patch LLMService.complete to return a canned response or raise."""
    def _fake_complete(self, **_kwargs):
        if isinstance(response, Exception):
            raise response
        return LLMResponse(
            text=response,
            model="stub-model",
            usage={},
            latency_ms=0.0,
            fallback=False,
            raw_response=None,
        )

    from services.runtime.ai.llm_service import LLMService
    monkeypatch.setattr(LLMService, "complete", _fake_complete)


def test_graph_runs_and_populates_reasoning(monkeypatch: pytest.MonkeyPatch):
    stub_json = json.dumps({
        "mapping": {
            "Invoice Number": "invoice_no",
            "Invoice Date": "invoice_date",
            "Buyer Tax ID": "buyer_tax_id",
            "Total": "total_amount",
        },
        "confidence": 0.92,
        "reasoning": "exact normalised match for each target",
    })
    _patch_llm(monkeypatch, stub_json)

    suggestion = MappingWorker().suggest(
        kind="cqt", source_columns=SOURCES, target_columns=TARGETS
    )

    assert isinstance(suggestion, MappingSuggestion)
    assert suggestion.mapping["Invoice Number"] == "invoice_no"
    assert suggestion.mapping["Total"] == "total_amount"
    assert suggestion.confidence == pytest.approx(0.92, rel=0.01)
    assert suggestion.reasoning
    assert "exact normalised match" in suggestion.reasoning
    assert suggestion.requires_human_confirmation is True


def test_fallback_engages_when_llm_unavailable(monkeypatch: pytest.MonkeyPatch):
    _patch_llm(monkeypatch, LLMUnavailableError("simulated outage"))

    suggestion = MappingWorker().suggest(
        kind="cqt", source_columns=SOURCES, target_columns=TARGETS
    )

    assert suggestion.reasoning.startswith("heuristic fallback:")
    assert "simulated outage" in suggestion.reasoning or "llm error" in suggestion.reasoning
    assert isinstance(suggestion.mapping, dict)
    assert suggestion.requires_human_confirmation is True


def test_fallback_when_no_api_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    # Do NOT patch LLMService — let the real call fail (missing key / import / network).

    suggestion = MappingWorker().suggest(
        kind="cqt", source_columns=SOURCES, target_columns=TARGETS
    )

    assert suggestion.reasoning.startswith("heuristic fallback:")
    assert suggestion.requires_human_confirmation is True


# ── Fallback counter observability tests ────────────────────────────────────

def setup_function():
    reset_fallback_count()


def test_fallback_count_starts_at_zero():
    reset_fallback_count()
    assert get_fallback_count() == 0


def test_fallback_increments_on_bad_api_key(monkeypatch: pytest.MonkeyPatch):
    reset_fallback_count()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "bad-key-xxx")
    result = suggest(["MAP", "Ký hiệu HĐ"], ["MAP", "Ký hiệu HĐ"])
    assert get_fallback_count() >= 1
    assert result is not None


def test_fallback_increments_on_missing_api_key(monkeypatch: pytest.MonkeyPatch):
    reset_fallback_count()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    result = suggest(["col_a", "col_b"], ["col_a", "col_b"])
    assert get_fallback_count() >= 1
    assert result is not None


def test_reset_restores_zero(monkeypatch: pytest.MonkeyPatch):
    reset_fallback_count()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    suggest(["x"], ["x"])
    count_after_call = get_fallback_count()
    assert count_after_call >= 1
    reset_fallback_count()
    assert get_fallback_count() == 0
