"""HeuristicMappingAgent — An Tri deterministic column matching fallback.

Uses exact match, lowercase, diacritics removal, and SequenceMatcher
(Jaro-Winkler-like) for fuzzy matching. No external dependencies.
"""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from services.runtime.text_utils import strip_accents_vi
from .registry import AgentSpec
from .runtime import AgentContext


def _normalize(s: str) -> str:
    """Normalize for comparison: lowercase + strip + remove diacritics.

    Uses the shared helper so ``đ``/``Đ`` (which NFKD does NOT decompose) fold to
    ``d``/``D`` — without this, a column like "Đơn vị" kept its ``đ`` and never
    fuzzy-matched "don vi" (BUG #1, same defect class as the old preview._norm).
    """
    return strip_accents_vi(s.strip().lower())


class HeuristicMappingAgent:
    """Deterministic column matching using exact + normalized + fuzzy heuristics."""

    FUZZY_THRESHOLD = 0.7

    async def execute(
        self, spec: AgentSpec, ctx: AgentContext, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        source_columns: list[str] = inputs.get("source_columns", [])
        target_columns: list[str] = inputs.get("target_columns", [])

        mapping: dict[str, str] = {}
        scores: list[float] = []

        norm_sources = {_normalize(c): c for c in source_columns}

        for target in target_columns:
            # 1. Exact match
            if target in source_columns:
                mapping[target] = target
                scores.append(1.0)
                continue

            # 2. Normalized exact match
            norm_target = _normalize(target)
            if norm_target in norm_sources:
                mapping[target] = norm_sources[norm_target]
                scores.append(0.9)
                continue

            # 3. Fuzzy match via SequenceMatcher
            best_score = 0.0
            best_source = ""
            for src in source_columns:
                ratio = SequenceMatcher(None, norm_target, _normalize(src)).ratio()
                if ratio > best_score:
                    best_score = ratio
                    best_source = src

            if best_score >= self.FUZZY_THRESHOLD:
                mapping[target] = best_source
                scores.append(best_score)

        # Determine confidence
        if not target_columns:
            confidence = "low"
        else:
            coverage = len(mapping) / len(target_columns)
            avg_score = sum(scores) / len(scores) if scores else 0
            if coverage >= 0.9 and avg_score >= 0.85:
                confidence = "high"
            elif coverage >= 0.6 and avg_score >= 0.7:
                confidence = "medium"
            else:
                confidence = "low"

        return {
            "mapping": mapping,
            "confidence": confidence,
            "reasoning": "heuristic: exact + normalized + fuzzy (SequenceMatcher)",
        }
