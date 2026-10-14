"""One validation-driven REPAIR turn for the requirement analyzer.

An LLM's first analysis sometimes fails the output schema (``INVALID_ANALYSIS_OUTPUT`` — seen
1 in 4 runs on the overtime requirement) and the user only saw "Không phân tích được yêu
cầu". Retrying blind repeats the dice roll; the harness instead tells the model EXACTLY which
schema rules its output broke (the deterministic validator's own violations) and asks once for
a corrected complete output. The validator stays the gate: a repaired output is re-validated
by the caller exactly like the first one. No prompt tuning, no guessing.
"""

from __future__ import annotations

from typing import Any, Callable

#: Arrays the analyzer normalizes to ``[]`` when omitted (kept in lock-step with the caller).
_OPTIONAL_ARRAYS = ("human_gates", "decision_points", "data_sources", "business_rules",
                    "clarification_needed", "detailed_operations")
_MAX_LISTED = 12


def output_problems(
    analysis: dict[str, Any] | None, validate: Callable[[dict], tuple[bool, list[str]]],
) -> list[str]:
    """Schema violations of ``analysis`` after the caller's own normalization (``[]`` = ok)."""
    if not isinstance(analysis, dict):
        return ["no structured analysis was returned through the tool"]
    candidate = {**{k: [] for k in _OPTIONAL_ARRAYS}, **analysis}
    ok, violations = validate(candidate)
    return [] if ok else [str(v) for v in violations]


def repair_prompt(user_prompt: str, problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems[:_MAX_LISTED])
    return (
        f"{user_prompt}\n\nYOUR PREVIOUS ANSWER WAS REJECTED by the output-schema validator:\n"
        f"{listed}\nReturn ONE complete, corrected analysis through the tool that satisfies "
        f"the schema. Keep every field that was already correct."
    )


__all__ = ["output_problems", "repair_prompt"]
