"""WS 2.3 — AI Builder Copilot v3 routes.

Multi-turn, knowledge-grounded, BMAD-strict (PEC pattern). The drafting itself
(planner + real critic, LLM-or-mock) lives in ``runtime/ai/builder_copilot.py``;
this router owns request/response shaping, tenant scoping, memory, and the
natural-language reply.
"""
from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .auth import Principal, require_permission, tenant_of
from ._builder_v3_helpers import (
    get_locale,
    step_type_vi,
    config_to_natural_vi,
    is_confirm_message,
    get_memory_store,
    retrieve_citations,
    REPLY_TEMPLATES,
)

logger = logging.getLogger("agentos.api.builder_v3")

# No ``/api`` in the prefix: the ingress strips it (rules §5.6, TD-0561).
router = APIRouter(prefix="/ai", tags=["builder-v3"])

# config-sot P4 (§3D): the builder-v3 assist role tuple moved into the DB-overridable
# RBAC matrix as ``builder_v3.assist`` (default = workflow.publish + builders + admin).
# Code default lives in ``permissions.PERMISSIONS``.


# ── Request/Response models ──────────────────────────────────────────────────

class DraftWorkflowV3Request(BaseModel):
    session_id: str | None = None
    message: str = Field(..., max_length=4000)
    workflow_id: str | None = None
    template_id: str | None = None


class Citation(BaseModel):
    chunk_id: str = ""
    text: str = ""
    score: float = 0.0
    source: str = ""


class DraftWorkflowV3Response(BaseModel):
    session_id: str
    reply: str
    revised_dsl: dict[str, Any] | None = None
    graph_dsl: dict[str, Any] | None = None
    citations: list[Citation] = []
    validation: dict[str, Any] | None = None
    cycle_count: int = 0
    # F-10 / T-3.4: True when the draft came from the deterministic mock assembler
    # (LLM_MOCK=1 or no Anthropic key) rather than the real PEC/LLM path. The UI
    # shows an honest "auto-reply (AI not configured)" banner so a mock draft is
    # never mistaken for a real AI answer.
    mock: bool = False


class ExplainStepRequest(BaseModel):
    step: dict[str, Any]
    workflow_context: dict[str, Any] | None = None


class ExplainStepResponse(BaseModel):
    explanation: str
    citations: list[Citation] = []


class ValidateDSLPreSaveRequest(BaseModel):
    dsl: dict[str, Any]


class ValidationIssue(BaseModel):
    severity: str
    message: str
    fix: str = ""
    path: str = ""


class ValidateDSLPreSaveResponse(BaseModel):
    valid: bool
    issues: list[ValidationIssue] = []


class TestRunSyntheticRequest(BaseModel):
    dsl: dict[str, Any]


class TestRunSyntheticResponse(BaseModel):
    synthetic_input: dict[str, Any]
    steps_executed: int
    outputs_per_step: dict[str, Any]
    success: bool
    duration_ms: float


class SuggestScheduleRequest(BaseModel):
    workflow: dict[str, Any]


class SuggestScheduleResponse(BaseModel):
    cron: str
    retry: dict[str, Any]
    rationale: str
    citations: list[Citation] = []


# ── Helpers ──────────────────────────────────────────────────────────────────

def _run_pec_draft(
    task: str, tenant_id: str, *, history: list[dict], last_dsl: dict | None, locale: str,
) -> tuple[dict, int, dict, list[str]]:
    """Delegate drafting to the copilot (real LLM PEC, or deterministic mock).

    Returns ``(runtime_dsl, cycles, critique, security_events)``. The copilot
    auto-mocks when ``LLM_MOCK=1`` OR no Anthropic key is configured, so the
    keyless test suite stays deterministic and green.
    """
    from ..runtime.ai.builder_copilot import draft_workflow_copilot

    return draft_workflow_copilot(
        task, tenant_id=tenant_id, history=history, last_dsl=last_dsl,
        is_confirm=False, locale=locale,
    )


