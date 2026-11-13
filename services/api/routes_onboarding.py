"""Onboarding wizard API routes — WS 4.5 Adaptive AI for new domains.

Endpoints:
  POST /onboarding/sessions
  POST /onboarding/sessions/{id}/analyze
  POST /onboarding/sessions/{id}/suggest-pack
  POST /onboarding/sessions/{id}/generate-skeleton
  POST /onboarding/sessions/{id}/generate-workflow
  POST /onboarding/sessions/{id}/suggest-redaction
  POST /onboarding/sessions/{id}/generate-eval-set
  POST /onboarding/sessions/{id}/submit-for-review
  GET  /onboarding/sessions/{id}/review-queue
  POST /onboarding/sessions/{id}/approve
  POST /onboarding/sessions/{id}/reject
"""
from __future__ import annotations

import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Any

from .auth import Principal, current_principal, require_permission, tenant_of
from ..runtime.onboarding.data_analyzer import analyze_csv, analyze_json
from ..runtime.onboarding.pack_suggester import suggest_pack
from ..runtime.onboarding.skeleton_generator import generate_skeleton
from ..runtime.onboarding.workflow_draft_generator import generate_workflow_draft
from ..runtime.onboarding.redaction_suggester import suggest_redaction
from ..runtime.onboarding.eval_set_generator import generate_eval_set
from ..runtime.onboarding.review_gate import ReviewGate, SessionState

logger = logging.getLogger("agentos.api.onboarding")

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

# Singleton review gate (in production, backed by DB)
_review_gate = ReviewGate()


def _get_db_url() -> str:
    from .config import get_db_url
    return get_db_url()


