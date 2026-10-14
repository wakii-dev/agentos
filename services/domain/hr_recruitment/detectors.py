"""HR Recruitment — Screening detectors.

Detects:
- Skills gap (candidate vs JD requirements)
- Salary expectation mismatch (vs budget)
- Experience shortfall
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ScreeningResult:
    """Result of candidate screening."""

    candidates: list[dict[str, Any]] = field(default_factory=list)
    total_screened: int = 0
    passed_count: int = 0
    flagged_count: int = 0


def screen_candidates(
    candidates: list[dict[str, Any]],
    *,
    required_skills: list[str],
    min_experience: float = 0.0,
    budget_max: float = 0.0,
    skills_match_pct: float = 60.0,
) -> ScreeningResult:
    """Screen candidates against job requirements.

    Args:
        candidates: List with keys: candidate_id, name, skills, experience_years,
                    salary_expectation.
        required_skills: Skills required by the JD.
        min_experience: Minimum years of experience.
        budget_max: Maximum salary budget.
        skills_match_pct: Minimum % of required skills candidate must have.
    """
    results: list[dict[str, Any]] = []
    passed = 0

    for c in candidates:
        c_skills = set(s.lower() for s in c.get("skills", []))
        req_skills = set(s.lower() for s in required_skills)
        match_pct = (len(c_skills & req_skills) / len(req_skills) * 100) if req_skills else 100

        flags: list[str] = []
        if match_pct < skills_match_pct:
            flags.append("skills_gap")
        if c.get("experience_years", 0) < min_experience:
            flags.append("experience_shortfall")
        if budget_max and c.get("salary_expectation", 0) > budget_max:
            flags.append("over_budget")

        status = "passed" if not flags else "flagged"
        if not flags:
            passed += 1

        results.append({
            **c,
            "skills_match_pct": round(match_pct, 1),
            "flags": flags,
            "status": status,
        })

    return ScreeningResult(
        candidates=results,
        total_screened=len(candidates),
        passed_count=passed,
        flagged_count=len(candidates) - passed,
    )
