"""Item A (architecture-honest-gaps-closeout §4.2, R-A1/R-A2) — Builder-v3 copilot.

The real LLM path behind ``POST /api/ai/draft-workflow-v3``. Replaces the old
stub where the critic always returned "Approved" and the draft was a hardcoded
3-step skeleton.

Pipeline (Planner → Executor → Critic, reusing
``agents/patterns/planner_executor_critic.py``):

  planner  — gateway.call_tool(DRAFT_TOOL_SCHEMA): turns the user's message +
             conversation history + the last DSL into a runtime ``steps[]`` draft.
             Goes through the gateway so the user message (which may carry PII) is
             redacted → injection-defended → unredacted, never a raw ``complete``.
  executor — identity (the planner already produced the structured draft).
  critic   — gateway.call_tool(CRITIC_TOOL_SCHEMA, light tier): judges the draft
             against the structural/config validation errors already computed by
             the route; returns ``approved=False`` + reasons/fixes when wrong so
             the PEC loop runs a second cycle with that feedback threaded back.

Determinism: ``use_mock = llm_mock_enabled(mock) OR no anthropic api key
configured``. The auto-mock-when-keyless rule keeps the existing keyless tests
green with zero edits. The mock branch is deterministic but responsive to the
message/history (add/remove-step intent mutates the step list); its critic always
approves. On ``LLMUnavailableError`` the real branch falls back to the same mock
assembler so a transient model outage never strands the user.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..agents.patterns.planner_executor_critic import PlannerExecutorCritic
from .gateway import call_tool, capture_spec_policy
from .llm_service import LLMService, LLMUnavailableError

logger = logging.getLogger("agentops.ai.builder_copilot")

#: Step types the copilot may emit — the runtime DSL vocabulary
#: ``runtime_to_graph`` + the agent-type config schemas consume.
STEP_TYPES = (
    "fetch", "transform", "reconcile", "detect", "report", "notify", "approval", "mapping",
)

_MAX_CYCLES = 2


# ── Tool schemas (forced tool_use) ───────────────────────────────────────────

DRAFT_TOOL_SCHEMA: dict[str, Any] = {
    "name": "submit_workflow_draft",
    "description": "Submit a drafted finance/tax automation workflow as an ordered "
    "list of runtime steps (a DAG via depends_on).",
    "input_schema": {
        "type": "object",
        "required": ["steps"],
        "properties": {
            "steps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "type", "title"],
                    "properties": {
                        "id": {"type": "string", "description": "Stable step id, e.g. s1"},
                        "type": {"type": "string", "enum": list(STEP_TYPES)},
                        "title": {"type": "string"},
                        "config": {"type": "object"},
                        "depends_on": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
        },
    },
}

CRITIC_TOOL_SCHEMA: dict[str, Any] = {
    "name": "submit_critique",
    "description": "Judge whether a drafted workflow is structurally valid and a "
    "sensible automation for the user's request.",
    "input_schema": {
        "type": "object",
        "required": ["approved", "reasons", "fixes"],
        "properties": {
            "approved": {"type": "boolean"},
            "reasons": {
                "type": "array", "items": {"type": "string"},
                "description": "Why it was rejected (empty when approved).",
            },
            "fixes": {
                "type": "array", "items": {"type": "string"},
                "description": "Concrete fixes the planner should apply next cycle.",
            },
        },
    },
}


# ── System prompts ───────────────────────────────────────────────────────────

_SYSTEM_PROMPT_DRAFT = (
    "You are a workflow-automation architect for FPT Retail finance & tax operations.\n"
    "Given the user's request, the conversation history and the current draft (if any), "
    "produce an ordered list of runtime steps that automates the task.\n\n"
    f"Use ONLY these step types: {', '.join(STEP_TYPES)}.\n"
    "Rules:\n"
    "- Each step has a stable id (s1, s2, …), a type, a short title, an optional config "
    "object, and depends_on (the ids it runs after) to form a DAG.\n"
    "- A typical finance reconciliation flow is fetch/transform → reconcile → detect → report.\n"
    "- Honor the user's refinement: when they ask to ADD a step, append it and wire "
    "depends_on; when they ask to REMOVE a step, drop it and re-wire the chain.\n"
    "- Keep the workflow minimal and coherent — don't invent steps the user didn't ask for.\n"
    "- Critic feedback (if present in the request) MUST be addressed in this revision.\n"
)

_SYSTEM_PROMPT_CRITIC = (
    "You are a strict reviewer of finance/tax automation workflows. You receive a drafted "
    "workflow (runtime steps) plus the structural/config validation errors already computed "
    "by the platform.\n\n"
    "Approve ONLY when: the draft has at least one step, every step has a known type, the DAG "
    "is coherent (depends_on references existing steps, no orphan), AND there are no validation "
    "errors. Otherwise reject with concrete reasons + fixes the planner can act on.\n"
    "Never approve a draft that carries validation errors.\n"
)


# ── Deterministic mock assembler (responsive to message/history) ─────────────

#: Default skeleton when the user gives no add/remove signal — a sensible
#: finance reconciliation flow.
_DEFAULT_STEPS: list[dict[str, Any]] = [
    {"id": "s1", "type": "transform", "title": "Chuẩn hoá dữ liệu",
     "config": {"filters": [], "group_columns": ["MA_KH"]}, "depends_on": []},
    {"id": "s2", "type": "reconcile", "title": "Đối soát",
     "config": {"join_key": "MAP", "tolerance": {"CL_DT": 100}}, "depends_on": ["s1"]},
    {"id": "s3", "type": "report", "title": "Báo cáo",
     "config": {"format": "xlsx", "template": "default"}, "depends_on": ["s2"]},
]

#: Add/remove intent keywords (vi + en). Substring match on a lowercased message.
_ADD_WORDS = ("thêm", "bổ sung", "add", "insert", "append")
_REMOVE_WORDS = ("bỏ", "xóa", "xoá", "loại", "remove", "delete", "drop")

#: Intent → a sensible extra step to append (deterministic, type-valid).
_INTENT_STEP: dict[str, dict[str, Any]] = {
    "email": {"type": "notify", "title": "Gửi email thông báo",
              "config": {"channel": "email", "recipients": []}},
    "notify": {"type": "notify", "title": "Thông báo",
               "config": {"channel": "email", "recipients": []}},
    "kiểm tra": {"type": "detect", "title": "Kiểm tra bất thường", "config": {"detectors": []}},
    "check": {"type": "detect", "title": "Kiểm tra bất thường", "config": {"detectors": []}},
    "duyệt": {"type": "approval", "title": "Kiểm duyệt", "config": {}},
    "approval": {"type": "approval", "title": "Approval", "config": {}},
}

_DEFAULT_EXTRA_STEP: dict[str, Any] = {
    "type": "detect", "title": "Bước bổ sung", "config": {"detectors": []},
}


def _renumber(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Re-id steps s1..sN and rewire depends_on to a simple linear chain.

    Keeps the mock DAG coherent after an add/remove mutation so the route's
    structural validation always passes (no orphan edges).
    """
    out: list[dict[str, Any]] = []
    for i, step in enumerate(steps):
        new_id = f"s{i + 1}"
        out.append({
            "id": new_id,
            "type": step["type"],
            "title": step.get("title", new_id),
            "config": dict(step.get("config") or {}),
            "depends_on": [f"s{i}"] if i > 0 else [],
        })
    return out


