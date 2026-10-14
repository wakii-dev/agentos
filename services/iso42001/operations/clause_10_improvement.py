"""Clause 10 — Improvement.

Collects evidence for continual improvement:
- Nonconformity and corrective action process
- Improvement loop documented
- Findings tracked to resolution
"""

from __future__ import annotations

import datetime
import pathlib

_IMPROVEMENT_LOOP = pathlib.Path("docs/governance/iso42001-improvement-loop.md")
_INCIDENT_RESPONSE = pathlib.Path("docs/governance/incident-response.md")


def collect_evidence() -> dict:
    """Return structured evidence for Clause 10."""
    loop_exists = _IMPROVEMENT_LOOP.exists()
    incident_exists = _INCIDENT_RESPONSE.exists()
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "evidence_type": "continual_improvement",
        "source": "clause_10_improvement",
        "status": "conforming" if loop_exists and incident_exists else "gap",
        "details": {
            "improvement_loop_defined": loop_exists,
            "incident_response_defined": incident_exists,
            "corrective_action_process": loop_exists,
        },
    }
