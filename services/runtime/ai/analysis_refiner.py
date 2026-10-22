"""Refine analysis via user chat — LLM updates the structured analysis based on feedback."""
from __future__ import annotations

import logging
from typing import Any

from ._job_analyzer_schema_parts import (
    BUSINESS_RULE_ITEM_SCHEMA, DATA_SOURCE_ITEM_SCHEMA, HUMAN_GATE_ITEM_SCHEMA,
    NOTIFY_PROPERTY, OPERATION_ITEM_SCHEMA, SYSTEM_ACTIONS_PROPERTY,
)
from .analysis_confidence import apply_grounded_confidence
from .gateway import call_tool, capture_spec_policy
from .llm_service import LLMService, LLMUnavailableError

logger = logging.getLogger(__name__)


def _reground(analysis: dict[str, Any]) -> dict[str, Any]:
    """Re-apply the GROUNDED confidence after a refine (UX-trust consistency).

    A refine re-emits a FULL analysis — in real mode the model produces a fresh raw
    ``confidence`` self-score. Without this, a refine would revert the badge from the
    grounded headline back to the model's gut-feel. Delegates to the SINGLE demotion
    contract owner (``apply_grounded_confidence``) so this door, the first analyze and
    the chat refine can never drift on what "re-ground" means.
    """
    return apply_grounded_confidence(analysis)

_REFINE_TOOL = {
    "name": "submit_refined_analysis",
    "description": "Submit the updated analysis after incorporating user feedback",
    "input_schema": {
        "type": "object",
        "required": ["analysis", "reply"],
        "properties": {
            "analysis": {
                "type": "object",
                "description": "The full updated analysis object with user's changes incorporated",
                "required": ["domain_detected", "confidence", "data_sources", "business_rules", "decision_points", "human_gates", "summary"],
                "properties": {
                    "domain_detected": {"type": "string"},
                    "confidence": {"type": "number"},
                    # Same item schema as submit_analysis — `role` must be expressible here
                    # too, or a refine turns a deliverable back into an upload input.
                    "data_sources": {"type": "array", "items": DATA_SOURCE_ITEM_SCHEMA},
                    # Same item schema as submit_analysis (mcp-enablement R-4).
                    "system_actions": SYSTEM_ACTIONS_PROPERTY,
                    # Same item schema as submit_analysis — a threshold the user states in
                    # words ("lệch quá 1.000 đồng") must be expressible as the structured
                    # ``check`` here too, or the refine that ADDS the rule leaves the check
                    # step a scaffold the activate gate blocks (G-5, 2026-10-18).
                    "business_rules": {"type": "array", "items": BUSINESS_RULE_ITEM_SCHEMA},
                    "decision_points": {"type": "array", "items": {"type": "object"}},
                    # Loose items (as before) — only ``quote`` is described here.
                    "human_gates": {"type": "array", "items": {
                        "type": "object", "properties": HUMAN_GATE_ITEM_SCHEMA["properties"]}},
                    # Same as submit_analysis: "gửi kết quả cho em" in a chat turn adds it.
                    "notify": NOTIFY_PROPERTY,
                    "summary": {"type": "string"},
                    "clarification_needed": {"type": "array", "items": {"type": "string"}},
                    # Same item schema as submit_analysis: an operation carries the user's
                    # words (``quote``) and a rule its ``rule`` evidence — the op grounding
                    # gate keeps only what they bear out (``_op_grounding``).
                    "detailed_operations": {"type": "array", "items": OPERATION_ITEM_SCHEMA},
                },
            },
            "reply": {
                "type": "string",
                "description": "Brief reply to user explaining what was changed",
            },
        },
    },
}

_SYSTEM_PROMPT = (
    "You are a business analyst assistant. The user has uploaded a requirement document "
    "which was analyzed into a structured format. Now the user wants to refine/correct/add to the analysis.\n\n"
    "Rules:\n"
    "- Incorporate the user's feedback into the existing analysis.\n"
    "- Keep all existing data that wasn't contradicted by the user.\n"
    "- If user adds new requirements, add them to business_rules.\n"
    "- When a rule states a NUMERIC THRESHOLD (\"chênh lệch quá 1.000 đồng\", \"trên 5 "
    "lần\"), ALSO fill that rule's \"check\" object ({column_role, op, value}) — keep the "
    "sentence in \"condition\" as well. Without \"check\" the step that applies the rule "
    "stays an empty placeholder and the workflow cannot be activated. Preserve a \"check\" "
    "that is already there unless the user changes the number.\n"
    "- If user corrects something, update the relevant field.\n"
    "- PRESERVE each data_source's \"role\" (input/output). If the user clarifies that a "
    "listed source is actually a DELIVERABLE the process produces (\"file đó là output\", "
    "\"đây là file kết quả, không phải đầu vào\"), set that source's role to \"output\". An "
    "output is NEVER requested as a run-time input.\n"
    "- If user asks a question, answer it in 'reply' and keep analysis unchanged.\n"
    "- The 'reply' field should be a brief, helpful response in the user's language.\n\n"
    "Input is a JSON object {current_analysis, user_message}. The current_analysis is "
    "the existing structured analysis; user_message is the user's feedback to incorporate.\n"
)


def refine_analysis(
    current_analysis: dict[str, Any],
    user_message: str,
    *,
    tenant_id: str = "",
    session_id: str = "",
    locale: str = "vi",
) -> dict[str, Any]:
    """Refine analysis based on user message. Returns {ok, data: {analysis, reply}}."""
    from services.api.config import llm_mock_enabled
    use_mock = llm_mock_enabled()

    if use_mock:
        refined = {**current_analysis, "business_rules": current_analysis.get("business_rules", []) + [{"id": f"br_user_{len(current_analysis.get('business_rules', []))}", "condition": user_message, "action": "TBD", "priority": 3}]}
        return {
            "ok": True,
            "data": {
                "analysis": _reground(refined),
                "reply": f"Đã cập nhật: {user_message[:50]}",
            },
        }

    lang_instruction = (
        "\n\nIMPORTANT: Reply in Vietnamese." if locale.startswith("vi")
        else "\n\nIMPORTANT: Reply in English."
    )

    # Route through the gateway so identity in BOTH the analysis (company/customer
    # names, MST, invoice numbers carried in summary/data_sources/business_rules)
    # AND the user's free-text message is redacted before the model sees it, and
    # restored in the model's output. Previously this call sent the raw analysis +
    # message to the LLM un-redacted (PII leak). The gateway also gives this call
    # cost tracking + structured logging + compliance audit metadata for free.
    llm = LLMService()
    try:
        outcome = call_tool(
            llm,
            feature="refine_analysis",
            system_prompt=_SYSTEM_PROMPT + lang_instruction,
            payload={"current_analysis": current_analysis, "user_message": user_message},
            tool=_REFINE_TOOL,
            policy=capture_spec_policy(),
            tenant_id=tenant_id,
        )
    except LLMUnavailableError:
        return {"ok": False, "error": "LLM_UNAVAILABLE"}

    data = outcome.data
    if not data:
        return {"ok": False, "error": "REFINE_FAILED"}

    # Fail-closed if the model paraphrased a redaction sentinel the gateway could
    # not restore — never persist/return a masked «NAME_n» token to the user.
    if outcome.leftover_tokens():
        logger.warning(
            "refine_analysis: %d unrestored redaction tokens in output; refusing",
            len(outcome.leftover_tokens()),
        )
        return {"ok": False, "error": "REFINE_FAILED"}

    return {"ok": True, "data": {"analysis": _reground(data["analysis"]), "reply": data.get("reply", "Đã cập nhật phân tích.")}}
