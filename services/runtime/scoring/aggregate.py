"""Deterministic score aggregation for QA rubric scoring.

The LLM (``evaluate.py``) judges per-step scores + flags violations. This module
does ALL the arithmetic — total, communication deduction, critical (điểm liệt)
multiplier — in code, because a POC proved the LLM mis-computes totals (e.g. it
reported critical=100% yet total=2.5, when 100% must zero the score).

Pure, side-effect-free → unit-tested exactly.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .rubric import RubricConfig


@dataclass(frozen=True)
class StepScore:
    step_id: str
    score: float
    max: float
    applicable: bool
    evidence: str = ""


@dataclass(frozen=True)
class ScoreResult:
    intent: str
    steps: list[StepScore]
    raw_total: float          # sum of applicable step scores
    communication_deduction: float  # <= 0
    critical_pct: float       # 0..100
    critical_reason: str
    total: float              # final, after deduction + critical multiplier, clamped [0, total_max]
    max_total: float
    breakdown: dict[str, Any] = field(default_factory=dict)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def aggregate(
    *,
    rubric: RubricConfig,
    intent: str,
    per_step: dict[str, dict[str, Any]],
    communication_deduction: float = 0.0,
    critical_pct: float = 0.0,
    critical_reason: str = "",
) -> ScoreResult:
    """Compute the final score deterministically.

    Args:
        per_step: {step_id: {"score": float, "evidence": str}} from the LLM judge.
        communication_deduction: the giao-tiếp penalty as a NEGATIVE number (or 0),
            clamped to the rubric's ``deduction.max_deduct``.
        critical_pct: điểm-liệt percentage 0..100 (0 = none).

    Rules:
        - A step NOT applicable to ``intent`` gets FULL marks (auto-pass), never 0 —
          it must not drag the score down for an irrelevant dimension.
        - An applicable step's score is clamped to [0, step.max].
        - total = (sum applicable scores) + deduction (<=0), floored at 0,
          then * (1 - critical_pct/100), clamped to [0, total_max].
    """
    steps: list[StepScore] = []
    raw_total = 0.0
    for s in rubric.steps:
        applic = s.applies(intent)
        if not applic:
            # Not applicable → auto-pass full marks (do not penalise an irrelevant step).
            steps.append(StepScore(s.id, s.max, s.max, False, "không áp dụng cho intent"))
            raw_total += s.max
            continue
        got = per_step.get(s.id, {})
        if getattr(rubric, "mode", "additive") == "deduction":
            # Deduction mode: step starts at FULL; subtract observed violations.
            if getattr(s, "violations", None):
                trig = set(got.get("violations", []) or [])
                ded = sum(float(v.get("deduct", 0)) for v in s.violations if v.get("id") in trig)
            else:
                ded = float(got.get("deduction", 0.0) or 0.0)
            ded = _clamp(ded, 0.0, s.max)
            sc = s.max - ded
            ev = str(got.get("reason", got.get("evidence", "")))
        else:
            sc = _clamp(float(got.get("score", 0.0) or 0.0), 0.0, s.max)
            ev = str(got.get("evidence", ""))
        steps.append(StepScore(s.id, sc, s.max, True, ev))
        raw_total += sc

    # Communication deduction: clamp to the configured max_deduct (as a negative).
    max_deduct = 0.0
    for p in rubric.penalties:
        if p.type == "deduction":
            max_deduct = max(max_deduct, float(p.max_deduct))
    ded = -min(abs(float(communication_deduction)), max_deduct)

    pct = _clamp(float(critical_pct or 0.0), 0.0, 100.0)
    after_ded = max(0.0, raw_total + ded)
    total = after_ded * (1.0 - pct / 100.0)
    total = round(_clamp(total, 0.0, rubric.total_max), 2)

    return ScoreResult(
        intent=intent,
        steps=steps,
        raw_total=round(raw_total, 2),
        communication_deduction=ded,
        critical_pct=pct,
        critical_reason=critical_reason,
        total=total,
        max_total=rubric.total_max,
        breakdown={
            "raw_total": round(raw_total, 2),
            "after_deduction": round(after_ded, 2),
            "critical_multiplier": round(1.0 - pct / 100.0, 2),
            "final": total,
        },
    )
