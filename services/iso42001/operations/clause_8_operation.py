"""Clause 8 — Operation.

Collects evidence for operational planning and control:
- AI system lifecycle processes defined
- Change management via ADRs
- Operational procedures documented (runbooks)
"""

from __future__ import annotations

import datetime
import pathlib

_ADR_DIR = pathlib.Path("docs/roadmap/decisions")
_RUNBOOK_DIR = pathlib.Path("docs/runbook")
_TEMPLATES_DIR = pathlib.Path("templates")


def collect_evidence() -> dict:
    """Return structured evidence for Clause 8."""
    adrs = list(_ADR_DIR.glob("*.md")) if _ADR_DIR.exists() else []
    runbooks = list(_RUNBOOK_DIR.glob("*.md")) if _RUNBOOK_DIR.exists() else []
    templates = list(_TEMPLATES_DIR.glob("*.json")) if _TEMPLATES_DIR.exists() else []
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "evidence_type": "operational_control",
        "source": "clause_8_operation",
        "status": "conforming" if len(adrs) >= 5 and len(runbooks) >= 1 else "gap",
        "details": {
            "adr_count": len(adrs),
            "runbook_count": len(runbooks),
            "workflow_templates": len(templates),
            "change_management_active": len(adrs) >= 5,
        },
    }
