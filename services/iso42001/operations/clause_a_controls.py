"""Clause A — Annex A Controls.

Collects evidence for Annex A control implementation:
- Statement of Applicability maintained
- Controls mapped and implemented
- Security controls active (OWASP, MAESTRO)
"""

from __future__ import annotations

import datetime
import pathlib

_SOA = pathlib.Path("docs/governance/statement-of-applicability.md")
_OWASP = pathlib.Path("docs/security/owasp-agentic-mapping.md")
_MAESTRO = pathlib.Path("docs/security/maestro-threat-model.md")


def collect_evidence() -> dict:
    """Return structured evidence for Annex A controls."""
    soa_exists = _SOA.exists()
    owasp_exists = _OWASP.exists()
    maestro_exists = _MAESTRO.exists()
    controls_implemented = 0
    if soa_exists:
        content = _SOA.read_text(encoding="utf-8")
        controls_implemented = content.count("| Yes |")
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "evidence_type": "annex_a_controls",
        "source": "clause_a_controls",
        "status": "conforming" if soa_exists and controls_implemented >= 10 else "gap",
        "details": {
            "soa_maintained": soa_exists,
            "controls_applicable": controls_implemented,
            "owasp_mapping": owasp_exists,
            "maestro_threat_model": maestro_exists,
        },
    }
