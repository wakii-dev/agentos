"""Context compression — sliding-window summarization for long worker-memory chains.

Falls back to truncation when summarization unavailable.
Preserves key facts for downstream fidelity.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

logger = logging.getLogger("agentos.cost_optimization.context_compressor")


@dataclass
class CompressionResult:
    """Result of context compression."""
    original_tokens: int
    compressed_tokens: int
    method: str  # "summarize" | "truncate" | "none"
    compressed_text: str
    ratio: float = 0.0

    def __post_init__(self) -> None:
        if self.original_tokens > 0:
            self.ratio = round(self.compressed_tokens / self.original_tokens, 4)


def _estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 chars per token)."""
    return max(1, len(text) // 4)


def _default_summarizer(text: str, max_tokens: int) -> str:
    """Default summarizer: extract key sentences by position.

    In production, calls LLM for abstractive summary.
    Here uses extractive heuristic for testability.
    """
    sentences = [s.strip() for s in text.replace("\n", ". ").split(". ") if s.strip()]
    if not sentences:
        return text[:max_tokens * 4]

    # Keep first, last, and evenly-spaced middle sentences
    target_chars = max_tokens * 4
    result_parts: list[str] = []
    current_len = 0

    # Always keep first sentence (context setup)
    result_parts.append(sentences[0])
    current_len += len(sentences[0])

    # Add from end (most recent = most relevant)
    if len(sentences) > 1:
        for s in reversed(sentences[1:]):
            if current_len + len(s) + 2 > target_chars:
                break
            result_parts.insert(1, s)
            current_len += len(s) + 2

    return ". ".join(result_parts)


class ContextCompressor:
    """Compresses long context chains to fit token budgets.

    Strategy:
    1. If within budget → no compression
    2. Try summarization (sliding window over oldest messages)
    3. Fallback: truncate oldest content, keep recent
    """

    def __init__(
        self,
        max_context_tokens: int = 4000,
        window_size: int = 3,
        summarizer: Callable[[str, int], str] | None = None,
    ) -> None:
        self.max_context_tokens = max_context_tokens
        self.window_size = window_size
        self._summarizer = summarizer or _default_summarizer

    def compress(self, messages: list[dict[str, str]]) -> CompressionResult:
        """Compress a list of messages (role/content dicts) to fit budget.

        Returns CompressionResult with compressed text.
        """
        full_text = "\n".join(m.get("content", "") for m in messages)
        original_tokens = _estimate_tokens(full_text)

        if original_tokens <= self.max_context_tokens:
            return CompressionResult(
                original_tokens=original_tokens,
                compressed_tokens=original_tokens,
                method="none",
                compressed_text=full_text,
            )

        # Sliding-window summarization: summarize older messages, keep recent
        if len(messages) > self.window_size:
            older = messages[:-self.window_size]
            recent = messages[-self.window_size:]

            older_text = "\n".join(m.get("content", "") for m in older)
            recent_text = "\n".join(m.get("content", "") for m in recent)

            recent_tokens = _estimate_tokens(recent_text)
            budget_for_summary = self.max_context_tokens - recent_tokens

            if budget_for_summary > 50:
                summary = self._summarizer(older_text, budget_for_summary)
                compressed = f"[Summary of earlier context]: {summary}\n---\n{recent_text}"
                compressed_tokens = _estimate_tokens(compressed)

                if compressed_tokens <= self.max_context_tokens:
                    return CompressionResult(
                        original_tokens=original_tokens,
                        compressed_tokens=compressed_tokens,
                        method="summarize",
                        compressed_text=compressed,
                    )

        # Fallback: truncate to keep only recent content
        target_chars = self.max_context_tokens * 4
        truncated = full_text[-target_chars:]
        compressed_tokens = _estimate_tokens(truncated)

        return CompressionResult(
            original_tokens=original_tokens,
            compressed_tokens=compressed_tokens,
            method="truncate",
            compressed_text=truncated,
        )

    def compress_text(self, text: str) -> CompressionResult:
        """Compress a single text block."""
        return self.compress([{"content": text}])
