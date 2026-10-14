"""HR Payroll domain pack — core configuration.

Mirrors tax_reconciliation 5-tier architecture:
  Tier 1: Config (this file)
  Tier 2: Detectors (anomaly detection)
  Tier 3: Transformers (data normalization)
  Tier 4: Reports (output generation)
  Tier 5: Orchestration (workflow wiring)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class HRPayrollConfig:
    """Configuration for HR Payroll anomaly detection workflows."""

    chain_id: str = "hr_payroll"
    display_name: str = "HR — Phát hiện bất thường lương"
    domain: str = "hr"
    config: dict[str, Any] = field(default_factory=dict)

    # Thresholds
    salary_deviation_pct: float = 20.0  # flag if salary deviates >20% from band
    overtime_cap_hours: float = 200.0  # monthly OT cap per labor law
    tax_bracket_tolerance: float = 0.01  # PIT calculation tolerance

    def get_rules(self) -> dict[str, Any]:
        return {
            "salary_deviation_pct": self.salary_deviation_pct,
            "overtime_cap_hours": self.overtime_cap_hours,
            "tax_bracket_tolerance": self.tax_bracket_tolerance,
            **self.config,
        }
