"""Clause 6 — Planning.

Collects evidence for risk-based planning:
- Risk register maintained and reviewed
- AI system impact assessment performed
- Objectives and plans to achieve them
"""

from __future__ import annotations

import datetime
import pathlib

_RISK_REGISTER = pathlib.Path("docs/governance/risk-register.md")
_SOA = pathlib.Path("docs/governance/statement-of-applicability.md")


def collect_evidence() -> dict:
    """Return structured evidence for Clause 6."""
    risk_exists = _RISK_REGISTER.exists()
    soa_exists = _SOA.exists()
    risk_count = 0
    if risk_exists:
        content = _RISK_REGISTER.read_text(encoding="utf-8")
        risk_count = content.count("| R0")
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "evidence_type": "planning_risk_based",
        "source": "clause_6_planning",
        "status": "conforming" if risk_exists and soa_exists and risk_count >= 5 else "gap",
        "details": {
            "risk_register_exists": risk_exists,
            "soa_exists": soa_exists,
            "identified_risks": risk_count,
        },
    }