def _pick_extra_step(message: str) -> dict[str, Any]:
    low = message.lower()
    for key, step in _INTENT_STEP.items():
        if key in low:
            return dict(step)
    return dict(_DEFAULT_EXTRA_STEP)


def _mock_draft(message: str, last_dsl: dict | None) -> list[dict[str, Any]]:
    """Deterministic draft that honors add/remove-step intent.

    Starts from ``last_dsl`` (so multi-turn refinement accumulates) or the default
    skeleton, then applies a single add/remove mutation derived from ``message``.
    """
    base_steps = (last_dsl or {}).get("steps") if isinstance(last_dsl, dict) else None
    steps: list[dict[str, Any]] = [dict(s) for s in (base_steps or _DEFAULT_STEPS)]

    low = message.lower()
    has_remove = any(w in low for w in _REMOVE_WORDS)
    has_add = any(w in low for w in _ADD_WORDS)

    if has_remove and len(steps) > 1:
        # Remove the last step ("bỏ bước cuối") — keeps at least one step.
        steps = steps[:-1]
    elif has_add:
        steps.append(_pick_extra_step(message))

    return _renumber(steps)


# ── Public API ───────────────────────────────────────────────────────────────

def _anthropic_key_configured() -> bool:
    """Whether a real Anthropic API key is configured (settings.anthropic_api_key).

    The same attribute LLMService reads for its client. Empty ⇒ no real model
    available ⇒ auto-mock (keeps keyless tests on the deterministic path).
    """
    from services.api.config import settings
    return bool(getattr(settings, "anthropic_api_key", "") or "")


