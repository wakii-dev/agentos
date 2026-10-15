"""Canonical RFC 9457-compatible error models."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ErrorCategory(StrEnum):
    VALIDATION = "validation"
    WORKFLOW_CONTRACT = "workflow_contract"
    PERMISSION = "permission"
    CONFIGURATION = "configuration"
    DEPENDENCY = "dependency"
    CONFLICT = "conflict"
    SYSTEM = "system"


class ErrorLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: str = Field(min_length=1)
    phase: str | None = None
    resource_id: str | None = None
    skill_id: str | None = None
    operation_id: str | None = None
    field: str | None = None
    json_pointer: str | None = None


class ErrorContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phase_label: str | None = None
    skill_name: str | None = None
    step_name: str | None = None
    step_task: str | None = None


class ErrorResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detail: str = Field(min_length=1)


class ValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    detail: str = Field(min_length=1)
    pointer: str | None = None
    location: ErrorLocation | None = None
    context: ErrorContext | None = None
    resolution: ErrorResolution | None = None


class ProblemDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(pattern=r"^/problems/[a-z0-9-]+$")
    title: str = Field(min_length=1)
    status: int = Field(ge=400, le=599)
    detail: str = Field(min_length=1)
    instance: str = Field(pattern=r"^/problem-instances/[A-Za-z0-9_-]+$")
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    category: ErrorCategory
    location: ErrorLocation | None = None
    context: ErrorContext | None = None
    resolution: ErrorResolution | None = None
    retryable: bool
    trace_id: str = Field(min_length=1)
    errors: list[ValidationIssue] | None = None
