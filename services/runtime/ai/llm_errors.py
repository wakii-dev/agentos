"""LLM gateway exceptions.

Kept in their own dependency-free module so the breaker/metrics helpers can raise
them without importing ``llm_service`` (which imports THEM) — no import cycle.
Re-exported from ``llm_service`` so every existing
``from services.runtime.ai.llm_service import LLMUnavailableError`` keeps working.
"""
from __future__ import annotations


class LLMUnavailableError(Exception):
    """Raised when the LLM is unreachable after retries — caller should fall back
    to a deterministic path."""


class BreakerOpenError(LLMUnavailableError):
    """Circuit breaker is open for this tenant."""


__all__ = ["LLMUnavailableError", "BreakerOpenError"]
