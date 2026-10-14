"""Tests for context compression — WS 3.5 Deliverable 5."""
from __future__ import annotations

import pytest

from services.runtime.cost_optimization.context_compressor import (
    CompressionResult,
    ContextCompressor,
)


class TestContextCompressorNoCompression:
    """Short context needs no compression."""

    def test_short_context_passes_through(self):
        comp = ContextCompressor(max_context_tokens=1000)
        messages = [{"content": "Hello world"}]
        result = comp.compress(messages)
        assert result.method == "none"
        assert result.compressed_text == "Hello world"
        assert result.ratio == 1.0


class TestContextCompressorSummarization:
    """Sliding-window summarization for long chains."""

    def test_long_context_summarized(self):
        comp = ContextCompressor(max_context_tokens=60, window_size=2)
        messages = [
            {"content": "First message with important context about the project setup and configuration details that spans many words"},
            {"content": "Second message discussing implementation approach and architecture decisions made during planning phase"},
            {"content": "Third message about testing strategy and quality assurance processes for the entire system"},
            {"content": "Fourth message with final requirements and acceptance criteria for delivery milestone"},
            {"content": "Fifth recent message with current task details and next steps"},
        ]
        result = comp.compress(messages)
        assert result.method in ("summarize", "truncate")
        assert result.compressed_tokens <= comp.max_context_tokens
        assert result.ratio < 1.0

    def test_summarization_preserves_recent(self):
        comp = ContextCompressor(max_context_tokens=200, window_size=2)
        messages = [
            {"content": "Old context " * 50},
            {"content": "More old context " * 50},
            {"content": "Recent important message A"},
            {"content": "Recent important message B"},
        ]
        result = comp.compress(messages)
        # Recent messages should be preserved
        assert "Recent important message B" in result.compressed_text


class TestContextCompressorTruncation:
    """Fallback truncation when summarization insufficient."""

    def test_truncation_fallback(self):
        comp = ContextCompressor(max_context_tokens=50, window_size=1)
        messages = [
            {"content": "Very long old message " * 100},
            {"content": "Recent short"},
        ]
        result = comp.compress(messages)
        assert result.method in ("summarize", "truncate")
        assert result.compressed_tokens <= comp.max_context_tokens


class TestContextCompressorFidelity:
    """Compressed transcript still answers downstream gold-question."""

    def test_fidelity_key_facts_preserved(self):
        """Key facts from recent messages survive compression."""
        comp = ContextCompressor(max_context_tokens=150, window_size=3)
        messages = [
            {"content": "Background noise " * 30},
            {"content": "The API endpoint is /api/v2/users"},
            {"content": "Authentication uses Bearer tokens"},
            {"content": "Rate limit is 100 requests per minute"},
        ]
        result = comp.compress(messages)
        # Recent window (last 3) should contain key facts
        assert "Bearer tokens" in result.compressed_text or "rate limit" in result.compressed_text.lower()

    def test_compress_text_convenience(self):
        comp = ContextCompressor(max_context_tokens=50)
        result = comp.compress_text("Short text")
        assert result.method == "none"


class TestCompressionResult:
    """CompressionResult dataclass."""

    def test_ratio_calculation(self):
        r = CompressionResult(
            original_tokens=1000, compressed_tokens=250,
            method="summarize", compressed_text="...",
        )
        assert r.ratio == 0.25

    def test_zero_original_tokens(self):
        r = CompressionResult(
            original_tokens=0, compressed_tokens=0,
            method="none", compressed_text="",
        )
        assert r.ratio == 0.0
