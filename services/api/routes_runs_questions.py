"""Thin authenticated ER-3 question read and atomic answer acceptance routes."""
from __future__ import annotations

import math
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status as http_status

from .auth import Principal, require_permission, tenant_of
from .config import settings as app_settings
from .middleware.rate_limiter import get_limiter
from .routes_runs import _get_store
from .routes_runs_views import require_run_access
from .unverified_resolution_config import settings
from .unverified_resolution_metrics import observe_accept, observe_read
from .unverified_resolution_models import (
    AnswersAcceptedResponse,
    AnswersRequest,
    QuestionsResponse,
)
from .unverified_resolution_service import (
    ResolutionConflict,
    ResolutionNotAvailable,
    ResolutionStorageError,
    UnverifiedResolutionService,
)

router = APIRouter(tags=["runs"])
_get_limiter = get_limiter
QuestionStatus = Literal[
    "open", "answered", "applying", "resolved", "failed", "superseded",
    "unknown", "kept_separate", "deferred",
]
QuestionKind = Literal["field_verification", "entity_mapping"]


def _get_resolution_service() -> UnverifiedResolutionService:
    """Composition seam for the ER-3 repository, kept lazy to avoid app cycles."""
    try:
        from services.runtime.session_vault import SessionVault
        from services.runtime.unverified_resolution_repository import UnverifiedResolutionRepository
    except ImportError as exc:
        raise HTTPException(503, "unverified resolution storage unavailable") from exc
    vault = SessionVault()
    return UnverifiedResolutionService(
        UnverifiedResolutionRepository(
            app_settings.db_url, vault=vault,
            max_attempts=settings.resolution_attempts_max,
            max_concurrency=settings.resolution_concurrency_max,
        ), vault=vault,
        audit_store=_get_store(),
        audit_secret=app_settings.s3_secret_key.encode("utf-8"),
    )


def _authoritative_tenant(run_id: str, principal: Principal) -> str:
    run = _get_store().get_run(run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    raw = run.get("tenant_id")
    run_tenant = raw.strip() if isinstance(raw, str) else ""
    if not run_tenant:
        raise ResolutionNotAvailable("legacy_run")
    if not principal.is_admin and run_tenant != tenant_of(principal):
        raise HTTPException(403, "run belongs to another tenant")
    inputs = run.get("inputs") if isinstance(run.get("inputs"), dict) else {}
    options = inputs.get("_execution_options")
    if not isinstance(options, dict) or options.get("unverified_resolution") is not True:
        raise ResolutionNotAvailable("not_requested")
    if options.get("reconciliation_projection") is not True:
        raise ResolutionNotAvailable("no_reconciliation")
    return run_tenant


@router.get("/runs/{run_id}/questions", response_model=QuestionsResponse)
async def get_run_questions(
    run_id: str,
    status: Annotated[QuestionStatus | None, Query()] = None,
    kind: Annotated[QuestionKind | None, Query()] = None,
    cursor: str | None = None,
    page_size: Annotated[int, Query(ge=1)] = 50,
    principal: Principal = Depends(require_permission("runs.read_details")),
    _access: str = Depends(require_run_access),
) -> QuestionsResponse:
    started = time.perf_counter()
    outcome = "error"
    try:
        if page_size > settings.page_size_max:
            raise HTTPException(422, f"page_size must be <= {settings.page_size_max}")
        tenant_id = _authoritative_tenant(run_id, principal)
        result = _get_resolution_service().list_questions(
            tenant_id=tenant_id, run_id=run_id, status=status, kind=kind,
            cursor=cursor, page_size=page_size,
        )
        outcome = result.status
        return result
    except ResolutionNotAvailable as exc:
        outcome = "not_available"
        return QuestionsResponse(run_id=run_id, status="not_available", reason=exc.reason)
    except ResolutionStorageError as exc:
        outcome = "storage_error"
        raise HTTPException(503, "unverified questions unavailable") from exc
    except ValueError as exc:
        outcome = "invalid_cursor"
        raise HTTPException(422, "invalid cursor") from exc
    finally:
        observe_read(time.perf_counter() - started, outcome)


@router.post(
    "/runs/{run_id}/answers", status_code=http_status.HTTP_202_ACCEPTED,
    response_model=AnswersAcceptedResponse,
)
async def answer_run_questions(
    run_id: str,
    body: AnswersRequest,
    principal: Principal = Depends(require_permission("runs.resolve_unverified")),
    _access: str = Depends(require_run_access),
) -> AnswersAcceptedResponse:
    started = time.perf_counter()
    outcome = "error"
    try:
        if len(body.answers) > settings.answers_per_batch_max:
            raise HTTPException(
                422, f"answers must contain <= {settings.answers_per_batch_max} items"
            )
        tenant_id = _authoritative_tenant(run_id, principal)
        limiter = _get_limiter()
        # Re-execution is costly: unlike read-only compatibility paths, this mutation
        # fails closed if the shared limiter is unavailable.
        if not limiter.available:
            outcome = "limiter_unavailable"
            raise HTTPException(503, "answer rate limiter unavailable")
        limited = limiter.check(
            tenant_id=tenant_id, endpoint="unverified_resolution_answers",
            rate=settings.post_rate_per_minute, burst=settings.post_rate_burst,
        )
        if not limited.allowed:
            outcome = "rate_limited"
            retry_after = max(1, math.ceil(limited.reset_at - time.time()))
            raise HTTPException(
                429, "answer rate limit exceeded", headers={"Retry-After": str(retry_after)}
            )
        result = _get_resolution_service().accept_answers(
            tenant_id=tenant_id, run_id=run_id, actor=principal.username, request=body,
        )
        outcome = "queued"
        return AnswersAcceptedResponse.model_validate(result)
    except ResolutionNotAvailable as exc:
        outcome = "not_available"
        raise HTTPException(409, {"error": "NOT_AVAILABLE", "reason": exc.reason}) from exc
    except ResolutionConflict as exc:
        outcome = "conflict"
        raise HTTPException(409, {"error": "RESOLUTION_CONFLICT", "message": str(exc)}) from exc
    except KeyError as exc:
        outcome = "conflict"
        raise HTTPException(409, {"error": "RUN_CHANGED", "message": "run changed"}) from exc
    except ValueError as exc:
        outcome = "invalid_answer"
        raise HTTPException(422, {"error": "INVALID_ANSWER", "message": str(exc)}) from exc
    except ResolutionStorageError as exc:
        outcome = "storage_error"
        raise HTTPException(503, "unverified resolution storage unavailable") from exc
    finally:
        observe_accept(time.perf_counter() - started, outcome)
