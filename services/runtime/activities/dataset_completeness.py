"""Pure completeness-envelope and calendar-date helpers."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from typing import Any

from .source_coverage import coverage_range


def expected_dates(start: date, end: date) -> list[date]:
    if start > end:
        raise ValueError("DATASET_FETCH_ENVELOPE_INVALID: requested_start is after requested_end")
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def _as_date(value: Any, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"DATASET_FETCH_ENVELOPE_INVALID: {field} must be an ISO calendar date"
        ) from exc


def build_fetch_envelope(
    ctx: dict, config: dict, *, dataset_id: str, portal: str, fetch_receipt: dict,
) -> dict:
    """Build server-owned coverage evidence from a completed source receipt.

    The observed payload rows are deliberately not consulted: an empty successful
    fetch still covers its requested dates, while a partial response must never make
    its returned dates look like the requested range.
    """
    run_id = str(ctx.get("run_id") or "").strip()
    # Registered production + trial paths always carry the real node id. The local
    # legacy executor predates that context field; dataset_id still separates sinks.
    step_id = str(ctx.get("task_id") or "dataset_store").strip()
    if not run_id:
        raise ValueError(
            "DATASET_FETCH_ENVELOPE_INVALID: run_id is required"
        )
    tenant_id = str(ctx.get("vars", {}).get("chain") or "").strip()
    if not tenant_id or tenant_id == "default":
        # Fail loud early, symmetric with dataset_register/dataset_persist — never seed
        # coverage evidence under an empty/'default' tenant (rely on FK as last resort).
        raise ValueError(
            "DATASET_FETCH_ENVELOPE_INVALID: a non-default run tenant is required"
        )
    start_value, end_value = coverage_range(config, fetch_receipt)
    start = _as_date(start_value, "requested_start")
    end = _as_date(end_value, "requested_end")
    expected_dates(start, end)
    identity = json.dumps(
        [run_id, step_id, dataset_id], ensure_ascii=False, separators=(",", ":")
    )
    fetch_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return {
        "fetch_id": fetch_id,
        "tenant_id": tenant_id,
        "dataset_id": dataset_id,
        "portal": portal,
        "workflow_id": ctx.get("vars", {}).get("workflow_id"),
        "run_id": run_id,
        "step_id": step_id,
        "requested_start": start,
        "requested_end": end,
        "source_receipt": fetch_receipt,
    }


def incomplete_error(dataset_id: str, start: date, end: date, missing: list[date]) -> ValueError:
    detail = {
        "code": "DATASET_PERIOD_INCOMPLETE",
        "dataset_id": dataset_id,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "missing_dates": [value.isoformat() for value in missing],
    }
    return ValueError(
        "DATASET_PERIOD_INCOMPLETE: "
        + json.dumps(detail, ensure_ascii=False, separators=(",", ":"))
    )


__all__ = ["build_fetch_envelope", "expected_dates", "incomplete_error"]
