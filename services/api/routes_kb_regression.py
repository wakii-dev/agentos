"""KB regression set + nightly replay runs (spec kb-learning-loop R-3, T-3).

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6); every route is
``kb.admin`` (OQ-1: the tenant's KB admin) and the tenant comes from the token. Cases
are department-scoped like the backlog tab they come from (``_kb_read_scope``).

=================================================  ========  ==================================
``POST   /kb/regression/cases``                     kb.admin  mark a backlog row as a case
``GET    /kb/regression/cases``                     kb.admin  page (``?status=&limit=&cursor=``)
``GET    /kb/regression/cases/{case_id}``           kb.admin  one case
``PATCH  /kb/regression/cases/{case_id}``           kb.admin  change the expectation
``DELETE /kb/regression/cases/{case_id}``           kb.admin  retire (soft delete)
``GET    /kb/regression/runs``                      kb.admin  latest runs + pass rate
``GET    /kb/regression/runs/{run_id}``             kb.admin  results, by group, delta vs previous
``POST   /kb/regression/runs``                      kb.admin  run now (queued → daily job step)
=================================================  ========  ==================================

The data rules are :mod:`services.runtime.knowledge.kb_regression_store`; the replay
itself (through the real ``/kb/chat`` door, as the tenant's replay identity) is
:mod:`services.runtime.knowledge.kb_regression_replay`, run by the daily KB job.
Errors: 404 ``NOT_FOUND`` · 409 ``REGRESSION_CASE_EXISTS`` / ``REGRESSION_RUN_ACTIVE`` ·
422 ``VALIDATION_ERROR`` · 503 ``REGRESSION_QUEUE_UNAVAILABLE`` / ``REDACTION_FAILED``.
"""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import _kb_db as kbdb
from . import _kb_read_scope as read_scope_http
from . import _kb_unanswered_db as backlog_db
from ._kb_faq_http import READ
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_regression")

router = APIRouter(tags=["kb-faq"], default_response_class=KbJSONResponse)

ExpectedKind = Literal["answer_from_document", "ask_back", "refuse_correctly"]


class CaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unanswered_id: int = Field(..., ge=1)
    expected_kind: ExpectedKind
    expected_document_id: int | None = Field(default=None, ge=1)


class CasePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_kind: ExpectedKind
    expected_document_id: int | None = Field(default=None, ge=1)


def _store():
    from services.runtime.knowledge import kb_regression_store

    return kb_regression_store


def _not_found(kind: str, ident: int) -> HTTPException:
    return HTTPException(404, {"error": "NOT_FOUND", kind: ident})


def _invalid(exc: Exception) -> HTTPException:
    return HTTPException(422, {"error": "VALIDATION_ERROR", "message": str(exc)})


def _source_row(conn, p: Principal, row_id: int) -> dict | None:
    """The backlog row under the SAME tenant + department scope as the backlog tab."""
    where, params = backlog_db.filters(
        tenant_of(p), include_resolved=True, date_from=None, date_to=None, reason=None,
        category_id=None, departments=read_scope_http.scope(conn, p))
    with conn.cursor() as cur:
        cur.execute("SELECT u.id, u.question_redacted, u.diagnosis_group, u.category_id "
                    f"{backlog_db.FROM} WHERE {where} AND u.id = %(row_id)s",
                    {**params, "row_id": int(row_id)})
        row = cur.fetchone()
    return dict(row) if row else None


# ── cases ────────────────────────────────────────────────────────────────────


@router.post("/kb/regression/cases")
async def mark_regression_case(body: CaseBody,
                               p: Principal = Depends(require_permission(READ))) -> dict:
    """Make one unanswered question a regression case with its expectation (R-3)."""
    st = _store()
    with kbdb.kb_connection() as conn:
        source = _source_row(conn, p, body.unanswered_id)
        if source is None:
            raise _not_found("unanswered_id", body.unanswered_id)
        try:
            case = st.mark_case(conn, tenant_of(p), source, expected_kind=body.expected_kind,
                                expected_document_id=body.expected_document_id,
                                actor=p.username)
        except st.CaseExists as exc:
            raise HTTPException(409, {"error": "REGRESSION_CASE_EXISTS",
                                      "case_id": exc.case_id}) from None
        except st.InvalidExpectation as exc:
            raise _invalid(exc) from None
        except st.RedactionFailed as exc:
            logger.error("kb regression: redaction refused the mark of row %s: %s",
                         body.unanswered_id, exc)
            raise HTTPException(503, {"error": "REDACTION_FAILED"}) from None
    return {"case": case}


@router.get("/kb/regression/cases")
async def list_regression_cases(
    status: Literal["active", "retired", "all"] = "active", limit: int = 100,
    cursor: str | None = None, p: Principal = Depends(require_permission(READ)),
) -> dict:
    st = _store()
    with kbdb.kb_connection() as conn:
        try:
            return st.list_cases(conn, tenant_of(p), status=None if status == "all" else status,
                                 limit=limit, cursor=cursor,
                                 departments=read_scope_http.scope(conn, p))
        except st.InvalidCursor as exc:
            raise HTTPException(400, {"error": "INVALID_CURSOR", "message": str(exc)}) from None