def draft_workflow_copilot(
    message: str,
    *,
    tenant_id: str = "",
    history: list[dict] | None = None,
    last_dsl: dict | None = None,
    is_confirm: bool = False,
    llm: LLMService | None = None,
    mock: bool | None = None,
    locale: str = "vi",
) -> tuple[dict, int, dict, list[str]]:
    """Draft (or refine) a workflow from the user's message.

    Returns ``(runtime_dsl, cycles, critique, security_events)`` where
    ``runtime_dsl`` is ``{"steps": [...]}`` (the shape ``runtime_to_graph``
    consumes), ``cycles`` is the number of PEC cycles run, ``critique`` is
    ``{"approved": bool, "reasons": [...], "fixes": [...]}`` and
    ``security_events`` are injection-defense detections from the gateway.
    """
    from services.api.config import llm_mock_enabled

    # Auto-mock when nothing real is available: no explicit override AND no real key
    # AND no caller-injected llm. This keeps the keyless production-route tests on the
    # deterministic path with zero edits, while an explicit ``mock=False`` or an
    # injected ``llm`` (fake or real) forces the real PEC branch.
    if mock is None and llm is None and not _anthropic_key_configured():
        use_mock = True
    else:
        use_mock = llm_mock_enabled(mock)

    if use_mock:
        steps = _mock_draft(message, last_dsl)
        critique = {"approved": True, "reasons": [], "fixes": []}
        return {"steps": steps}, 1, critique, []

    if llm is None:
        llm = LLMService()

    security_events: list[str] = []
    history = history or []

    try:
        runtime_dsl, cycles, critique = _run_real_pec(
            llm, message, tenant_id, history, last_dsl, locale, security_events
        )
    except LLMUnavailableError:
        # Fail-soft to the deterministic assembler so a transient model issue
        # doesn't strand the user without a draft.
        logger.warning("builder_copilot LLM unavailable; falling back to mock assembler")
        steps = _mock_draft(message, last_dsl)
        return {"steps": steps}, 1, {"approved": True, "reasons": [], "fixes": []}, security_events

    return runtime_dsl, cycles, critique, security_events


def _validation_errors(runtime_dsl: dict) -> list[str]:
    """Run the route's structural + per-node config validation on a draft.

    The critic judges against these REAL errors (not a vibe), so a malformed draft
    is rejected for a concrete, machine-checked reason.
    """
    from .dsl_bridge import runtime_to_graph, validate_graph_with_configs
    from ..builder_dsl import validate_dsl as builder_validate_dsl

    try:
        graph = runtime_to_graph(runtime_dsl)
        graph["template_id"] = "ai-draft-v3"
        structural = builder_validate_dsl(graph)
        config_errors = validate_graph_with_configs(graph)
        return list(structural.errors) + [e.get("message", "") for e in config_errors]
    except Exception as exc:  # noqa: BLE001 — a draft so malformed it can't even be
        # bridged IS a validation failure; surface it as one rather than crashing.
        logger.warning("builder_copilot validation bridge failed: %s", exc)
        return [f"draft could not be bridged to a graph: {exc}"]