def _get_session_data(session_id: str) -> dict[str, Any] | None:
    from ..runtime.db_pool import pooled_connection
    with pooled_connection(_get_db_url()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT data FROM onboarding_sessions WHERE id = %s", (session_id,))
            row = cur.fetchone()
    return row["data"] if row else None


def _upsert_session_data(session_id: str, tenant_id: str, data: dict, *, name: str = "", intent: str = "") -> None:
    from psycopg.types.json import Json

    from ..runtime.db_pool import pooled_connection
    with pooled_connection(_get_db_url()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO onboarding_sessions (id, tenant_id, name, intent, data) "
                "VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (id) DO UPDATE SET data = onboarding_sessions.data || %s::jsonb, updated_at = NOW()",
                (session_id, tenant_id, name, intent, Json(data), Json(data)),
            )
        conn.commit()


def _update_session_data(session_id: str, updates: dict) -> None:
    from psycopg.types.json import Json

    from ..runtime.db_pool import pooled_connection
    with pooled_connection(_get_db_url()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE onboarding_sessions SET data = data || %s::jsonb, updated_at = NOW() WHERE id = %s",
                (Json(updates), session_id),
            )
        conn.commit()


# ── Request/Response models ──────────────────────────────────────────────────

class CreateSessionRequest(BaseModel):
    # tenant_id is intentionally NOT accepted from the client — the tenant is a
    # security boundary and is derived from the verified identity (chain claim)
    # via tenant_of(p). A client-supplied tenant would let a caller create a
    # session in another tenant's scope.
    name: str = ""
    intent: str = ""


class AnalyzeRequest(BaseModel):
    data: str  # Raw CSV or JSON content
    format: str = "csv"  # csv | json


class SuggestPackRequest(BaseModel):
    intent: str = ""
    top_k: int = Field(default=3, ge=1, le=10)


class GenerateSkeletonRequest(BaseModel):
    vertical: str = ""
    pack_name: str = ""
    intent: str = ""


class GenerateWorkflowRequest(BaseModel):
    pass  # Uses session state


class SuggestRedactionRequest(BaseModel):
    vertical: str = ""


class GenerateEvalSetRequest(BaseModel):
    pass  # Uses session state


class SubmitReviewRequest(BaseModel):
    comment: str = ""


class ApproveRejectRequest(BaseModel):
    reason: str = ""


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/sessions")
async def create_session(
    body: CreateSessionRequest,
    p: Principal = Depends(current_principal),
) -> dict:
    """Create a new onboarding session, scoped to the caller's tenant."""
    # Tenant comes ONLY from the verified identity (fail-closed: tenant_of
    # raises 400 if the principal carries no chain claim), never the request.
    tenant_id = tenant_of(p)
    session_id = f"onb_{uuid4().hex[:12]}"
    session = _review_gate.create_session(session_id, tenant_id)
    data = {
        "name": body.name or f"Onboarding {session_id}",
        "intent": body.intent,
        "created_by": p.username,
        "profile": None,
        "suggestion": None,
        "skeleton": None,
        "workflow": None,
        "redaction": None,
        "eval_set": None,
    }
    _upsert_session_data(session_id, tenant_id, data, name=body.name, intent=body.intent)
    return {"session_id": session_id, "state": session.state.value, "tenant_id": tenant_id}


@router.post("/sessions/{session_id}/analyze")
async def analyze_data(
    session_id: str,
    body: AnalyzeRequest,
    p: Principal = Depends(current_principal),
) -> dict:
    """Analyze incoming sample data; returns inferred schema, PII candidates."""
    session = _review_gate.get_session(session_id)
    if not session:
        raise HTTPException(404, "session not found")

    # Transition to analyzing
    if session.state == SessionState.CREATED:
        _review_gate.transition(session_id, SessionState.ANALYZING, actor=p.username)

    # Analyze based on format. tenant_id scopes the redaction token map for the
    # LLM semantic-enrichment pass (Item C / R-C1): sample values are masked before
    # reaching the model.
    if body.format == "json":
        profile = analyze_json(body.data, tenant_id=session.tenant_id)
    else:
        profile = analyze_csv(body.data, tenant_id=session.tenant_id)

    # Store profile in session
    profile_dict = profile.to_dict()
    _update_session_data(session_id, {"profile": profile_dict})

    return {"session_id": session_id, "profile": profile_dict}


@router.post("/sessions/{session_id}/suggest-pack")
async def suggest_pack_endpoint(
    session_id: str,
    body: SuggestPackRequest,
    p: Principal = Depends(current_principal),
) -> dict:
    """Returns top-K marketplace pack suggestions OR 'build new' with skeleton."""
    session = _review_gate.get_session(session_id)
    if not session:
        raise HTTPException(404, "session not found")

    sdata = _get_session_data(session_id) or {}
    profile_dict = sdata.get("profile")
    if not profile_dict:
        raise HTTPException(400, "Must analyze data first")

    intent = body.intent or sdata.get("intent", "")
    suggestion = suggest_pack(profile_dict, intent=intent, top_k=body.top_k)
    suggestion_dict = suggestion.to_dict()
    _update_session_data(session_id, {"suggestion": suggestion_dict})

    # Transition to suggested
    if session.state == SessionState.ANALYZING:
        _review_gate.transition(session_id, SessionState.SUGGESTED, actor=p.username)

    return {"session_id": session_id, "suggestion": suggestion_dict}


@router.post("/sessions/{session_id}/generate-skeleton")
async def generate_skeleton_endpoint(
    session_id: str,
    body: GenerateSkeletonRequest,
    p: Principal = Depends(current_principal),
) -> dict:
    """Generate domain pack skeleton from sample data + business intent."""
    session = _review_gate.get_session(session_id)
    if not session:
        raise HTTPException(404, "session not found")

    sdata = _get_session_data(session_id) or {}
    profile_dict = sdata.get("profile")
    if not profile_dict:
        raise HTTPException(400, "Must analyze data first")

    suggestion = sdata.get("suggestion", {})
    vertical = body.vertical or suggestion.get("vertical", "custom")
    intent = body.intent or sdata.get("intent", "")

    result = generate_skeleton(
        profile_dict, vertical=vertical, intent=intent, pack_name=body.pack_name,
        tenant_id=session.tenant_id,
    )
    result_dict = result.to_dict()
    _update_session_data(session_id, {"skeleton": result_dict})

    return {"session_id": session_id, "skeleton": result_dict}


@router.post("/sessions/{session_id}/generate-workflow")
async def generate_workflow_endpoint(
    session_id: str,
    body: GenerateWorkflowRequest,
    p: Principal = Depends(current_principal),
) -> dict:
    """Generate first workflow draft using DSL v2."""
    session = _review_gate.get_session(session_id)
    if not session:
        raise HTTPException(404, "session not found")

    sdata = _get_session_data(session_id) or {}
    skeleton_result = sdata.get("skeleton")
    if not skeleton_result or not skeleton_result.get("pack"):
        raise HTTPException(400, "Must generate skeleton first")

    profile_dict = sdata.get("profile")
    draft = generate_workflow_draft(skeleton_result["pack"], profile_dict)
    draft_dict = draft.to_dict()
    _update_session_data(session_id, {"workflow": draft_dict})

    return {"session_id": session_id, "workflow": draft_dict}


@router.post("/sessions/{session_id}/suggest-redaction")
async def suggest_redaction_endpoint(
    session_id: str,
    body: SuggestRedactionRequest,
    p: Principal = Depends(current_principal),
) -> dict:
    """Auto-detect PII fields + propose redactor policies."""
    session = _review_gate.get_session(session_id)
    if not session:
        raise HTTPException(404, "session not found")

    sdata = _get_session_data(session_id) or {}
    profile_dict = sdata.get("profile")
    if not profile_dict:
        raise HTTPException(400, "Must analyze data first")

    suggestion = sdata.get("suggestion", {})
    vertical = body.vertical or suggestion.get("vertical", "")

    redaction = suggest_redaction(profile_dict, vertical=vertical)
    redaction_dict = redaction.to_dict()
    _update_session_data(session_id, {"redaction": redaction_dict})

    return {"session_id": session_id, "redaction": redaction_dict}


@router.post("/sessions/{session_id}/generate-eval-set")
async def generate_eval_set_endpoint(
    session_id: str,
    body: GenerateEvalSetRequest,
    p: Principal = Depends(current_principal),
) -> dict:
    """Generate synthetic eval golden set from sample data."""
    session = _review_gate.get_session(session_id)
    if not session:
        raise HTTPException(404, "session not found")

    sdata = _get_session_data(session_id) or {}
    profile_dict = sdata.get("profile")
    skeleton_result = sdata.get("skeleton")
    if not profile_dict or not skeleton_result or not skeleton_result.get("pack"):
        raise HTTPException(400, "Must analyze data and generate skeleton first")

    eval_set = generate_eval_set(profile_dict, skeleton_result["pack"])
    eval_dict = eval_set.to_dict()
    _update_session_data(session_id, {"eval_set": eval_dict})

    return {"session_id": session_id, "eval_set": eval_dict}


@router.post("/sessions/{session_id}/submit-for-review")
async def submit_for_review(
    session_id: str,
    body: SubmitReviewRequest,
    p: Principal = Depends(current_principal),
) -> dict:
    """Mark session for human review."""
    session = _review_gate.get_session(session_id)
    if not session:
        raise HTTPException(404, "session not found")

    # Transition through states to review_pending
    if session.state == SessionState.SUGGESTED:
        _review_gate.transition(session_id, SessionState.DRAFT, actor=p.username)
    if session.state == SessionState.DRAFT:
        _review_gate.transition(session_id, SessionState.REVIEW_PENDING, actor=p.username, reason=body.comment)

    if session.state != SessionState.REVIEW_PENDING:
        raise HTTPException(400, f"Cannot submit for review from state '{session.state.value}'")

    return {"session_id": session_id, "state": session.state.value, "message": "Submitted for review"}


@router.get("/sessions/{session_id}/review-queue")
async def get_review_queue(
    session_id: str,
    p: Principal = Depends(require_permission("onboarding.admin")),
) -> dict:
    """Admin endpoint: list sessions pending review."""
    session = _review_gate.get_session(session_id)
    tenant_id = session.tenant_id if session else None
    queue = _review_gate.list_review_queue(tenant_id)
    return {
        "queue": [s.to_dict() for s in queue],
        "count": len(queue),
    }


@router.post("/sessions/{session_id}/approve")
async def approve_session(
    session_id: str,
    body: ApproveRejectRequest,
    p: Principal = Depends(require_permission("onboarding.admin")),
) -> dict:
    """Admin: approve onboarding session."""
    if not _review_gate.approve(session_id, actor=p.username, reason=body.reason):
        session = _review_gate.get_session(session_id)
        if not session:
            raise HTTPException(404, "session not found")
        raise HTTPException(400, f"Cannot approve from state '{session.state.value}'")
    return {"session_id": session_id, "state": "approved"}


@router.post("/sessions/{session_id}/reject")
async def reject_session(
    session_id: str,
    body: ApproveRejectRequest,
    p: Principal = Depends(require_permission("onboarding.admin")),
) -> dict:
    """Admin: reject onboarding session."""
    if not _review_gate.reject(session_id, actor=p.username, reason=body.reason):
        session = _review_gate.get_session(session_id)
        if not session:
            raise HTTPException(404, "session not found")
        raise HTTPException(400, f"Cannot reject from state '{session.state.value}'")
    return {"session_id": session_id, "state": "rejected"}
