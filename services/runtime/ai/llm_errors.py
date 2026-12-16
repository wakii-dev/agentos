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


class PromptBlockedError(LLMUnavailableError):
    """The guard blocked the text of a prompt, so the model is not called. A subclass of
    :class:`LLMUnavailableError`: every caller already fails loud or degrades on that one."""


class StructuredOutputMissingError(RuntimeError):
    """A tool call the caller needed came back without it, and the shared recovery found no
    JSON either (#2306: an anthropic ``auto`` tier — refusal, cut at ``max_tokens``, or a
    text reply). A ``RuntimeError`` so a per-section caller (``faq_gen``) records it as that
    section's error instead of publishing an empty result."""


__all__ = ["LLMUnavailableError", "BreakerOpenError", "PromptBlockedError",
           "StructuredOutputMissingError"]
