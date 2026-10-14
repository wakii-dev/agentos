"""EU AI Act Serious Incident Reporting (Article 73).

Implements severity classification and deadline tracking for mandatory
incident reporting to market surveillance authorities.

Deadlines per Article 73(4):
- Standard: 15 calendar days from awareness
- Widespread infringement: 2 calendar days
- Critical infrastructure: 10 calendar days
"""

from __future__ import annotations

import datetime
import pathlib
from dataclasses import dataclass, field
from enum import Enum
from uuid import uuid4


class IncidentSeverity(str, Enum):
    """Severity classification per Article 73."""

    CRITICAL_INFRASTRUCTURE = "critical_infrastructure"  # 10 days
    WIDESPREAD_INFRINGEMENT = "widespread_infringement"  # 2 days
    STANDARD = "standard"  # 15 days


_DEADLINE_DAYS = {
    IncidentSeverity.CRITICAL_INFRASTRUCTURE: 10,
    IncidentSeverity.WIDESPREAD_INFRINGEMENT: 2,
    IncidentSeverity.STANDARD: 15,
}


@dataclass
class SeriousIncident:
    """A serious incident per EU AI Act Article 73."""

    incident_id: str = field(default_factory=lambda: f"SI-{uuid4().hex[:8].upper()}")
    workflow_id: str = ""
    severity: IncidentSeverity = IncidentSeverity.STANDARD
    description: str = ""
    impact: str = ""
    affected_persons: int = 0
    detected_at: datetime.datetime = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    reported_at: datetime.datetime | None = None
    status: str = "open"  # open | reported | closed

    @property
    def deadline(self) -> datetime.datetime:
        """Calculate reporting deadline based on severity."""
        days = _DEADLINE_DAYS[self.severity]
        return self.detected_at + datetime.timedelta(days=days)

    @property
    def days_remaining(self) -> int:
        """Days remaining until reporting deadline."""
        now = datetime.datetime.now(datetime.timezone.utc)
        delta = self.deadline - now
        return max(0, delta.days)

    @property
    def is_overdue(self) -> bool:
        """Whether the reporting deadline has passed."""
        return datetime.datetime.now(datetime.timezone.utc) > self.deadline


def classify_severity(
    *,
    affects_critical_infrastructure: bool = False,
    widespread: bool = False,
    affected_persons: int = 0,
) -> IncidentSeverity:
    """Classify incident severity based on characteristics."""
    if widespread or affected_persons > 1000:
        return IncidentSeverity.WIDESPREAD_INFRINGEMENT
    if affects_critical_infrastructure:
        return IncidentSeverity.CRITICAL_INFRASTRUCTURE
    return IncidentSeverity.STANDARD


def generate_incident_report(incident: SeriousIncident) -> str:
    """Generate markdown report for a serious incident (Annex format)."""
    report = f"""# Serious Incident Report — {incident.incident_id}

> **Status:** {incident.status}
> **Severity:** {incident.severity.value}
> **Reporting Deadline:** {incident.deadline.strftime('%Y-%m-%d')} ({incident.days_remaining} days remaining)
> **Generated:** {datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}

## 1. Identification

| Field | Value |
|-------|-------|
| Incident ID | {incident.incident_id} |
| AI System (Workflow) | {incident.workflow_id} |
| Detected At | {incident.detected_at.strftime('%Y-%m-%dT%H:%M:%SZ')} |
| Reported At | {incident.reported_at.strftime('%Y-%m-%dT%H:%M:%SZ') if incident.reported_at else 'PENDING'} |
| Affected Persons | {incident.affected_persons} |

## 2. Description

{incident.description}

## 3. Impact Assessment

{incident.impact}

## 4. Severity Classification

- **Category:** {incident.severity.value}
- **Deadline:** {_DEADLINE_DAYS[incident.severity]} calendar days from detection
- **Legal basis:** Article 73(4) EU AI Act

## 5. Corrective Actions

`[DEFERRED-HUMAN]` — To be completed by incident response team.

## 6. Preventive Measures

`[DEFERRED-HUMAN]` — Root cause analysis and prevention plan.

## 7. Communication to Affected Persons

`[DEFERRED-HUMAN]` — Per Article 73(5), affected persons must be informed.
"""
    return report


def save_incident_report(incident: SeriousIncident) -> pathlib.Path:
    """Save incident report to docs/eu_ai_act/serious-incidents/."""
    report_dir = pathlib.Path("docs/eu_ai_act/serious-incidents")
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"{incident.incident_id}.md"
    path.write_text(generate_incident_report(incident), encoding="utf-8")
    return path
