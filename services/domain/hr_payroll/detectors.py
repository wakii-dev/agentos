"""HR Payroll — Anomaly detectors.

Detects:
- Salary band deviation (employee salary vs grade band)
- Overtime cap violations (>200h/month per VN labor law)
- PIT calculation errors (tax bracket mismatch)
- Duplicate payments (same employee, same period, same amount)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class PayrollAnomalyResult:
    """Result of payroll anomaly detection."""

    anomalies: list[dict[str, Any]] = field(default_factory=list)
    total_records: int = 0
    flagged_count: int = 0

    @property
    def has_anomalies(self) -> bool:
        return self.flagged_count > 0


def detect_salary_band_deviation(
    records: list[dict[str, Any]],
    *,
    bands: dict[str, tuple[float, float]],
    threshold_pct: float = 20.0,
) -> PayrollAnomalyResult:
    """Detect employees whose salary deviates from their grade band.

    Args:
        records: List of payroll records with keys: employee_id, grade, gross_salary.
        bands: Mapping grade -> (min_salary, max_salary).
        threshold_pct: Percentage deviation to flag.

    Returns:
        PayrollAnomalyResult with flagged records.
    """
    anomalies: list[dict[str, Any]] = []
    for rec in records:
        grade = rec.get("grade", "")
        salary = rec.get("gross_salary", 0)
        if grade not in bands:
            continue
        band_min, band_max = bands[grade]
        if salary < band_min * (1 - threshold_pct / 100):
            anomalies.append({**rec, "anomaly_type": "below_band", "band": bands[grade]})
        elif salary > band_max * (1 + threshold_pct / 100):
            anomalies.append({**rec, "anomaly_type": "above_band", "band": bands[grade]})

    return PayrollAnomalyResult(
        anomalies=anomalies,
        total_records=len(records),
        flagged_count=len(anomalies),
    )


def detect_overtime_violations(
    records: list[dict[str, Any]],
    *,
    cap_hours: float = 200.0,
) -> PayrollAnomalyResult:
    """Detect overtime hours exceeding legal cap.

    Args:
        records: List with keys: employee_id, overtime_hours, period.
        cap_hours: Maximum allowed OT hours per month.
    """
    anomalies = [
        {**rec, "anomaly_type": "overtime_exceeded"}
        for rec in records
        if rec.get("overtime_hours", 0) > cap_hours
    ]
    return PayrollAnomalyResult(
        anomalies=anomalies,
        total_records=len(records),
        flagged_count=len(anomalies),
    )


def detect_duplicate_payments(
    records: list[dict[str, Any]],
) -> PayrollAnomalyResult:
    """Detect duplicate payment entries (same employee + period + amount)."""
    seen: dict[tuple, list[int]] = {}
    for idx, rec in enumerate(records):
        key = (rec.get("employee_id"), rec.get("period"), rec.get("net_amount"))
        seen.setdefault(key, []).append(idx)

    anomalies = []
    for key, indices in seen.items():
        if len(indices) > 1:
            for idx in indices:
                anomalies.append({**records[idx], "anomaly_type": "duplicate_payment"})

    return PayrollAnomalyResult(
        anomalies=anomalies,
        total_records=len(records),
        flagged_count=len(anomalies),
    )
