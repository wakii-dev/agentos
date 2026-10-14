"""Database operations for immutable dataset fetch coverage."""
from __future__ import annotations

import json
from typing import Any

from ._db_uow import activity_connection


_IDENTITY_FIELDS = (
    "tenant_id", "dataset_id", "portal", "workflow_id", "run_id", "step_id",
    "requested_start", "requested_end",
)


def begin_fetch(ctx: dict, store: Any, envelope: dict) -> dict | None:
    """Create/recover a running fetch; return a committed receipt on retry."""
    with activity_connection(ctx, store) as connection:
        store._exec(
            connection,
            "INSERT INTO domain.dataset_fetch_runs "
            "(fetch_id, tenant_id, dataset_id, portal, workflow_id, run_id, step_id, "
            " requested_start, requested_end, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'running') "
            "ON CONFLICT (fetch_id) DO NOTHING",
            tuple(envelope[field] for field in ("fetch_id", *_IDENTITY_FIELDS)),
        )
        row = store._fetchone(
            connection,
            "SELECT tenant_id, dataset_id, portal, workflow_id, run_id, step_id, requested_start, "
            "requested_end, status, receipt FROM domain.dataset_fetch_runs "
            "WHERE fetch_id = ?",
            (envelope["fetch_id"],),
        )
        if not row or any(row.get(field) != envelope[field] for field in _IDENTITY_FIELDS):
            raise ValueError(
                "DATASET_FETCH_ID_CONFLICT: fetch identity does not match its stored envelope"
            )
        if row["status"] == "complete":
            receipt = row.get("receipt")
            if isinstance(receipt, str):
                receipt = json.loads(receipt)
            if not isinstance(receipt, dict):
                raise RuntimeError("dataset fetch is complete but its receipt is missing")
            return receipt
    return None


def lock_fetch(store: Any, connection: Any, envelope: dict) -> dict | None:
    row = store._fetchone(
        connection,
        "SELECT status, receipt FROM domain.dataset_fetch_runs "
        "WHERE fetch_id = ? FOR UPDATE",
        (envelope["fetch_id"],),
    )
    if not row:
        raise RuntimeError("dataset fetch header disappeared before persistence")
    if row["status"] == "complete":
        receipt = row.get("receipt")
        if isinstance(receipt, str):
            receipt = json.loads(receipt)
        return receipt if isinstance(receipt, dict) else None
    return None


def complete_fetch(
    store: Any, connection: Any, envelope: dict, daily: list[dict], receipt: dict,
) -> None:
    for item in daily:
        store._exec(
            connection,
            "INSERT INTO domain.dataset_date_coverage "
            "(tenant_id, dataset_id, business_date, fetch_id, rows_fetched, "
            " rows_inserted, rows_updated, rows_noop, rows_deduped) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                envelope["tenant_id"], envelope["dataset_id"], item["business_date"],
                envelope["fetch_id"], item["rows_fetched"], item["rows_inserted"],
                item["rows_updated"], item["rows_noop"], item["rows_deduped"],
            ),
        )
    store._exec(
        connection,
        "UPDATE domain.dataset_fetch_runs SET status = 'complete', receipt = ?::jsonb, "
        "completed_at = NOW(), failure_code = NULL, failed_at = NULL WHERE fetch_id = ?",
        (json.dumps(receipt, ensure_ascii=False, default=str), envelope["fetch_id"]),
    )


def mark_fetch_failed(ctx: dict, store: Any, fetch_id: str, error_code: str) -> None:
    if ctx.get("activity_uow") is not None:
        return
    with activity_connection(ctx, store) as connection:
        store._exec(
            connection,
            "UPDATE domain.dataset_fetch_runs SET status = 'failed', failure_code = ?, "
            "failed_at = NOW() WHERE fetch_id = ? AND status <> 'complete'",
            (error_code[:200], fetch_id),
        )


__all__ = ["begin_fetch", "complete_fetch", "lock_fetch", "mark_fetch_failed"]
