"""Versioned, typed contracts for the ER-2 read model."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Measure(StrictModel):
    left: Decimal | None = None
    right: Decimal | None = None
    difference: Decimal | None = None


class RowMeasureGroup(StrictModel):
    row_count: int = Field(ge=0)
    measures: dict[str, Measure]


class Unallocated(StrictModel):
    left: RowMeasureGroup
    right: RowMeasureGroup


class ReconciliationSummary(StrictModel):
    totals: dict[str, Measure]
    allocated: RowMeasureGroup
    unallocated: Unallocated
    unexplained_diff: RowMeasureGroup


class Coverage(StrictModel):
    status: Literal["complete", "partial", "unknown"]
    expected_periods: list[str] | None
    present_periods: list[str]
    missing_periods: list[str] | None


class SourceRef(StrictModel):
    source_id: str
    source_file: str | None = None
    sheet: str | None = None
    row_number: int | None = Field(default=None, ge=1)


class RowProvenance(StrictModel):
    sources: list[SourceRef]
    matched_count: int = Field(ge=0)
    date_range: tuple[str, str] | None = None
    truncated: bool = False


class ProjectedRow(StrictModel):
    row_id: str
    step_id: str
    key: dict[str, Any]
    status: Literal["match", "missing_left", "missing_right", "mismatch"]
    values: dict[str, Measure]
    provenance: RowProvenance


class StepProjection(StrictModel):
    step_id: str
    summary: ReconciliationSummary
    coverage: Coverage


class ReconciliationProjection(StrictModel):
    schema_version: Literal[1] = 1
    projection_status: Literal["ready"] = "ready"
    reconciliations: list[StepProjection]
    rows: list[ProjectedRow]


class NotAvailableProjection(StrictModel):
    schema_version: Literal[1] = 1
    projection_status: Literal["not_available"] = "not_available"
    reason: Literal["not_requested", "legacy_run", "no_reconciliation"]
