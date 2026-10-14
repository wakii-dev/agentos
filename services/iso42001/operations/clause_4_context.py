"""Clause 4 — Context of the Organization.

Collects evidence that the organization has identified:
- Internal/external issues relevant to AI systems
- Interested parties and their requirements
- Scope of the AIMS
"""

from __future__ import annotations

import datetime
import pathlib

_GOVERNANCE_DIR = pathlib.Path("docs/governance")
_REQUIRED_DOCS = [
    "ai-policy.md",
    "risk-register.md",
    "statement-of-applicability.md",
]


def collect_evidence() -> dict:
    """Return structured evidence for Clause 4."""
    docs_present = [
        d for d in _REQUIRED_DOCS if (_GOVERNANCE_DIR / d).exists()
    ]
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "evidence_type": "context_of_organization",
        "source": "clause_4_context",
        "status": "conforming" if len(docs_present) == len(_REQUIRED_DOCS) else "gap",
        "details": {
            "required_docs": _REQUIRED_DOCS,
            "present": docs_present,
            "scope_defined": (_GOVERNANCE_DIR / "ai-policy.md").exists(),
        },
    }
