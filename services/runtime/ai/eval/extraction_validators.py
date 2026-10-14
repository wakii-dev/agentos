"""Offline regression adapter for the Phase-C extraction verifier."""
from __future__ import annotations

from typing import Any

from services.runtime.operations.base import OperationError

from .extraction_validation import validate_extraction_result
from .harness import EvalCase, EvalResult


def extraction_grounding_validator(case: EvalCase, output: Any) -> EvalResult:
    source_text = case.input_payload.get("source_text")
    fields = case.input_payload.get("fields")
    if not isinstance(source_text, str) or not isinstance(fields, list):
        return EvalResult(
            case_id=case.case_id,
            passed=False,
            schema_violation=True,
            errors=["extract_fields corpus requires source_text and fields"],
        )
    try:
        validated = validate_extraction_result(source_text, output, fields)
    except OperationError as exc:
        return EvalResult(
            case_id=case.case_id,
            passed=False,
            schema_violation=True,
            errors=[str(exc)],
        )
    grounding_violation = bool(validated["validation"]["unverified_fields"])
    return EvalResult(
        case_id=case.case_id,
        passed=not grounding_violation,
        grounding_violation=grounding_violation,
        actual=validated,
        errors=[
            validated["evidence"][name]["reason"]
            for name in validated["validation"]["unverified_fields"]
        ],
    )


__all__ = ["extraction_grounding_validator"]
