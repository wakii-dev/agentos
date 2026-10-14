"""AI workflow endpoints — /ai/* routes.

Extracted from app.py: draft-workflow, suggest-config, explain-validation, chat.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import Principal, current_principal, require_permission
from .rate_limit_redis import quota_guard

logger = logging.getLogger("agentops.api.routes_ai")

router = APIRouter(prefix="/ai", tags=["ai"])

# config-sot P4 (§3D): the builder-publish role tuple moved into the DB-overridable
# RBAC matrix as ``builder.publish`` (shared with routes_builder; default =
# workflow.publish + builders + admin). Chat below stays on ``current_principal``.
# Code default lives in ``permissions.PERMISSIONS``.


# ── Helpers ──────────────────────────────────────────────────────────────────

def _build_workflow_tool_schema() -> dict:
    """Build Anthropic tool schema from agent_types registry."""
    from ..runtime.agent_types import list_archetypes, get_config_schema

    step_schemas = []
    for at in list_archetypes():
        tid = at["type_id"]
        cfg = get_config_schema(tid)
        step_schemas.append({
            "type": "object",
            "required": ["id", "type"],
            "properties": {
                "id": {"type": "string"},
                "type": {"type": "string", "const": tid},
                "title": {"type": "string"},
                "config": cfg,
                "depends_on": {"type": "array", "items": {"type": "string"}},
            },
        })
    return {
        "name": "create_workflow",
        "description": "Create a workflow DSL with steps array. Each step has id, type, title, config, depends_on.",
        "input_schema": {
            "type": "object",
            "required": ["steps"],
            "properties": {
                "steps": {"type": "array", "items": {"oneOf": step_schemas}},
            },
        },
    }


def _extract_tool_input(response: Any, tool_name: str) -> dict | None:
    """Extract tool_use input from Anthropic response."""
    content = getattr(response, "content", None) or []
    for block in content:
        if getattr(block, "type", None) == "tool_use" and getattr(block, "name", None) == tool_name:
            return getattr(block, "input", None)
    raw = getattr(response, "raw_response", None)
    if raw:
        raw_content = getattr(raw, "content", None) or []
        for block in raw_content:
            if getattr(block, "type", None) == "tool_use" and getattr(block, "name", None) == tool_name:
                return getattr(block, "input", None)
    return None


def _enforce_security_invariants(dsl: dict) -> dict:
    """Force human-in-loop on action steps regardless of AI output."""
    for step in dsl.get("steps", []):
        if step.get("type") == "action":
            cfg = step.setdefault("config", {})
            cfg["requires_approval"] = True
            cfg["dry_run_default"] = True
        cfg = step.get("config") or {}
        cfg.pop("permissions", None)
        cfg.pop("approver_roles", None)
    return dsl


# ── Models ───────────────────────────────────────────────────────────────────

class DraftWorkflowBody(BaseModel):
    description: str
    template_id: str | None = None
    metadata: dict[str, Any] | None = None


class AIDraftResponse(BaseModel):
    graph_dsl: dict[str, Any]
    runtime_dsl: dict[str, Any]
    validation: dict[str, Any]
    explanation: str
    audit_id: str | None = None
    # F-10 / T-3.4: this v1 endpoint fail-HARDS with 503 when no LLM key is
    # configured (it never silently mocks), so a real draft here is always a
    # genuine AI answer → mock=False. The field exists so the UI can render the
    # same honest "auto-reply (AI not configured)" banner uniformly across copilot
    # surfaces; the builder_v3 path (which DOES auto-mock) sets it true.
    mock: bool = False


class SuggestConfigBody(BaseModel):
    step_type: str
    sample_metadata: dict[str, Any]
    sample_rows: list[dict[str, Any]] | None = None
    user_hint: str | None = None


class SuggestConfigResponse(BaseModel):
    config_patch: dict[str, Any]
    explanation: str
    fallback: bool
    redaction_applied: bool


class ExplainValidationBody(BaseModel):
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    metadata: dict[str, Any] | None = None


class ExplainValidationResponse(BaseModel):
    raw_errors: list[dict[str, Any]]
    explanation: str
    suggested_fixes: list[str]
    fallback: bool


class AIChatRequest(BaseModel):
    message: str = Field(..., max_length=4000)
    context: dict = {}
    history: list[dict] = Field(default_factory=list, max_length=10)


# ── Rate limiting ────────────────────────────────────────────────────────────
# The former per-process in-memory limiter (``_ai_rate`` dict, 20 rpm/user) is
# replaced by the shared Redis quota component (``rate_limit_redis.quota_guard``,
# R-8) applied as a dependency on every /ai route below — so the limit holds across
# API replicas instead of being multiplied per-pod.


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/draft-workflow")
async def ai_draft_workflow(
    body: DraftWorkflowBody,
    p: Principal = Depends(require_permission("builder.publish")),
    _q: Principal = Depends(quota_guard),
) -> AIDraftResponse:
    """Generate workflow draft from NL description via Claude tool-use."""
    from ..runtime.ai.llm_service import LLMService, LLMUnavailableError
    from ..runtime.ai.dsl_bridge import runtime_to_graph, validate_graph_with_configs
    from ..runtime.ai.redactor import Redactor, PolicyRegistry
    from ..runtime.builder_dsl import validate_dsl as builder_validate_dsl

    policy = PolicyRegistry.get_instance().get("finance", "r1_nl_to_dsl")
    redacted_desc, _token_map = Redactor().redact(body.description, policy)

    tool_schema = _build_workflow_tool_schema()

    system_prompt = (
        "You are a workflow design assistant for AgentOps finance reconciliation. "
        "Generate a runtime workflow DSL based on the user's natural-language description. "
        "Use ONLY the provided agent types. "
        "NEVER set requires_approval=false or dry_run_default=false. "
        "NEVER set permissions or approver_roles — those are governed by the platform. "
        "Return via the create_workflow tool only."
    )
    user_prompt = f"<user_description>\n{redacted_desc}\n</user_description>"

    try:
        svc = LLMService()
        response = svc.complete(
            feature="r1_nl_to_dsl",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_tier="standard",
            tools=[tool_schema],
            cache_static=True,
            metadata={
                "tenant_id": (p.tenant_id or "synthetic"),
                "domain": "finance",
                "actor": p.username,
                "template_id": body.template_id,
                "dataset_kind": "synthetic",
                "redaction_applied": True,
                "redaction_policy_key": "finance/r1_nl_to_dsl",
            },
        )
    except LLMUnavailableError as exc:
        raise HTTPException(503, f"AI not available: {exc}")

    runtime_dsl = _extract_tool_input(response, "create_workflow")
    if not runtime_dsl:
        raise HTTPException(500, "AI response missing workflow tool output")

    runtime_dsl = _enforce_security_invariants(runtime_dsl)

    graph_dsl = runtime_to_graph(runtime_dsl)
    graph_dsl["template_id"] = body.template_id or "ai-draft"

    for node in graph_dsl.get("nodes", []):
        node.setdefault("data", {})
        node["data"]["_ai_generated"] = True

    structural = builder_validate_dsl(graph_dsl)
    config_errors = validate_graph_with_configs(graph_dsl)

    valid = structural.ok and not config_errors
    all_errors = list(structural.errors) + [e["message"] for e in config_errors]
    all_details = list(structural.error_details) + config_errors

    return AIDraftResponse(
        graph_dsl=graph_dsl,
        runtime_dsl=runtime_dsl,
        validation={"valid": valid, "errors": all_errors, "details": all_details},
        explanation=f'AI đề xuất {len(graph_dsl["nodes"])} bước workflow. Vui lòng kiểm tra và chỉnh sửa trước khi save.',
    )


@router.post("/suggest-config")
async def ai_suggest_config(
    body: SuggestConfigBody,
    p: Principal = Depends(require_permission("builder.publish")),
    _q: Principal = Depends(quota_guard),
) -> SuggestConfigResponse:
    """Suggest config patch for a step based on sample metadata + optional user hint."""
    from ..runtime.ai.llm_service import LLMService, LLMUnavailableError
    from ..runtime.ai.redactor import Redactor, PolicyRegistry
    from ..runtime.ai.dsl_bridge import validate_node_config
    from ..runtime.agent_types import get_config_schema

    try:
        config_schema = get_config_schema(body.step_type)
    except KeyError:
        raise HTTPException(400, f"unknown step_type: {body.step_type}")

    bounded_rows = (body.sample_rows or [])[:10]

    policy = PolicyRegistry.get_instance().get("finance", "r2_sample")
    payload_to_redact = {"metadata": body.sample_metadata, "rows": bounded_rows, "hint": body.user_hint or ""}
    redacted, _ = Redactor().redact(payload_to_redact, policy)

    system_prompt = (
        f"You are a data-config assistant for AgentOps. Suggest config for a {body.step_type} step "
        f"based on the redacted sample. Return via the suggest_config tool. "
        f"Only set fields you are confident about; leave others unset."
    )
    user_prompt = (
        f'<sample_metadata>{json.dumps(redacted["metadata"], ensure_ascii=False)}</sample_metadata>\n'
        f'<sample_rows>{json.dumps(redacted["rows"], ensure_ascii=False)}</sample_rows>\n'
        f'<user_hint>{redacted["hint"]}</user_hint>'
    )

    tool = {
        "name": "suggest_config",
        "description": f"Suggest config patch for a {body.step_type} step.",
        "input_schema": config_schema,
    }

    try:
        svc = LLMService()
        response = svc.complete(
            feature="r2_suggest_config",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_tier="light",
            tools=[tool],
            cache_static=True,
            metadata={
                "tenant_id": (p.tenant_id or "synthetic"),
                "domain": "finance",
                "actor": p.username,
                "dataset_kind": "synthetic",
                "redaction_applied": True,
                "redaction_policy_key": "finance/r2_sample",
            },
        )
        config_patch = _extract_tool_input(response, "suggest_config") or {}

        synthetic_node = {"id": "preview", "type": body.step_type, "data": {"stepType": body.step_type, **config_patch}}
        errors = validate_node_config(synthetic_node)
        if errors:
            for err in errors:
                path = err.get("path", "")
                if ".data." in path:
                    field_name = path.split(".data.", 1)[1].split(".")[0]
                    config_patch.pop(field_name, None)

        return SuggestConfigResponse(
            config_patch=config_patch,
            explanation=f"AI đề xuất {len(config_patch)} fields cho {body.step_type}.",
            fallback=False,
            redaction_applied=True,
        )
    except LLMUnavailableError:
        return SuggestConfigResponse(
            config_patch={},
            explanation="AI tạm thời không khả dụng; vui lòng điền config thủ công.",
            fallback=True,
            redaction_applied=True,
        )


@router.post("/explain-validation")
async def ai_explain_validation(
    body: ExplainValidationBody,
    p: Principal = Depends(require_permission("builder.publish")),
    _q: Principal = Depends(quota_guard),
) -> ExplainValidationResponse:
    """Wrap /validate errors with Vietnamese explanation + fix suggestions."""
    from ..runtime.ai.llm_service import LLMService, LLMUnavailableError
    from ..runtime.ai.dsl_bridge import validate_graph_with_configs
    from ..runtime.builder_dsl import validate_dsl as builder_validate_dsl

    definition = {"nodes": body.nodes, "edges": body.edges, "metadata": body.metadata or {}}
    structural = builder_validate_dsl(definition)
    config_errors = validate_graph_with_configs(definition)
    all_details = list(structural.error_details) + config_errors

    if not all_details:
        return ExplainValidationResponse(raw_errors=[], explanation="Workflow hợp lệ.", suggested_fixes=[], fallback=False)

    try:
        svc = LLMService()
        resp = svc.complete(
            feature="r3_explain_validation",
            system_prompt="Giải thích lỗi validation workflow tiếng Việt. Trả lời ngắn gọn.",
            user_prompt=f"Errors: {json.dumps(all_details, ensure_ascii=False)}",
            model_tier="light",
            cache_static=True,
            metadata={"tenant_id": (p.tenant_id or "synthetic"), "domain": "finance", "actor": p.username, "dataset_kind": "synthetic"},
        )
        explanation = resp.text
        suggested_fixes = [line.strip("- ").strip() for line in resp.text.splitlines() if line.strip().startswith("-")]
        return ExplainValidationResponse(raw_errors=all_details, explanation=explanation, suggested_fixes=suggested_fixes, fallback=False)
    except LLMUnavailableError:
        return ExplainValidationResponse(
            raw_errors=all_details,
            explanation=f"Có {len(all_details)} lỗi validation. Vui lòng sửa theo danh sách raw_errors bên dưới.",
            suggested_fixes=[],
            fallback=True,
        )


@router.post("/chat")
async def ai_chat(
    body: AIChatRequest,
    p: Principal = Depends(current_principal),
    _q: Principal = Depends(quota_guard),
) -> dict:
    from .config import settings
    if not settings.anthropic_api_key:
        return {"response": "AI assistant is not configured.", "error": True}

    from ..runtime.ai.llm_service import LLMService, LLMUnavailableError

    system_prompt = (
        "You are an AI assistant for AgentOps, a workflow automation platform for finance teams. "
        "Help users with: configuring agents, setting up workflows, understanding run results, "
        "debugging errors, and suggesting filter rules or workflow connections. "
        "Be concise and actionable. Respond in Vietnamese if the user writes in Vietnamese."
    )
    if body.context:
        page = str(body.context.get("page", ""))[:100]
        system_prompt += f"\n\nUser is currently on page: {page}"
        if body.context.get("entity_type"):
            system_prompt += f"\nViewing {str(body.context['entity_type'])[:50]}: {str(body.context.get('entity_id', ''))[:50]}"

    history = [{"role": h["role"], "content": str(h["content"])[:4000]} for h in body.history[-10:]]

    try:
        resp = LLMService().complete(
            feature="chat",
            system_prompt=system_prompt,
            user_prompt=body.message,
            model_tier="standard",
            history=history,
            max_tokens=1024,
            cache_static=False,
            metadata={"tenant_id": (p.tenant_id or "__default__"), "actor": p.username},
        )
        return {"response": resp.text, "error": False}
    except LLMUnavailableError as exc:
        logger.warning("AI chat error: %s", exc)
        return {"response": "AI service temporarily unavailable. Please try again.", "error": True}
    except Exception as exc:
        logger.warning("AI chat error: %s", exc)
        return {"response": "AI service temporarily unavailable. Please try again.", "error": True}
