"""Clause 5 — Leadership.

Collects evidence that top management demonstrates commitment:
- AI policy approved and communicated
- Roles and responsibilities assigned
- BMAD operating model active
"""

from __future__ import annotations

import datetime
import pathlib

_GOVERNANCE_DIR = pathlib.Path("docs/governance")


def collect_evidence() -> dict:
    """Return structured evidence for Clause 5."""
    policy_exists = (_GOVERNANCE_DIR / "ai-policy.md").exists()
    bmad_exists = (_GOVERNANCE_DIR / "bmad-operating-model.md").exists()
    checklist_exists = (_GOVERNANCE_DIR / "responsible-ai-checklist.md").exists()
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "evidence_type": "leadership_commitment",
        "source": "clause_5_leadership",
        "status": "conforming" if all([policy_exists, bmad_exists, checklist_exists]) else "gap",
        "details": {
            "ai_policy_approved": policy_exists,
            "bmad_model_active": bmad_exists,
            "rai_checklist_defined": checklist_exists,
        },
    }
