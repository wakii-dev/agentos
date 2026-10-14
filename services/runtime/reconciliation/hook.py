"""Activity-side ER-2 projection hook.

Call this after the interpreter returns live ``op_outputs`` and before JSON-safe
transport. It performs I/O, so it must never run in a Temporal workflow body.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import pandas as pd
from psycopg import Error as PsycopgError

from services.runtime.reconciliation_projection_repository import (
    ProjectionKey, ReadyProjection,
)

from .projector import ProjectionInputError, project_reconciliation, projection_requested
from .metrics import observe_projection


class ProjectionRepository(Protocol):
    def begin(self, key: ProjectionKey) -> dict[str, Any]: ...
    def mark_ready(self, key: ProjectionKey, value: ReadyProjection) -> bool: ...
    def mark_failed(self, key: ProjectionKey, failure_code: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class ProjectionTrustOutcome:
    status: Literal["not_requested", "ready", "degraded"]
    projected_steps: tuple[str, ...] = ()
    failed_steps: tuple[str, ...] = ()


class ProjectionStorageError(RuntimeError):
    pass


def _storage_call(action: str, call, *args):
    """Normalize repository/driver failures at this optional trust boundary."""
    try:
        return call(*args)
    except Exception as exc:  # noqa: BLE001 - adapters expose heterogeneous driver errors
        raise ProjectionStorageError(f"projection storage {action} failed") from exc


def _payload_checksum(rows: list[dict[str, Any]]) -> str:
    payload = json.dumps(rows, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _present_periods(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[str, ...]:
    """Infer periods only from workflow-declared fields; never guess min/max."""
    declared = params.get("period_fields")
    if declared is None and params.get("period_field"):
        declared = [params["period_field"]]
    if declared is None:
        if params.get("expected_periods") is not None:
            raise ProjectionInputError(
                "expected_periods requires an explicit period_field or period_fields"
            )
        return ()
    if not isinstance(declared, list) or not all(isinstance(v, str) and v for v in declared):
        raise ProjectionInputError("period_fields must be a list of non-empty column names")
    columns: list[str] = []
    for field in declared:
        candidates = [field, f"{field}_left", f"{field}_right"]
        found = [name for name in candidates if name in frame.columns]
        if not found:
            raise ProjectionInputError(f"declared period field is absent: {field}")
        columns.extend(found)
    values: set[str] = set()
    for column in columns:
        values.update(str(value) for value in frame[column].dropna() if str(value).strip())
    return tuple(sorted(values))


def _parquet_ref(rows: list[dict[str, Any]], *, run_id: str, step_id: str) -> dict:
    """Persist detail as Parquet only; never use table_transport's pickle fallback."""
    from services.runtime.perf.table_transport import spill_table_file

    frame = pd.DataFrame.from_records(rows)
    fd, path = tempfile.mkstemp(suffix=".parquet")
    os.close(fd)
    try:
        frame.to_parquet(path, engine="pyarrow", index=False)
        ref = spill_table_file(
            path, run_id=run_id, step_id=step_id, name="reconciliation_rows",
            rows=len(frame), columns=list(frame.columns),
        )
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        raise ProjectionStorageError("could not persist Parquet projection detail") from exc
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    if ref.get("format") != "parquet":
        raise ProjectionStorageError("projection detail storage returned a non-Parquet ref")
    return ref


def _ready_value(
    projection, *, run_id: str, projection_step_id: str, inline_max_rows: int,
) -> ReadyProjection:
    rows = [row.model_dump(mode="json") for row in projection.rows]
    checksum = _payload_checksum(rows)
    step = projection.reconciliations[0]
    if len(rows) <= inline_max_rows:
        return ReadyProjection(
            summary=step.summary.model_dump(mode="json"),
            coverage=step.coverage.model_dump(mode="json"), row_count=len(rows),
            checksum_sha256=checksum, rows_inline=rows,
        )
    return ReadyProjection(
        summary=step.summary.model_dump(mode="json"),
        coverage=step.coverage.model_dump(mode="json"), row_count=len(rows),
        checksum_sha256=checksum,
        rows_object_ref=_parquet_ref(rows, run_id=run_id, step_id=projection_step_id),
    )


