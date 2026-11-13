"""Standardized event schema for cross-domain orchestration.

All domain lifecycle events inherit from the base Event class which provides
event_id, event_type, schema_version, and tenant fields. Events are Pydantic 2
BaseModels — JSON-serializable, type-safe, and schema-versioned.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class Event(BaseModel):
    """Base event class for all orchestration events."""

    event_id: Annotated[UUID, Field(default_factory=uuid4, description="Unique event identifier")]
    event_type: Annotated[str, Field(default="", description="Auto-populated event type discriminator")]
    schema_version: Annotated[str, Field(default="1.0", description="Schema version for evolution")]
    tenant: Annotated[str, Field(default="ho-agentos", description="Tenant identifier")]

    def model_post_init(self, __context: Any) -> None:
        if not self.event_type:
            object.__setattr__(self, "event_type", self.__class__.__name__)


class RunStarted(Event):
    """Emitted when the executor begins a workflow run."""

    run_id: Annotated[str, Field(min_length=1, description="Unique run identifier")]
    workflow_id: Annotated[str, Field(min_length=1, description="Workflow template ID")]
    domain: Annotated[str, Field(min_length=1, description="Domain that owns this run")]
    initiator: Annotated[str, Field(min_length=1, description="User or system that triggered the run")]
    started_at: Annotated[datetime, Field(description="ISO 8601 timestamp")]
    inputs_summary: Annotated[dict[str, Any], Field(default_factory=dict, description="Summary of run inputs")]

    model_config = {"json_schema_extra": {"examples": [{"run_id": "run-001", "workflow_id": "finance.tax_reconciliation.v1", "domain": "finance", "initiator": "user@frt.vn", "started_at": "2026-05-17T22:00:00Z", "inputs_summary": {"period": "2026-04"}}]}}


class StepCompleted(Event):
    """Emitted when a workflow step finishes execution."""

    run_id: Annotated[str, Field(min_length=1)]
    step_id: Annotated[str, Field(min_length=1, description="Step identifier within the workflow")]
    step_type: Annotated[str, Field(min_length=1, description="Type: activity, approval, worker")]
    status: Annotated[str, Field(min_length=1, description="completed | failed | skipped")]
    started_at: Annotated[datetime, Field(description="Step start time")]
    finished_at: Annotated[datetime, Field(description="Step finish time")]
    outputs_summary: Annotated[dict[str, Any], Field(default_factory=dict)]
    worker_id: Annotated[str | None, Field(default=None, description="Worker that executed, if applicable")]

    model_config = {"json_schema_extra": {"examples": [{"run_id": "run-001", "step_id": "step-fetch-data", "step_type": "activity", "status": "completed", "started_at": "2026-05-17T22:00:00Z", "finished_at": "2026-05-17T22:01:30Z", "outputs_summary": {"rows": 150}, "worker_id": None}]}}


class ApprovalRequested(Event):
    """Emitted when a human approval gate is reached."""

    run_id: Annotated[str, Field(min_length=1)]
    approval_id: Annotated[str, Field(min_length=1, description="Unique approval request ID")]
    role: Annotated[str, Field(min_length=1, description="Role required to approve")]
    payload_summary: Annotated[dict[str, Any], Field(default_factory=dict)]
    requested_at: Annotated[datetime, Field(description="When approval was requested")]

    model_config = {"json_schema_extra": {"examples": [{"run_id": "run-001", "approval_id": "apr-001", "role": "finance_manager", "payload_summary": {"anomalies": 3}, "requested_at": "2026-05-17T22:02:00Z"}]}}


class ApprovalDecided(Event):
    """Emitted when an approver acts on a request."""

    run_id: Annotated[str, Field(min_length=1)]
    approval_id: Annotated[str, Field(min_length=1)]
    decided_by: Annotated[str, Field(min_length=1, description="User who decided")]
    status: Annotated[str, Field(min_length=1, description="approved | rejected")]
    comment: Annotated[str, Field(default="", description="Optional comment")]
    decided_at: Annotated[datetime, Field(description="Decision timestamp")]

    model_config = {"json_schema_extra": {"examples": [{"run_id": "run-001", "approval_id": "apr-001", "decided_by": "manager@frt.vn", "status": "approved", "comment": "Looks good", "decided_at": "2026-05-17T22:05:00Z"}]}}


class RunFinished(Event):
    """Emitted when a run completes (success or failure)."""

    run_id: Annotated[str, Field(min_length=1)]
    status: Annotated[str, Field(min_length=1, description="succeeded | failed | cancelled")]
    finished_at: Annotated[datetime, Field(description="Completion timestamp")]
    error: Annotated[str | None, Field(default=None, description="Error message if failed")]

    model_config = {"json_schema_extra": {"examples": [{"run_id": "run-001", "status": "succeeded", "finished_at": "2026-05-17T22:10:00Z", "error": None}]}}


class ArtifactReady(Event):
    """Emitted when an output artifact is produced."""

    run_id: Annotated[str, Field(min_length=1)]
    artifact_id: Annotated[str, Field(min_length=1)]
    name: Annotated[str, Field(min_length=1, description="Human-readable artifact name")]
    path: Annotated[str, Field(min_length=1, description="Storage path (local or S3)")]
    size: Annotated[int, Field(ge=0, description="Size in bytes")]
    content_type: Annotated[str, Field(min_length=1, description="MIME type")]
    created_at: Annotated[datetime, Field(description="Creation timestamp")]

    model_config = {"json_schema_extra": {"examples": [{"run_id": "run-001", "artifact_id": "art-001", "name": "reconciliation_report.xlsx", "path": "/artifacts/run-001/report.xlsx", "size": 45000, "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "created_at": "2026-05-17T22:09:00Z"}]}}
