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


def _located(error: Any) -> str:
    """One schema error as WHERE + WHAT, in schema words only (never the model's value,
    which may carry user data): ``/data_sources/2: missing required 'description'``."""
    where = "/" + "/".join(str(p) for p in error.absolute_path)
    if error.validator == "required":
        present = error.instance if isinstance(error.instance, dict) else {}
        missing = [k for k in error.validator_value if k not in present]
        return f"{where}: missing required {', '.join(repr(k) for k in missing)}"
    if error.validator == "enum":
        allowed = ", ".join(str(v) for v in error.validator_value)
        return f"{where}: value is not one of [{allowed}]"
    if error.validator == "type":
        return f"{where}: must be of type {error.validator_value}"
    return f"{where}: violates '{error.validator}'"


def output_problems(
    analysis: dict[str, Any] | None, validate: Callable[[dict], tuple[bool, list[str]]],
    *, schema: dict[str, Any] | None = None,
) -> list[str]:
    """Schema violations of ``analysis`` after the caller's own normalization (``[]`` = ok).

    With ``schema`` every violation is listed with its location and the field it misses
    (the validator alone stops at the first one and names only the schema rule) — so the
    one repair turn can fix ALL of them instead of guessing which item broke."""
    if not isinstance(analysis, dict):
        return ["no structured analysis was returned through the tool"]
    candidate = {**{k: [] for k in _OPTIONAL_ARRAYS}, **analysis}
    ok, violations = validate(candidate)
    if ok:
        return []
    if schema is None:
        return [str(v) for v in violations]
    import jsonschema

    validator = jsonschema.validators.validator_for(schema)(schema)  # = jsonschema.validate
    located = list(dict.fromkeys(_located(e) for e in validator.iter_errors(candidate)))
    # Non-schema violations (the injection blocklist) keep their own wording.
    return located + [str(v) for v in violations if not str(v).startswith("schema_violation")]


def repair_prompt(user_prompt: str, problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems[:_MAX_LISTED])
    return (
        f"{user_prompt}\n\nYOUR PREVIOUS ANSWER WAS REJECTED by the output-schema validator:\n"
        f"{listed}\nReturn ONE complete, corrected analysis through the tool that satisfies "
        f"the schema. Keep every field that was already correct."
    )


__all__ = ["output_problems", "repair_prompt"]