def _is_mock_mode() -> bool:
    """Mirror the copilot's auto-mock determinism so the route can flag a mock
    draft for the UI (F-10 / T-3.4). The copilot auto-mocks when ``LLM_MOCK=1`` OR
    no Anthropic key is configured; reproduce that here without re-running drafting.
    """
    from .config import llm_mock_enabled
    from ..runtime.ai.builder_copilot import _anthropic_key_configured

    return llm_mock_enabled() or not _anthropic_key_configured()


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/draft-workflow-v3", response_model=DraftWorkflowV3Response)
async def draft_workflow_v3(
    body: DraftWorkflowV3Request,
    request: Request,
    p: Principal = Depends(require_permission("builder_v3.assist")),
) -> DraftWorkflowV3Response:
    """Multi-turn workflow drafting with knowledge grounding and PEC pattern."""
    tenant_id = tenant_of(p)  # fail-closed: RAG citations + memory must be tenant-scoped
    session_id = body.session_id or f"bld_{uuid4().hex[:12]}"
    locale = get_locale(request)

    citations_raw = retrieve_citations(tenant_id, body.message)
    citations = [Citation(**c) for c in citations_raw]

    # Load session history from memory
    memory_key = f"builder_session.{session_id}"
    history: list[dict] = []
    last_dsl: dict | None = None
    review_index: int = 0
    try:
        with get_memory_store(tenant_id) as mem_store:
            existing = mem_store.get(memory_key, skill_id="builder_copilot_v3")
        if existing and existing.get("value"):
            val = existing["value"]
            history = val.get("messages", []) if isinstance(val, dict) else []
            last_dsl = val.get("last_dsl") if isinstance(val, dict) else None
            review_index = val.get("review_index", 0) if isinstance(val, dict) else 0
    except Exception as exc:
        logger.warning("Memory load failed: %s", exc)

    is_confirm = is_confirm_message(body.message, locale)

    critique: dict[str, Any] = {"approved": True, "reasons": [], "fixes": []}
    security_events: list[str] = []
    if is_confirm and last_dsl:
        runtime_dsl = last_dsl
        cycles = 0
        review_index += 1
    else:
        runtime_dsl, cycles, critique, security_events = _run_pec_draft(
            body.message, tenant_id, history=history, last_dsl=last_dsl, locale=locale,
        )
        if not is_confirm:
            review_index = 0
        # The response model has no security_events field (out of scope here); the
        # gateway already emits injection-defense metrics, so just log a detection.
        if security_events:
            logger.info("builder_v3 injection-defense events tenant=%s count=%d",
                        tenant_id, len(security_events))

    from ..runtime.ai.dsl_bridge import runtime_to_graph, validate_graph_with_configs
    from ..runtime.builder_dsl import validate_dsl as builder_validate_dsl

    graph_dsl = runtime_to_graph(runtime_dsl)
    graph_dsl["template_id"] = body.template_id or "ai-draft-v3"

    structural = builder_validate_dsl(graph_dsl)
    config_errors = validate_graph_with_configs(graph_dsl)
    valid = structural.ok and not config_errors
    all_errors = list(structural.errors) + [e["message"] for e in config_errors]

    nodes = graph_dsl.get("nodes", [])
    node_count = len(nodes)
    is_first_draft = len(history) <= 2 and not is_confirm

    t = REPLY_TEMPLATES.get(locale, REPLY_TEMPLATES["vi"])

    if is_first_draft and node_count > 0:
        lines = [t["team_intro"].format(n=node_count)]
        for i, node in enumerate(nodes):
            name = node.get("data", {}).get("skillName") or node.get("data", {}).get("label", f"Worker {i+1}")
            stype = node.get("data", {}).get("stepType", "")
            lines.append(f"• **{name}** — {step_type_vi(stype, locale)}")
        first = nodes[0]
        first_name = first.get("data", {}).get("skillName") or first.get("data", {}).get("label", "Worker 1")
        first_config = first.get("data", {}).get("config", {})
        first_type = first.get("data", {}).get("stepType", "")
        lines.append(t["review_start"].format(name=first_name))
        lines.extend(config_to_natural_vi(first_type, first_config, locale))
        lines.append(t["review_ask"])
        reply = "\n".join(lines)
    elif is_confirm and review_index < node_count:
        prev_idx = review_index - 1
        prev_name = nodes[prev_idx].get("data", {}).get("skillName") or f"Worker {prev_idx+1}" if prev_idx >= 0 else ""
        curr = nodes[review_index]
        curr_name = curr.get("data", {}).get("skillName") or curr.get("data", {}).get("label", f"Worker {review_index+1}")
        curr_config = curr.get("data", {}).get("config", {})
        curr_type = curr.get("data", {}).get("stepType", "")
        lines = []
        if prev_name:
            lines.append(t["skill_ready"].format(name=prev_name))
        lines.append(t["next_review"].format(name=curr_name, role=step_type_vi(curr_type, locale)))
        lines.extend(config_to_natural_vi(curr_type, curr_config, locale))
        lines.append(t["next_ask"])
        reply = "\n".join(lines)
    elif is_confirm and review_index >= node_count:
        reply = t["all_ready"].format(n=node_count)
    else:
        reply = t["updated"].format(n=node_count)
        if citations:
            reply += t["sources"].format(n=len(citations))
        if not valid:
            reply += t["errors"].format(n=len(all_errors))
        else:
            reply += "Team hợp lệ ✓"

    # Surface the critic's feedback (today it is invisible). When the critic did
    # NOT approve, show WHY — its reasons + suggested fixes — so the user/UI sees
    # the PEC loop's verdict instead of a silently-"Approved" draft.
    if not critique.get("approved", True):
        note_label = "Lưu ý từ kiểm duyệt" if locale.startswith("vi") else "Reviewer notes"
        reply += f"\n\n**{note_label}:**"
        for reason in critique.get("reasons", [])[:5]:
            reply += f"\n• {reason}"
        for fix in critique.get("fixes", [])[:5]:
            reply += f"\n→ {fix}"

    history.append({"role": "user", "content": body.message})
    history.append({"role": "assistant", "content": reply})
    try:
        with get_memory_store(tenant_id) as mem_store:
            mem_store.put(skill_id="builder_copilot_v3", key=memory_key,
                          value={"messages": history[-20:], "last_dsl": runtime_dsl,
                                 "review_index": review_index},
                          kind="short_term", ttl_seconds=3600)
    except Exception as exc:
        logger.warning("Memory persist failed: %s", exc)

    return DraftWorkflowV3Response(
        session_id=session_id, reply=reply, revised_dsl=runtime_dsl,
        graph_dsl=graph_dsl, citations=citations,
        validation={"valid": valid, "errors": all_errors}, cycle_count=cycles,
        mock=_is_mock_mode(),
    )


