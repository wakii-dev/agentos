"""Authenticated, read-only ER-2 reconciliation projection endpoint."""
from __future__ import annotations

import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from services.runtime.reconciliation.cursor import InvalidCursor, derive_cursor_secret
from services.runtime.reconciliation.models import ProjectedRow, StepProjection
from services.runtime.reconciliation.projector import projection_requested
from services.runtime.reconciliation_projection_repository import ReconciliationProjectionRepository

from .auth import Principal, require_permission, tenant_of
from .config import settings as app_settings
from .reconciliation_read_config import settings
from .reconciliation_read_metrics import observe_read
from .reconciliation_read_service import ProjectionStorageError, read_page
from .routes_runs import _get_store
from .routes_runs_views import require_run_access

router = APIRouter(tags=["runs"])
StatusFilter = Literal["match", "missing_left", "missing_right", "mismatch"]


class ReconciliationResponse(BaseModel):
    run_id: str
    schema_version: Literal[1] = 1
    projection_status: Literal["ready", "not_available", "building", "failed"]
    reason: Literal["not_requested", "legacy_run", "no_reconciliation"] | None = None
    reconciliations: list[StepProjection] = Field(default_factory=list)
    rows: list[ProjectedRow] = Field(default_factory=list)
    next_cursor: str | None = None


def _repository() -> ReconciliationProjectionRepository:
    return ReconciliationProjectionRepository(app_settings.db_url)


@router.get("/runs/{run_id}/reconciliation", response_model=ReconciliationResponse)
async def get_run_reconciliation(
    run_id: str,
    step_id: Annotated[str | None, Query(min_length=1)] = None,
    cursor: str | None = None,
    page_size: Annotated[int, Query(ge=1)] = 50,
    status: Annotated[list[StatusFilter] | None, Query()] = None,
    principal: Principal = Depends(require_permission("runs.read_details")),
    _access: str = Depends(require_run_access),
) -> ReconciliationResponse:
    started = time.perf_counter()
    outcome = "error"
    try:
        run = _get_store().get_run(run_id)
        if run is None:  # require_run_access deliberately lets admins pass; preserve canonical 404.
            raise HTTPException(404, "run not found")
        if page_size > settings.page_size_max:
            raise HTTPException(422, f"page_size must be <= {settings.page_size_max}")
        # Projection writes are keyed from the authoritative ``runs.tenant_id``
        # column.  Read the same source of truth for every principal, including
        # admins; ``inputs.chain`` is a legacy compatibility field and may be stale.
        run_tenant = run.get("tenant_id")
        tenant_id = run_tenant.strip() if isinstance(run_tenant, str) else ""
        if not principal.is_admin and tenant_id != tenant_of(principal):
            # ``require_run_access`` has already enforced ownership/tenant access.
            # Keep this data-layer guard fail-closed if a custom dependency or
            # malformed row ever violates that invariant.
            raise HTTPException(403, "run belongs to another tenant")
        if not tenant_id:
            outcome = "not_available"
            return ReconciliationResponse(
                run_id=run_id, projection_status="not_available", reason="legacy_run"
            )
        projections = _repository().list_for_run(tenant_id, run_id, step_id=step_id)
        if not projections:
            inputs = run.get("inputs") if isinstance(run.get("inputs"), dict) else {}
            requested = projection_requested(inputs)
            reason = "no_reconciliation" if requested else (
                "legacy_run" if "_execution_options" not in inputs else "not_requested"
            )
            outcome = "not_available"
            return ReconciliationResponse(run_id=run_id, projection_status="not_available", reason=reason)
        non_ready = next((p for p in projections if p.get("status") != "ready"), None)
        if non_ready is not None:
            outcome = str(non_ready["status"])
            return ReconciliationResponse(run_id=run_id, projection_status=non_ready["status"])
        rows, next_cursor = read_page(
            projections, page_size=page_size, cursor=cursor,
            statuses=frozenset(status or ()),
            cursor_secret=derive_cursor_secret(app_settings.s3_secret_key),
        )
        reconciliations = [StepProjection(
            step_id=p["step_id"], summary=p["summary_json"], coverage=p["coverage_json"]
        ) for p in projections]
        outcome = "ready"
        return ReconciliationResponse(
            run_id=run_id, projection_status="ready", reconciliations=reconciliations,
            rows=rows, next_cursor=next_cursor,
        )
    except InvalidCursor as exc:
        outcome = "invalid_cursor"
        raise HTTPException(422, "invalid cursor") from exc
    except ProjectionStorageError as exc:
        outcome = "storage_error"
        raise HTTPException(503, "reconciliation projection detail unavailable") from exc
    finally:
        observe_read(time.perf_counter() - started, outcome)