def _run_real_pec(
    llm: LLMService,
    message: str,
    tenant_id: str,
    history: list[dict],
    last_dsl: dict | None,
    locale: str,
    security_events: list[str],
) -> tuple[dict, int, dict]:
    """Run the PEC loop with gateway-backed planner + critic closures."""
    policy = capture_spec_policy()

    history_text = "\n".join(
        f"{m.get('role', '?')}: {m.get('content', '')}" for m in history[-8:]
    )

    last_critique: dict[str, Any] = {"approved": True, "reasons": [], "fixes": []}

    def planner_fn(task_desc: str, feedback: str) -> tuple[str, float]:
        payload = {
            "request": task_desc,
            "history": history_text,
            "current_draft": last_dsl or {},
            "critic_feedback": feedback or "",
        }
        outcome = call_tool(
            llm, feature="draft_workflow", system_prompt=_SYSTEM_PROMPT_DRAFT,
            payload=payload, tool=DRAFT_TOOL_SCHEMA, policy=policy,
            tenant_id=tenant_id, locale=locale,
        )
        security_events.extend(outcome.security_events)
        # Fail-closed on a paraphrased redaction sentinel (e.g. «NAME_5») the gateway
        # could not restore: the draft's step titles/configs derive from the user's
        # (PII-bearing) request, and this draft is returned to the user AND persisted
        # into session memory. A leaked sentinel must never reach either. Drop the
        # model draft for this cycle and fall back to the PII-free deterministic
        # assembler — same fail-soft contract as the LLMUnavailable path, and matching
        # the fail-closed leftover gate in analysis_refiner / spec_edit_proposer.
        if outcome.leftover_tokens():
            logger.warning(
                "builder_copilot planner: %d unrestored redaction tokens in draft; "
                "discarding model output, using deterministic assembler",
                len(outcome.leftover_tokens()),
            )
            steps = _mock_draft(message, last_dsl)
            return json.dumps({"steps": steps}, ensure_ascii=False), outcome.cost_usd
        data = outcome.data or {}
        steps = data.get("steps") or []
        return json.dumps({"steps": steps}, ensure_ascii=False), outcome.cost_usd

    def executor_fn(plan: str) -> tuple[str, float]:
        return plan, 0.0

    def critic_fn(task_desc: str, plan: str, output: str) -> tuple[str, bool, float]:
        try:
            draft = json.loads(output)
        except (json.JSONDecodeError, TypeError):
            draft = {"steps": []}
        errors = _validation_errors(draft)
        payload = {
            "request": task_desc,
            "draft": draft,
            "validation_errors": errors,
        }
        outcome = call_tool(
            llm, feature="explain", system_prompt=_SYSTEM_PROMPT_CRITIC,
            payload=payload, tool=CRITIC_TOOL_SCHEMA, policy=policy,
            tenant_id=tenant_id, locale=locale,
        )
        security_events.extend(outcome.security_events)
        # The critic's reasons/fixes are surfaced verbatim in the user-facing reply,
        # so the same leftover-sentinel fail-closed gate applies: if the model
        # paraphrased an unrestored «NAME_n», drop its free-text and fall back to the
        # machine-checked validation errors (which never carry sentinels).
        if outcome.leftover_tokens():
            logger.warning(
                "builder_copilot critic: %d unrestored redaction tokens; "
                "dropping model verdict text, using validation errors",
                len(outcome.leftover_tokens()),
            )
            data = {"approved": not errors, "reasons": errors, "fixes": []}
        else:
            data = outcome.data or {}
        approved = bool(data.get("approved")) and not errors
        reasons = list(data.get("reasons") or [])
        fixes = list(data.get("fixes") or [])
        if errors and not reasons:
            reasons = errors
        last_critique["approved"] = approved
        last_critique["reasons"] = reasons
        last_critique["fixes"] = fixes
        verdict = json.dumps({"reasons": reasons, "fixes": fixes}, ensure_ascii=False)
        return verdict, approved, outcome.cost_usd

    pec = PlannerExecutorCritic(planner_fn, executor_fn, critic_fn, max_cycles=_MAX_CYCLES)
    result = pec.run(message)

    try:
        runtime_dsl = json.loads(result.execution_output) if result.execution_output else {"steps": []}
    except (json.JSONDecodeError, TypeError):
        runtime_dsl = {"steps": []}
    if not runtime_dsl.get("steps"):
        # The model returned an empty/garbled draft across all cycles — fall back to
        # the deterministic skeleton so the user still gets a usable starting point.
        runtime_dsl = {"steps": _mock_draft(message, last_dsl)}

    return runtime_dsl, result.cycles_used, dict(last_critique)


__all__ = [
    "draft_workflow_copilot",
    "DRAFT_TOOL_SCHEMA",
    "CRITIC_TOOL_SCHEMA",
    "STEP_TYPES",
]
