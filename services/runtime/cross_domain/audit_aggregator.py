"""Cross-domain audit trail aggregation.

Joins per-domain audit-log events into a unified cross-domain run trace.
Plugs into existing services/runtime/store.py audit log pattern.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


class AuditEntry(BaseModel):
    """Single audit entry from a domain step execution."""

    run_id: str
    step_id: str
    domain: str
    action: str
    timestamp: datetime
    tenant_id: str = ""
    actor: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
    status: str = "completed"


class CrossDomainAuditTrail(BaseModel):
    """Aggregated audit trail for a cross-domain workflow run."""

    workflow_run_id: str
    workflow_name: str = ""
    tenant_id: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None
    domains_involved: list[str] = Field(default_factory=list)
    entries: list[AuditEntry] = Field(default_factory=list)
    status: str = "running"
    total_steps: int = 0
    completed_steps: int = 0
    failed_steps: int = 0


class AuditAggregator:
    """Aggregates per-domain audit events into unified cross-domain traces."""

    def __init__(self) -> None:
        self._trails: dict[str, CrossDomainAuditTrail] = {}

    def start_trail(
        self, workflow_run_id: str, *, workflow_name: str = "", tenant_id: str = ""
    ) -> CrossDomainAuditTrail:
        """Start a new cross-domain audit trail."""
        trail = CrossDomainAuditTrail(
            workflow_run_id=workflow_run_id,
            workflow_name=workflow_name,
            tenant_id=tenant_id,
            started_at=datetime.now(_TZ),
            status="running",
        )
        self._trails[workflow_run_id] = trail
        return trail

    def record(
        self,
        workflow_run_id: str,
        *,
        step_id: str,
        domain: str,
        action: str,
        actor: str = "",
        details: dict[str, Any] | None = None,
        status: str = "completed",
    ) -> AuditEntry:
        """Record an audit entry for a domain step."""
        trail = self._trails.get(workflow_run_id)
        if not trail:
            trail = self.start_trail(workflow_run_id)

        entry = AuditEntry(
            run_id=workflow_run_id,
            step_id=step_id,
            domain=domain,
            action=action,
            timestamp=datetime.now(_TZ),
            tenant_id=trail.tenant_id,
            actor=actor,
            details=details or {},
            status=status,
        )
        trail.entries.append(entry)
        if domain not in trail.domains_involved:
            trail.domains_involved.append(domain)
        trail.total_steps += 1
        if status == "completed":
            trail.completed_steps += 1
        elif status == "failed":
            trail.failed_steps += 1
        return entry

    def finish_trail(self, workflow_run_id: str, *, status: str = "completed") -> CrossDomainAuditTrail | None:
        """Mark a trail as finished."""
        trail = self._trails.get(workflow_run_id)
        if trail:
            trail.finished_at = datetime.now(_TZ)
            trail.status = status
        return trail

    def get_trail(self, workflow_run_id: str) -> CrossDomainAuditTrail | None:
        """Retrieve a trail by run ID."""
        return self._trails.get(workflow_run_id)

    def get_trails_for_tenant(self, tenant_id: str) -> list[CrossDomainAuditTrail]:
        """Get all trails for a tenant (per-tenant isolation)."""
        return [t for t in self._trails.values() if t.tenant_id == tenant_id]