def persist_reconciliation_projections(
    *, repository: ProjectionRepository, tenant_id: str, run_id: str,
    execution_step_id: str, operations: list[dict[str, Any]],
    op_outputs: dict[str, Any], run_inputs_snapshot: dict[str, Any] | None,
    inline_max_rows: int = 1_000,
) -> ProjectionTrustOutcome:
    """Project every reconcile op and return a non-throwing trust outcome.

    Projection failures are persisted as ``failed`` and degrade trust without
    changing the already-successful interpreter result.
    """
    if not projection_requested(run_inputs_snapshot):
        return ProjectionTrustOutcome("not_requested")
    if inline_max_rows < 0:
        raise ValueError("inline_max_rows must be non-negative")

    ready: list[str] = []
    failed: list[str] = []
    for op in operations:
        if op.get("kind") != "reconcile":
            continue
        op_id = str(op.get("id") or "")
        projection_step_id = f"{execution_step_id}:{op_id}"
        key = ProjectionKey(tenant_id, run_id, projection_step_id)
        started = time.perf_counter()
        projected_rows = 0
        metric_outcome = "error"
        try:
            durable = _storage_call("begin", repository.begin, key)
            if durable.get("status") == "ready":
                ready.append(projection_step_id)
                projected_rows = int(durable.get("row_count") or 0)
                metric_outcome = "ready_cached"
                continue
            params = op.get("params") or {}
            frame = op_outputs.get(op_id)
            if not isinstance(frame, pd.DataFrame):
                raise ProjectionInputError("reconcile op output is not a DataFrame")
            projection = project_reconciliation(
                step_id=projection_step_id, frame=frame,
                key_fields=list(params.get("key") or []),
                compare_fields=list(params.get("compare_fields") or []),
                expected_periods=params.get("expected_periods"),
                present_periods=_present_periods(frame, params),
            )
            value = _ready_value(
                projection, run_id=run_id, projection_step_id=projection_step_id,
                inline_max_rows=inline_max_rows,
            )
            projected_rows = value.row_count
            if not _storage_call("mark_ready", repository.mark_ready, key, value):
                raise ProjectionStorageError("projection did not transition building to ready")
            ready.append(projection_step_id)
            metric_outcome = "ready"
        except (ProjectionInputError, ProjectionStorageError, OSError, RuntimeError) as exc:
            failure_code = "invalid_projection" if isinstance(exc, ProjectionInputError) else "storage_failed"
            try:
                _storage_call("mark_failed", repository.mark_failed, key, failure_code)
            except ProjectionStorageError:
                # The trust outcome remains degraded even when the backing store is
                # unavailable and cannot record its own failure transition.
                pass
            failed.append(projection_step_id)
            metric_outcome = failure_code
        finally:
            observe_projection(time.perf_counter() - started, metric_outcome, projected_rows)
    status: Literal["ready", "degraded"] = "degraded" if failed else "ready"
    return ProjectionTrustOutcome(status, tuple(ready), tuple(failed))


def persist_step_reconciliation(
    *, store: Any, run_id: str, execution_step_id: str,
    operations: list[dict[str, Any]], op_outputs: dict[str, Any],
    inline_max_rows: int | None = None,
) -> ProjectionTrustOutcome:
    """Adapt the canonical Store/run snapshot to the pure projection hook.

    Any lookup/repository failure degrades this optional trust projection and never
    changes the core interpreter outcome. No exception detail is logged or returned.
    """
    try:
        run = store.get_run(run_id)
        if not isinstance(run, dict):
            return ProjectionTrustOutcome("degraded", failed_steps=(execution_step_id,))
        snapshot = run.get("inputs")
        if not projection_requested(snapshot):
            return ProjectionTrustOutcome("not_requested")
        authoritative_tenant = run.get("tenant_id")
        dsn = getattr(store, "dsn", None)
        if not isinstance(authoritative_tenant, str) or not authoritative_tenant.strip():
            return ProjectionTrustOutcome("degraded", failed_steps=(execution_step_id,))
        if not isinstance(dsn, str) or not dsn.strip():
            return ProjectionTrustOutcome("degraded", failed_steps=(execution_step_id,))
        from services.runtime.reconciliation_projection_repository import (
            ReconciliationProjectionRepository,
        )
        repository = ReconciliationProjectionRepository(dsn)
        if inline_max_rows is None:
            from services.api.reconciliation_read_config import settings
            inline_max_rows = settings.inline_max_rows
        outcome = persist_reconciliation_projections(
            repository=repository, tenant_id=authoritative_tenant, run_id=run_id,
            execution_step_id=execution_step_id, operations=operations,
            op_outputs=op_outputs, run_inputs_snapshot=snapshot,
            inline_max_rows=inline_max_rows,
        )
        try:
            store.audit(
                run_id=run_id,
                tenant_id=authoritative_tenant,
                event_type=f"reconciliation_projection.{outcome.status}",
                payload={
                    "status": outcome.status,
                    "ready_count": len(outcome.projected_steps),
                    "failed_count": len(outcome.failed_steps),
                },
            )
        except (PsycopgError, AttributeError, TypeError, ValueError, RuntimeError):
            # Audit is secondary to the already-persisted projection. The write
            # outcome remains visible through projection metrics/status, while a
            # known store/driver failure must not rewrite the core run outcome.
            observe_projection(0.0, "audit_failed", 0)
        return outcome
    except Exception:  # noqa: BLE001 - optional projection must not fail the core run
        return ProjectionTrustOutcome("degraded", failed_steps=(execution_step_id,))