@router.post("/explain-step", response_model=ExplainStepResponse)
async def explain_step(body: ExplainStepRequest, p: Principal = Depends(require_permission("builder_v3.assist"))) -> ExplainStepResponse:
    tenant_id = tenant_of(p)  # fail-closed: RAG citations + memory must be tenant-scoped
    from ..runtime.ai.llm_stub import stub_explain_step
    explanation = stub_explain_step(body.step)
    citations_raw = retrieve_citations(tenant_id, f"workflow step {body.step.get('type', '')}")
    return ExplainStepResponse(explanation=explanation, citations=[Citation(**c) for c in citations_raw])


@router.post("/validate-dsl-pre-save", response_model=ValidateDSLPreSaveResponse)
async def validate_dsl_pre_save(body: ValidateDSLPreSaveRequest, p: Principal = Depends(require_permission("builder_v3.assist"))) -> ValidateDSLPreSaveResponse:
    from ..runtime.builder_dsl import validate_dsl as builder_validate_dsl
    from ..runtime.ai.dsl_bridge import validate_graph_with_configs
    from ..runtime.ai.llm_stub import stub_validate_dsl

    structural = builder_validate_dsl(body.dsl)
    config_errors = validate_graph_with_configs(body.dsl)
    ai_issues = stub_validate_dsl(body.dsl)

    issues: list[ValidationIssue] = []
    for err in structural.errors:
        issues.append(ValidationIssue(severity="error", message=err))
    for err in config_errors:
        issues.append(ValidationIssue(severity="error", message=err.get("message", ""), path=err.get("path", "")))
    for ai_issue in ai_issues:
        issues.append(ValidationIssue(severity=ai_issue.get("severity", "warning"), message=ai_issue.get("message", ""), fix=ai_issue.get("fix", "")))

    return ValidateDSLPreSaveResponse(valid=len(issues) == 0, issues=issues)


@router.post("/test-run-synthetic", response_model=TestRunSyntheticResponse)
async def test_run_synthetic(body: TestRunSyntheticRequest, p: Principal = Depends(require_permission("builder_v3.assist"))) -> TestRunSyntheticResponse:
    from ..runtime.ai.llm_stub import stub_test_run_synthetic
    return TestRunSyntheticResponse(**stub_test_run_synthetic(body.dsl))


@router.post("/suggest-schedule", response_model=SuggestScheduleResponse)
async def suggest_schedule(body: SuggestScheduleRequest, p: Principal = Depends(require_permission("builder_v3.assist"))) -> SuggestScheduleResponse:
    tenant_id = tenant_of(p)  # fail-closed: RAG citations + memory must be tenant-scoped
    from ..runtime.ai.llm_stub import stub_suggest_schedule
    suggestion = stub_suggest_schedule(body.workflow)
    citations_raw = retrieve_citations(tenant_id, "workflow schedule retry configuration")
    return SuggestScheduleResponse(cron=suggestion["cron"], retry=suggestion["retry"], rationale=suggestion["rationale"], citations=[Citation(**c) for c in citations_raw])
