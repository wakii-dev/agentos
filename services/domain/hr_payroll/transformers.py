"""HR Payroll — Data transformers.

Normalizes payroll data from various HRIS formats into canonical schema.
"""
from __future__ import annotations

from typing import Any


def normalize_payroll_records(
    raw_records: list[dict[str, Any]],
    *,
    column_map: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Normalize raw payroll records to canonical schema.

    Canonical keys: employee_id, employee_name, grade, department,
    gross_salary, net_amount, overtime_hours, period, deductions, allowances.

    Args:
        raw_records: Raw records from HRIS export.
        column_map: Optional mapping from source column names to canonical names.
    """
    cmap = column_map or {}
    result = []
    for raw in raw_records:
        rec = {}
        for canonical_key in (
            "employee_id", "employee_name", "grade", "department",
            "gross_salary", "net_amount", "overtime_hours", "period",
            "deductions", "allowances",
        ):
            source_key = cmap.get(canonical_key, canonical_key)
            if source_key in raw:
                rec[canonical_key] = raw[source_key]
        result.append(rec)
    return result


def compute_pit(gross_salary: float, *, dependents: int = 0) -> float:
    """Compute Vietnamese Personal Income Tax (PIT) for employment income.

    Simplified progressive brackets (monthly, VND):
      ≤5M: 5%, ≤10M: 10%, ≤18M: 15%, ≤32M: 20%, ≤52M: 25%, ≤80M: 30%, >80M: 35%

    Args:
        gross_salary: Monthly gross salary in VND.
        dependents: Number of dependents (4.4M deduction each).

    Returns:
        PIT amount in VND.
    """
    personal_deduction = 11_000_000
    dependent_deduction = 4_400_000 * dependents
    taxable = max(0, gross_salary - personal_deduction - dependent_deduction)

    brackets = [
        (5_000_000, 0.05),
        (5_000_000, 0.10),
        (8_000_000, 0.15),
        (14_000_000, 0.20),
        (20_000_000, 0.25),
        (28_000_000, 0.30),
        (float("inf"), 0.35),
    ]
    tax = 0.0
    remaining = taxable
    for width, rate in brackets:
        if remaining <= 0:
            break
        chunk = min(remaining, width)
        tax += chunk * rate
        remaining -= chunk
    return tax
