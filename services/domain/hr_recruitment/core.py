"""HR Recruitment domain pack — core configuration.

5-tier architecture for recruitment screening workflows.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class HRRecruitmentConfig:
    """Configuration for HR Recruitment screening workflows."""

    chain_id: str = "hr_recruitment"
    display_name: str = "HR — Sàng lọc tuyển dụng"
    domain: str = "hr"
    config: dict[str, Any] = field(default_factory=dict)

    # Screening thresholds
    min_experience_years: float = 0.0
    required_skills_match_pct: float = 60.0
    max_salary_expectation_ratio: float = 1.3  # vs budget

    def get_rules(self) -> dict[str, Any]:
        return {
            "min_experience_years": self.min_experience_years,
            "required_skills_match_pct": self.required_skills_match_pct,
            "max_salary_expectation_ratio": self.max_salary_expectation_ratio,
            **self.config,
        }
