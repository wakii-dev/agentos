"""Portal v2 BFF — runs facade (``/v2/runs*``).

Tầng D of ``docs/specs/portal_v2/`` (spec ``portal-v2-bff-facade`` §(b)/§(d)).
COMPOSE-ONLY over ``routes_runs`` + ``routes_runs_views``. Returns the run history
list and the result FRAME + download references. Trust metrics (reconciliation /
provenance / coverage) are DELIBERATELY absent — they are the deferred ER-2 surface,
wrapped later in D-wrap (spec §(c)/§(e)). Routes register WITHOUT ``/api/`` (ingress
strips it — rules.md §5.6).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from .auth import Principal, current_principal, require_permission
from ._runs_list_query import SinceQ, StatusQ, TextQ, WorkflowIdQ
from .routes_runs_reconciliation import ReconciliationResponse, StatusFilter
from .routes_runs_questions import QuestionKind, QuestionStatus
from .unverified_resolution_models import (
    AnswersAcceptedResponse,
    AnswersRequest,
    QuestionsResponse,
)
from . import _v2_shapes as shapes

router = APIRouter(prefix="/v2", tags=["portal-v2"])


@router.get("/runs")
async def v2_list_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    p: Principal = Depends(current_principal),
    since: SinceQ = None,
    status: StatusQ = None,
    workflow_id: WorkflowIdQ = None,
    q: TextQ = None,
    mine: bool = False,
) -> dict:
    """Run history (outcome-first) - composes ``GET /runs`` (per-user, tenant-scoped,
    same optional filters). Envelope mirrors the engine: {items, page, page_size, total}."""
    from .routes_runs import list_runs

    env = await list_runs(page=page, page_size=page_size, p=p, since=since, status=status,
                          workflow_id=workflow_id, q=q, mine=mine)
    return {
        "items": [shapes.run_brief(r) for r in env.get("items", [])],
        "page": env.get("page", page),
        "page_size": env.get("page_size", page_size),
        "total": env.get("total", 0),
    }


@router.get("/runs/stream")
async def v2_runs_stream(request: Request, p: Principal = Depends(current_principal)):
    """A2 (HANDOFF-E §A) — live run-list updates (SSE). Composes ``GET /runs/stream``:
    delegates to the engine SSE handler verbatim (its own ``sse.run`` authz + per-tenant
    firehose filter run unchanged); the ``EventSourceResponse`` is returned as-is (no
    per-event reshape — events carry no ``/v1`` URL). Registered before ``/runs/{run_id}``
    (+ app static-first sort) so ``stream`` isn't captured as a run id."""
    from .routes_streams import sse_runs_stream

    return await sse_runs_stream(request, p)


@router.get("/runs/{run_id}")
async def v2_get_run(run_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Run result FRAME + download links — composes ``GET /runs/{id}`` (which already
    tenant-gates and embeds steps/artifacts) + ``GET /runs/{id}/source-files``.

    NO trust numbers here (ER-2 / D-wrap)."""
    from .routes_runs import get_run
    from .routes_runs_views import list_source_files, require_run_access

    run = await get_run(run_id, p)  # fail-closed tenant gate + steps/artifacts/audit/approvals
    # ``list_source_files`` declares the tenant gate via Depends(require_run_access);
    # called directly it needs the gate value passed explicitly (already asserted above).
    gate = require_run_access(run_id, p)
    sources = await list_source_files(run_id, p, gate)
    from ._run_rerun_service import can_rerun
    from .routes_runs import _get_store

    return shapes.run_detail(run, sources, can_rerun=can_rerun(_get_store(), run, p))


# ── D-wrap: trust surface (composes the ER-2/ER-3 engine read/action-models) ──────
# These wrap the deferred engine spec's endpoints delivered by D2 (HANDOFF §5). The
# BFF does NOT compute reconciliation numbers — it forwards the engine's structured,
# already-redacted read-model verbatim (compose-only). Auth + query params mirror the
# engine endpoints exactly; every Query param is passed EXPLICITLY (direct handler call
# does not resolve FastAPI Query defaults).
#
# Response types REUSE the engine's Pydantic models (not ``dict``): the engine handlers
# return model instances, so annotating ``dict`` made FastAPI's response validation fail
# with a 500. Reusing the model keeps the payload byte-identical to the engine contract
# and gives the facade an accurate OpenAPI schema (DRY — no re-declared shape).

@router.get("/runs/{run_id}/reconciliation", response_model=ReconciliationResponse)
async def v2_run_reconciliation(
    run_id: str,
    step_id: str | None = Query(None, min_length=1),
    cursor: str | None = Query(None),
    page_size: int = Query(50, ge=1),
    status: list[StatusFilter] | None = Query(None),
    p: Principal = Depends(require_permission("runs.read_details")),
) -> ReconciliationResponse:
    """ER-2 — composes ``GET /runs/{id}/reconciliation`` (totals / coverage / provenance
    per row, cursor-paginated). Trust read-model; numbers computed at engine tier."""
    from .routes_runs_reconciliation import get_run_reconciliation
    from .routes_runs_views import require_run_access

    gate = require_run_access(run_id, p)
    return await get_run_reconciliation(
        run_id, step_id=step_id, cursor=cursor, page_size=page_size,
        status=status, principal=p, _access=gate,
    )


@router.get("/runs/{run_id}/questions", response_model=QuestionsResponse)
async def v2_run_questions(
    run_id: str,
    status: QuestionStatus | None = Query(None),
    kind: QuestionKind | None = Query(None),
    cursor: str | None = Query(None),
    page_size: int = Query(50, ge=1),
    p: Principal = Depends(require_permission("runs.read_details")),
) -> QuestionsResponse:
    """ER-3 — composes ``GET /runs/{id}/questions`` (unverified fields/entities, masked)."""
    from .routes_runs_questions import get_run_questions
    from .routes_runs_views import require_run_access

    gate = require_run_access(run_id, p)
    return await get_run_questions(
        run_id, status=status, kind=kind, cursor=cursor,
        page_size=page_size, principal=p, _access=gate,
    )


@router.post(
    "/runs/{run_id}/answers", status_code=202, response_model=AnswersAcceptedResponse
)
async def v2_run_answers(
    run_id: str,
    body: AnswersRequest,
    p: Principal = Depends(require_permission("runs.resolve_unverified")),
) -> AnswersAcceptedResponse:
    """ER-3 — composes ``POST /runs/{id}/answers`` (typed atomic batch → 202, triggers
    scoped re-reconcile). Mirrors the engine's 202 + rate-limit/idempotency behaviour."""
    from .routes_runs_questions import answer_run_questions
    from .routes_runs_views import require_run_access

    gate = require_run_access(run_id, p)
    return await answer_run_questions(run_id, body, principal=p, _access=gate)
