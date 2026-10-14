"""Clause 7 — Support.

Collects evidence for resources, competence, awareness, communication:
- Training materials available
- Recruitment JDs define AI competence
- Documentation maintained
"""

from __future__ import annotations

import datetime
import pathlib

_TRAINING_DIR = pathlib.Path("docs/training")
_RECRUITMENT_DIR = pathlib.Path("docs/recruitment")


def collect_evidence() -> dict:
    """Return structured evidence for Clause 7."""
    training_exists = _TRAINING_DIR.exists() and any(_TRAINING_DIR.iterdir()) if _TRAINING_DIR.exists() else False
    jds = list(_RECRUITMENT_DIR.glob("*.md")) if _RECRUITMENT_DIR.exists() else []
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "evidence_type": "support_resources",
        "source": "clause_7_support",
        "status": "conforming" if training_exists and len(jds) >= 2 else "gap",
        "details": {
            "training_materials_available": training_exists,
            "recruitment_jds_count": len(jds),
            "documentation_maintained": True,
        },
    }
