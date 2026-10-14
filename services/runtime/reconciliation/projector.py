"""Pure generic projector from canonical reconcile output to ER-2 rows/summary."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

import pandas as pd

from .masking import mask_mapping
from .models import (
    Coverage, Measure, ProjectedRow, ReconciliationProjection,
    ReconciliationSummary, RowMeasureGroup, RowProvenance, SourceRef,
    StepProjection, Unallocated,
)
from .provenance import RowLineage, lineage_rows

STATUSES = ("match", "missing_right", "missing_left", "mismatch")
STATUS_RANK = {status: rank for rank, status in enumerate(STATUSES)}


class ProjectionInputError(ValueError):
    """The structured reconcile result cannot produce an honest projection."""


def _decimal(value: Any) -> Decimal | None:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, bool):
        raise ProjectionInputError("boolean compare value is not numeric")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ProjectionInputError(f"non-numeric compare value: {value!r}") from exc
    if not number.is_finite():
        raise ProjectionInputError("non-finite compare value")
    return number


def _measure(row: pd.Series, name: str) -> Measure:
    left = _decimal(row.get(f"{name}_left"))
    right = _decimal(row.get(f"{name}_right"))
    difference = None if left is None or right is None else left - right
    return Measure(left=left, right=right, difference=difference)


def _sum_measures(frame: pd.DataFrame, fields: list[str]) -> dict[str, Measure]:
    result: dict[str, Measure] = {}
    for field in fields:
        left_values = [_decimal(value) for value in frame[f"{field}_left"]]
        right_values = [_decimal(value) for value in frame[f"{field}_right"]]
        left = sum((value for value in left_values if value is not None), Decimal(0))
        right = sum((value for value in right_values if value is not None), Decimal(0))
        result[field] = Measure(left=left, right=right, difference=left - right)
    return result


def _group(frame: pd.DataFrame, fields: list[str]) -> RowMeasureGroup:
    return RowMeasureGroup(row_count=len(frame), measures=_sum_measures(frame, fields))


def _coverage(expected: Iterable[str] | None, present: Iterable[str]) -> Coverage:
    present_values = sorted({str(value) for value in present})
    if expected is None:
        return Coverage(status="unknown", expected_periods=None,
                        present_periods=present_values, missing_periods=None)
    expected_values = sorted({str(value) for value in expected})
    missing = sorted(set(expected_values) - set(present_values))
    return Coverage(status="partial" if missing else "complete",
                    expected_periods=expected_values, present_periods=present_values,
                    missing_periods=missing)


def _opaque_row_id(step_id: str, status: str, ordinal: int) -> str:
    # Do not hash raw keys: low-cardinality identifiers can be recovered with a
    # dictionary attack. Position is stable for the immutable persisted projection.
    body = json.dumps([step_id, status, ordinal], separators=(",", ":")).encode()
    return hashlib.sha256(body).hexdigest()[:24]


def _public_provenance(lineage: RowLineage) -> RowProvenance:
    return RowProvenance(
        sources=[SourceRef.model_validate(source.public_dict()) for source in lineage.sources],
        matched_count=lineage.matched_count,
        date_range=lineage.date_range,
        truncated=lineage.truncated,
    )


def project_reconciliation(
    *, step_id: str, frame: pd.DataFrame, key_fields: list[str],
    compare_fields: list[str], expected_periods: Iterable[str] | None = None,
    present_periods: Iterable[str] = (),
) -> ReconciliationProjection:
    """Build one deterministic projection; persistence is owned by the service hook."""
    if not step_id or not key_fields or not compare_fields:
        raise ProjectionInputError("step_id, key_fields and compare_fields are required")
    required = {"_match", *key_fields}
    required.update(f"{field}_{side}" for field in compare_fields for side in ("left", "right"))
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ProjectionInputError(f"reconcile result missing columns: {missing}")
    unknown = sorted(set(frame["_match"].dropna().astype(str)) - set(STATUSES))
    if unknown:
        raise ProjectionInputError(f"unknown reconciliation statuses: {unknown}")

    rows: list[ProjectedRow] = []
    for ordinal, (_, row) in enumerate(frame.iterrows()):
        status = str(row["_match"])
        raw_key = {field: row[field] for field in key_fields}
        rows.append(ProjectedRow(
            row_id=_opaque_row_id(step_id, status, ordinal), step_id=step_id,
            key=mask_mapping(raw_key), status=status,
            values={field: _measure(row, field) for field in compare_fields},
            provenance=_public_provenance(lineage_rows(frame)[ordinal]),
        ))
    rows.sort(key=lambda item: (
        STATUS_RANK[item.status],
        json.dumps(item.key, sort_keys=True, default=str), item.row_id,
    ))

    matched = frame[frame["_match"] == "match"]
    missing_right = frame[frame["_match"] == "missing_right"]
    missing_left = frame[frame["_match"] == "missing_left"]
    mismatched = frame[frame["_match"] == "mismatch"]
    summary = ReconciliationSummary(
        totals=_sum_measures(frame, compare_fields), allocated=_group(matched, compare_fields),
        unallocated=Unallocated(left=_group(missing_right, compare_fields),
                                right=_group(missing_left, compare_fields)),
        unexplained_diff=_group(mismatched, compare_fields),
    )
    return ReconciliationProjection(
        reconciliations=[StepProjection(step_id=step_id, summary=summary,
                                        coverage=_coverage(expected_periods, present_periods))],
        rows=rows,
    )


def projection_requested(run_inputs: dict[str, Any] | None) -> bool:
    """Read only the durable run snapshot; absent/malformed options fail closed to off."""
    if not isinstance(run_inputs, dict):
        return False
    options = run_inputs.get("_execution_options")
    return isinstance(options, dict) and options.get("reconciliation_projection") is True
