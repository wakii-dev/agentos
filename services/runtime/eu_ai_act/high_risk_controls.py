"""EU AI Act High-Risk Controls (Articles 9-15).

Each control evaluates a workflow's compliance status and returns structured
evidence following the same pattern as services/iso42001/operations/.
"""

from __future__ import annotations

import datetime
import pathlib
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ControlEvidence:
    """Evidence for a single high-risk control evaluation."""

    control_id: str
    control_name: str
    status: str  # "conforming" | "partial" | "gap"
    evidence_refs: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    evaluated_at: str = field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())


_RISK_REGISTER = pathlib.Path("docs/governance/risk-register.md")
_AI_POLICY = pathlib.Path("docs/governance/ai-policy.md")
_SOA = pathlib.Path("docs/governance/statement-of-applicability.md")
_OWASP = pathlib.Path("docs/security/owasp-agentic-mapping.md")
_MAESTRO = pathlib.Path("docs/security/maestro-threat-model.md")
_OBSERVABILITY = pathlib.Path("services/runtime/worker_observability.py")
_HITL = pathlib.Path("services/runtime/bus.py")
_INCIDENT_RESPONSE = pathlib.Path("docs/governance/incident-response.md")


def evaluate_risk_management(workflow_id: str) -> ControlEvidence:
    """Article 9 — Risk management system."""
    refs: list[str] = []
    gaps: list[str] = []
    if _RISK_REGISTER.exists():
        refs.append(str(_RISK_REGISTER))
    else:
        gaps.append("Risk register not found")
    if _AI_POLICY.exists():
        refs.append(str(_AI_POLICY))
    else:
        gaps.append("AI policy not found")
    status = "conforming" if not gaps else ("partial" if refs else "gap")
    return ControlEvidence(
        control_id="art9_risk_management",
        control_name="Risk Management System",
        status=status,
        evidence_refs=refs,
        gaps=gaps,
    )


def evaluate_data_governance(workflow_id: str) -> ControlEvidence:
    """Article 10 — Data and data governance."""
    refs: list[str] = []
    gaps: list[str] = []
    template_path = pathlib.Path(f"templates/{workflow_id}.json")
    if template_path.exists():
        refs.append(str(template_path))
    else:
        gaps.append(f"Workflow template not found: {workflow_id}")
    # Check for data standards documentation
    data_standards = pathlib.Path("docs/architecture/data-standards.md")
    if data_standards.exists():
        refs.append(str(data_standards))
    status = "conforming" if not gaps else ("partial" if refs else "gap")
    return ControlEvidence(
        control_id="art10_data_governance",
        control_name="Data and Data Governance",
        status=status,
        evidence_refs=refs,
        gaps=gaps,
    )


def evaluate_technical_documentation(workflow_id: str) -> ControlEvidence:
    """Article 11 — Technical documentation."""
    refs: list[str] = []
    gaps: list[str] = []
    tech_doc = pathlib.Path(f"docs/eu_ai_act/tech-docs/{workflow_id}.md")
    if tech_doc.exists():
        refs.append(str(tech_doc))
    else:
        gaps.append(f"Annex IV technical documentation not generated for {workflow_id}")
    status = "conforming" if not gaps else "gap"
    return ControlEvidence(
        control_id="art11_technical_documentation",
        control_name="Technical Documentation",
        status=status,
        evidence_refs=refs,
        gaps=gaps,
    )


def evaluate_record_keeping(workflow_id: str) -> ControlEvidence:
    """Article 12 — Record-keeping (logging)."""
    refs: list[str] = []
    gaps: list[str] = []
    if _OBSERVABILITY.exists():
        refs.append(str(_OBSERVABILITY))
    else:
        gaps.append("Worker observability module not found")
    status = "conforming" if not gaps else "gap"
    return ControlEvidence(
        control_id="art12_record_keeping",
        control_name="Record-keeping",
        status=status,
        evidence_refs=refs,
        gaps=gaps,
    )


def evaluate_transparency(workflow_id: str) -> ControlEvidence:
    """Article 13 — Transparency and provision of information to deployers."""
    refs: list[str] = []
    gaps: list[str] = []
    system_card = pathlib.Path(f"docs/ai-system-cards/{workflow_id}.md")
    if system_card.exists():
        refs.append(str(system_card))
    else:
        gaps.append(f"AI system card not found for {workflow_id}")
    status = "conforming" if not gaps else "gap"
    return ControlEvidence(
        control_id="art13_transparency",
        control_name="Transparency to Deployers",
        status=status,
        evidence_refs=refs,
        gaps=gaps,
    )


def evaluate_human_oversight(workflow_id: str) -> ControlEvidence:
    """Article 14 — Human oversight."""
    refs: list[str] = []
    gaps: list[str] = []
    if _HITL.exists():
        refs.append(str(_HITL))
    else:
        gaps.append("HITL approval bus not found")
    oversight_module = pathlib.Path("services/runtime/eu_ai_act/human_oversight.py")
    if oversight_module.exists():
        refs.append(str(oversight_module))
    status = "conforming" if not gaps else ("partial" if refs else "gap")
    return ControlEvidence(
        control_id="art14_human_oversight",
        control_name="Human Oversight",
        status=status,
        evidence_refs=refs,
        gaps=gaps,
    )


def evaluate_accuracy_robustness_cybersecurity(workflow_id: str) -> ControlEvidence:
    """Article 15 — Accuracy, robustness and cybersecurity."""
    refs: list[str] = []
    gaps: list[str] = []
    if _OWASP.exists():
        refs.append(str(_OWASP))
    if _MAESTRO.exists():
        refs.append(str(_MAESTRO))
    if not refs:
        gaps.append("Security threat models not found")
    status = "conforming" if not gaps else "gap"
    return ControlEvidence(
        control_id="art15_accuracy_robustness_cybersecurity",
        control_name="Accuracy, Robustness and Cybersecurity",
        status=status,
        evidence_refs=refs,
        gaps=gaps,
    )


# Registry of all high-risk controls
ALL_CONTROLS: dict[str, Any] = {
    "risk_management_system": evaluate_risk_management,
    "data_governance": evaluate_data_governance,
    "technical_documentation": evaluate_technical_documentation,
    "record_keeping": evaluate_record_keeping,
    "transparency_to_deployers": evaluate_transparency,
    "human_oversight": evaluate_human_oversight,
    "accuracy_robustness_cybersecurity": evaluate_accuracy_robustness_cybersecurity,
}


def evaluate_all_controls(workflow_id: str) -> list[ControlEvidence]:
    """Evaluate all Article 9-15 controls for a workflow."""
    return [fn(workflow_id) for fn in ALL_CONTROLS.values()]