@router.get("/kb/regression/cases/{case_id}")
async def get_regression_case(case_id: int,
                              p: Principal = Depends(require_permission(READ))) -> dict:
    st = _store()
    with kbdb.kb_connection() as conn:
        try:
            return {"case": st.get_case(conn, tenant_of(p), case_id,
                                        departments=read_scope_http.scope(conn, p))}
        except st.CaseNotFound:
            raise _not_found("case_id", case_id) from None


@router.patch("/kb/regression/cases/{case_id}")
async def update_regression_case(case_id: int, body: CasePatch,
                                 p: Principal = Depends(require_permission(READ))) -> dict:
    """Change what an active case expects (the stored question is never editable)."""
    st = _store()
    with kbdb.kb_connection() as conn:
        try:
            case = st.update_case(conn, tenant_of(p), case_id, expected_kind=body.expected_kind,
                                  expected_document_id=body.expected_document_id,
                                  departments=read_scope_http.scope(conn, p))
        except st.CaseNotFound:
            raise _not_found("case_id", case_id) from None
        except st.InvalidExpectation as exc:
            raise _invalid(exc) from None
    return {"case": case}


@router.delete("/kb/regression/cases/{case_id}")
async def retire_regression_case(case_id: int,
                                 p: Principal = Depends(require_permission(READ))) -> dict:
    """Retire (soft delete, OQ-2: kept until the admin removes it from the set)."""
    st = _store()
    with kbdb.kb_connection() as conn:
        try:
            case = st.retire_case(conn, tenant_of(p), case_id, actor=p.username,
                                  departments=read_scope_http.scope(conn, p))
        except st.CaseNotFound:
            raise _not_found("case_id", case_id) from None
    return {"case": case}


# ── runs ─────────────────────────────────────────────────────────────────────


@router.get("/kb/regression/runs")
async def list_regression_runs(limit: int = 20,
                               p: Principal = Depends(require_permission(READ))) -> dict:
    with kbdb.kb_connection() as conn:
        return {"runs": _store().list_runs(conn, tenant_of(p), limit=limit)}


@router.get("/kb/regression/runs/{run_id}")
async def get_regression_run(run_id: int,
                             p: Principal = Depends(require_permission(READ))) -> dict:
    """Results, pass rate by cause group, and the delta vs the previous finished run —
    department-scoped like the case list (the run counters stay tenant totals)."""
    st = _store()
    with kbdb.kb_connection() as conn:
        try:
            return st.run_report(conn, tenant_of(p), run_id,
                                 departments=read_scope_http.scope(conn, p))
        except st.RunNotFound:
            raise _not_found("run_id", run_id) from None


async def _get_temporal_client():
    """Monkeypatchable Temporal accessor (same seam as ``routes_kb_admin``)."""
    from .app import _get_temporal_client as app_client

    return await app_client()


@router.post("/kb/regression/runs")
async def run_regression_now(p: Principal = Depends(require_permission(READ))):
    """Queue a manual replay of the tenant's active cases and hand it to the daily KB
    job (one step, one tenant). 409 while a run of the tenant is queued or running."""
    from services.runtime.kb_lifecycle_daily_workflow import (
        KB_LIFECYCLE_WORKFLOW, REGRESSION_REPLAY_ACTIVITY,
    )
    from services.runtime.knowledge.kb_regression_replay import configured_cap

    from ._kb_upload import TASK_QUEUE

    st, tenant_id = _store(), tenant_of(p)
    with kbdb.kb_connection() as conn:
        busy = [r for r in st.list_runs(conn, tenant_id, limit=5)
                if r["status"] in ("queued", "running")]
        if busy:
            raise HTTPException(409, {"error": "REGRESSION_RUN_ACTIVE", "run_id": busy[0]["id"]})
        run_id = st.create_run(conn, tenant_id, trigger="manual", day=None,
                               cap=configured_cap(), actor=p.username)
        conn.commit()
    workflow_id = f"kb-regression-replay-{tenant_id}-{run_id}"
    payload = {"tenants": [tenant_id], "steps": [REGRESSION_REPLAY_ACTIVITY],
               "regression_run_id": run_id}
    try:
        client = await _get_temporal_client()
        if client is None:
            raise RuntimeError("temporal unavailable")
        await client.start_workflow(KB_LIFECYCLE_WORKFLOW, payload, id=workflow_id,
                                    task_queue=TASK_QUEUE)
    except Exception as exc:  # noqa: BLE001 — recorded on the run, answered as 503
        logger.error("kb regression run-now: dispatch failed tenant=%s run=%s: %s",
                     tenant_id, run_id, exc)
        with kbdb.kb_connection() as conn:
            st.finish_run(conn, tenant_id, run_id, status="failed",
                          stop_reason="dispatch_failed")
        return JSONResponse(status_code=503, content={
            "error": "REGRESSION_QUEUE_UNAVAILABLE", "run_id": run_id})
    with kbdb.kb_connection() as conn:
        run = st.get_run(conn, tenant_id, run_id)
    return {"run": run, "workflow_id": workflow_id}


__all__ = ["router"]
