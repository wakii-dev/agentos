"""Core eval harness: load cases, run validators, produce KPI summary."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class EvalCase:
    case_id: str
    domain: str
    feature: str
    input_payload: dict[str, Any]
    expected: dict[str, Any]
    fact_pack: dict[str, Any] | None = None
    description: str = ""


@dataclass
class EvalResult:
    case_id: str
    passed: bool
    grounding_violation: bool = False
    schema_violation: bool = False
    score: float = 0.0
    actual: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)


class EvalHarness:
    """Domain-scoped eval runner."""

    def __init__(self, domain: str) -> None:
        self.domain = domain
        self._cases: list[EvalCase] = []
        self._validators: dict[str, Callable[[EvalCase, Any], EvalResult]] = {}

    def add_case(self, case: EvalCase) -> None:
        self._cases.append(case)

    def add_validator(self, feature: str, validator: Callable[[EvalCase, Any], EvalResult]) -> None:
        self._validators[feature] = validator

    def run(self, llm_caller: Callable[[EvalCase], Any]) -> list[EvalResult]:
        results: list[EvalResult] = []
        for case in self._cases:
            if case.domain != self.domain:
                continue
            validator = self._validators.get(case.feature)
            if not validator:
                results.append(EvalResult(case_id=case.case_id, passed=False, errors=[f"no validator for {case.feature}"]))
                continue
            try:
                output = llm_caller(case)
                result = validator(case, output)
            except Exception as exc:
                result = EvalResult(case_id=case.case_id, passed=False, errors=[str(exc)])
            results.append(result)
        return results

    def summary(self, results: list[EvalResult]) -> dict[str, Any]:
        total = len(results)
        if total == 0:
            return {"total": 0, "passed": 0, "failed": 0, "grounding_violation_rate": 0.0, "schema_violation_rate": 0.0, "avg_score": 0.0}
        passed = sum(1 for r in results if r.passed)
        grounding = sum(1 for r in results if r.grounding_violation)
        schema = sum(1 for r in results if r.schema_violation)
        avg_score = sum(r.score for r in results) / total
        return {
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "grounding_violation_rate": grounding / total,
            "schema_violation_rate": schema / total,
            "avg_score": round(avg_score, 4),
        }
