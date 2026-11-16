"""Workflow DSL v1/v2 — pydantic models + loader.

The DSL is JSON; see ``templates/finance.tax_reconciliation.v1.json``.
v2 adds: capability, candidate_workers, depends_on per step.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator

_CAPABILITY_RE = re.compile(r"^[a-z_]+\.[a-z_]+$")


class ValidationError(Exception):
    """DSL validation error."""


class WorkflowDefinitionError(Exception):
    """Raised when a workflow definition has structural errors (e.g. cycles)."""


StepType = Literal["transform", "rules", "reconcile", "report", "approval", "action", "noop", "fetch", "governance_gate", "ai_generated", "activity", "handoff"]


class WorkflowInput(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str
    type: str
    required: bool = False
    default: Any | None = None
    description: str | None = None


class ApprovalBranch(BaseModel):
    model_config = ConfigDict(extra="allow")
    activity: str
    inputs: dict[str, Any] = Field(default_factory=dict)
    capability: str | None = None


class WorkflowStep(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    type: StepType
    title: str | None = None
    activity: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: list[str] = Field(default_factory=list)
    # Approval-specific
    approver_role: str | None = None
    guard: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    on_approve: ApprovalBranch | None = None
    on_reject: ApprovalBranch | None = None
    # Steps that run when this approval is REJECTED (GitLab #2149) — ordinary steps that
    # depend on it; every other pending step is skipped. See ``reject_steps``.
    on_reject_steps: list[str] | None = None
    # Governance-policy enforcement: an approval/governance_gate step may declare
    # an expression resolved against ctx to a monetary amount, which the platform
    # thresholds (auto_approve_below / escalation_threshold) act on. Absent/
    # non-numeric → None (thresholds don't apply; quorum still does).
    amount_expr: str | None = None
    # v2 fields
    capability: str | None = None
    candidate_workers: list[str] | None = None
    depends_on: list[str] | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    # Run this step once per item of a list (``step_for_each``, factory S1c-data).
    for_each: dict[str, Any] | None = None
    # governance_gate fields
    policy: str | None = None
    action: str | None = None

    @field_validator("capability")
    @classmethod
    def validate_capability(cls, v: str | None) -> str | None:
        if v is not None and not _CAPABILITY_RE.match(v):
            raise ValidationError(
                f"capability '{v}' must match pattern '^[a-z_]+\\.[a-z_]+$'"
            )
        return v


class WorkflowPermissions(BaseModel):
    run: list[str] = Field(default_factory=list)
    approve: list[str] = Field(default_factory=list)
    view: list[str] = Field(default_factory=list)


class WorkflowDefinition(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    name: str
    version: str = "1.0.0"
    description: str | None = None
    domain: str | None = None
    owner_role: str | None = None
    approver_role: str | None = None
    inputs: list[WorkflowInput] = Field(default_factory=list)
    steps: list[WorkflowStep]
    permissions: WorkflowPermissions = Field(default_factory=WorkflowPermissions)
    based_on: str | None = None

    @model_validator(mode="after")
    def validate_depends_on(self) -> "WorkflowDefinition":
        """Validate depends_on references exist and detect cycles."""
        step_ids = {s.id for s in self.steps}
        # Check dangling references
        for step in self.steps:
            if step.depends_on:
                for dep in step.depends_on:
                    if dep not in step_ids:
                        raise ValidationError(
                            f"Step '{step.id}' depends_on '{dep}' which does not exist in template"
                        )
        from .reject_steps import validate_reject_steps

        problems = validate_reject_steps(self.steps)
        if problems:
            raise ValidationError("; ".join(problems))
        # Cycle detection via Kahn's algorithm
        graph: dict[str, list[str]] = {s.id: [] for s in self.steps}
        in_degree: dict[str, int] = {s.id: 0 for s in self.steps}
        for step in self.steps:
            if step.depends_on:
                for dep in step.depends_on:
                    graph[dep].append(step.id)
                    in_degree[step.id] += 1
        queue = [n for n, d in in_degree.items() if d == 0]
        visited = 0
        while queue:
            node = queue.pop(0)
            visited += 1
            for child in graph[node]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    queue.append(child)
        if visited < len(step_ids):
            cycle_nodes = [n for n, d in in_degree.items() if d > 0]
            raise ValidationError(
                f"cycle detected: {' -> '.join(cycle_nodes)}"
            )
        return self


def parse_workflow(data: dict) -> WorkflowDefinition:
    return WorkflowDefinition.model_validate(data)


def load_workflow(path: str | Path) -> WorkflowDefinition:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse_workflow(raw)
