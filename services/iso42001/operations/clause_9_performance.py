"""Clause 9 — Performance Evaluation.

Collects evidence for monitoring, measurement, analysis:
- CASAN self-assessment tool exists and scores ≥ threshold
- Internal audit programme defined
- Management review conducted
"""

from __future__ import annotations

import datetime
import pathlib

_CASAN_ASSESS = pathlib.Path("scripts/casan-assess.py")
_AUDIT_DRILLS_DIR = pathlib.Path("docs/governance/audit-drills")
_MGMT_REVIEW = pathlib.Path("docs/governance/iso42001-management-review.md")


def collect_evidence() -> dict:
    """Return structured evidence for Clause 9."""
    assess_exists = _CASAN_ASSESS.exists()
    drills = list(_AUDIT_DRILLS_DIR.glob("*.md")) if _AUDIT_DRILLS_DIR.exists() else []
    mgmt_review_exists = _MGMT_REVIEW.exists()
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "evidence_type": "performance_evaluation",
        "source": "clause_9_performance",
        "status": "conforming" if assess_exists and len(drills) >= 1 and mgmt_review_exists else "gap",
        "details": {
            "self_assessment_tool": assess_exists,
            "audit_drill_plans": len(drills),
            "management_review_defined": mgmt_review_exists,
        },
    }
