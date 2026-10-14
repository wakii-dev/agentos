"""Skeleton generator — generates a Domain Pack SDK skeleton from DataProfile + intent.

Real PEC pipeline:
  planner — ``LLMService`` forced-tool call (``generate_skeleton`` → standard tier,
            via ``gateway.call_tool`` so the profile is redacted before send) proposes
            templates / detectors / transformers / rbac_roles.
  executor — build the ``DomainPack`` from the proposal.
  critic  — the REAL ``_validate_skeleton`` (SDK-schema check). Invalid ⇒ ONE repair
            cycle feeds the validation errors back to the planner. Still invalid (or
            the model is unavailable) ⇒ fall back to the deterministic ``infer_*``
            heuristics in ``skeleton_generator_mock``.

Determinism: ``LLM_MOCK=1`` — or no Anthropic key, or the model being unavailable —
yields the SAME skeleton the pre-LLM heuristic produced (``cycles_used=1``). The
profile (which may carry sample-derived names) is redacted by the gateway before it
reaches the model.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ...sdk.domain_pack.core import DomainPack
from . import skeleton_generator_mock as _mock

logger = logging.getLogger("agentops.onboarding.skeleton_generator")

# Re-export heuristic planners under the historical private names (back-compat).
_infer_templates = _mock.infer_templates
_infer_detectors = _mock.infer_detectors
_infer_transformers = _mock.infer_transformers
_infer_rbac_roles = _mock.infer_rbac_roles

_MAX_REPAIR_CYCLES = 1  # one repair pass after the initial planner proposal


@dataclass
class SkeletonResult:
    success: bool
    pack: DomainPack | None = None
    validation_errors: list[str] = field(default_factory=list)
    cycles_used: int = 0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "pack": self.pack.to_dict() if self.pack else None,
            "validation_errors": self.validation_errors,
            "cycles_used": self.cycles_used,
            "error": self.error,
        }


def _validate_skeleton(pack: DomainPack) -> list[str]:
    """Validate skeleton against SDK schema (critic role)."""
    errors = []
    if not pack.name:
        errors.append("Pack name is required")
    if not pack.version:
        errors.append("Pack version is required")
    if not pack.vertical:
        errors.append("Pack vertical is required")
    if not pack.templates:
        errors.append("At least one template is required")
    if not pack.rbac_roles:
        errors.append("At least one RBAC role is required")
    # Validate template structure
    for t in pack.templates:
        if not t.get("id"):
            errors.append(f"Template missing id: {t}")
        if not t.get("steps"):
            errors.append(f"Template '{t.get('id', '?')}' has no steps")
    return errors


# ── LLM planner tool schema ──────────────────────────────────────────────────

SKELETON_TOOL_SCHEMA: dict[str, Any] = {
    "name": "submit_pack_skeleton",
    "description": "Propose a Domain Pack skeleton (workflow templates, anomaly "
    "detectors, data transformers, RBAC roles) for the given data profile + vertical.",
    "input_schema": {
        "type": "object",
        "required": ["templates", "rbac_roles"],
        "properties": {
            "templates": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "steps"],
                    "properties": {
                        "id": {"type": "string", "description": "e.g. finance.invoice_processing"},
                        "name": {"type": "string"},
                        "description": {"type": "string"},
                        "steps": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "detectors": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "column": {"type": "string"},
                        "type": {"type": "string"},
                        "description": {"type": "string"},
                    },
                },
            },
            "transformers": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "column": {"type": "string"},
                        "type": {"type": "string"},
                    },
                },
            },
            "rbac_roles": {
                "type": "array", "items": {"type": "string"},
                "description": "e.g. finance.admin, finance.approver",
            },
        },
    },
}

_SYSTEM_PROMPT_PLANNER = (
    "You are a Domain Pack architect. Given a data profile (columns + dtypes + PII +\n"
    "entity hints) and a target business vertical, propose a Domain Pack skeleton:\n"
    "- templates: workflow templates (each with a dotted id like '<vertical>.<name>' and\n"
    "  an ordered list of step names). ALWAYS include a data-ingestion template.\n"
    "- detectors: anomaly detectors for numeric columns.\n"
    "- transformers: normalizers (dates) and PII redactors (columns with a pii_type).\n"
    "- rbac_roles: dotted roles like '<vertical>.admin', plus vertical-appropriate roles.\n"
    "Every template MUST have a non-empty id and at least one step. Provide at least one\n"
    "template and at least one rbac role. If repair feedback (validation errors) is given,\n"
    "FIX exactly those errors."
)


def generate_skeleton(
    profile_dict: dict[str, Any],
    vertical: str,
    intent: str = "",
    pack_name: str = "",
    *,
    tenant_id: str = "",
    mock: bool | None = None,
    llm: Any = None,
) -> SkeletonResult:
    """Generate a Domain Pack skeleton (real planner LLM + critic + 1 repair, fallback heuristic).

    Args:
        profile_dict: DataProfile.to_dict() output
        vertical: Detected/chosen vertical
        intent: Business intent text
        pack_name: Optional pack name override
        tenant_id: scopes the redaction token map for the planner call
        mock: force the deterministic heuristic path (None ⇒ auto: mock when
            ``LLM_MOCK=1`` or no API key)
        llm: optional injected LLMService (tests)

    Returns:
        SkeletonResult with the generated DomainPack skeleton.
    """
    from services.api.config import llm_mock_enabled

    name = pack_name or f"{vertical}_custom_pack"

    # Auto-mock when nothing real is available (same rule as Item A §4.2).
    if mock is None and llm is None and not _anthropic_key_configured():
        use_mock = True
    else:
        use_mock = llm_mock_enabled(mock)

    if use_mock:
        return _heuristic_skeleton(profile_dict, vertical, intent, name)

    return _real_skeleton(profile_dict, vertical, intent, name, tenant_id, llm)


def _build_pack(
    profile_dict: dict[str, Any], vertical: str, intent: str, name: str,
    proposal: dict[str, Any],
) -> DomainPack:
    """Executor: assemble a DomainPack from a planner proposal."""
    return DomainPack(
        name=name,
        version="1.0.0",
        vertical=vertical,
        description=intent or f"Auto-generated {vertical} domain pack",
        redactor={"policy": f"{vertical}_full", "mask_identity": True},
        templates=list(proposal.get("templates") or []),
        detectors=list(proposal.get("detectors") or []),
        transformers=list(proposal.get("transformers") or []),
        rbac_roles=list(proposal.get("rbac_roles") or []),
        metadata={
            "auto_generated": True,
            "source_columns": len(profile_dict.get("columns", [])),
            "source_rows": profile_dict.get("row_count", 0),
        },
    )


def _heuristic_skeleton(
    profile_dict: dict[str, Any], vertical: str, intent: str, name: str,
) -> SkeletonResult:
    """Deterministic fallback/mock path — byte-identical to the pre-LLM behaviour."""
    proposal = _mock.heuristic_proposal(profile_dict, vertical)
    pack = _build_pack(profile_dict, vertical, intent, name, proposal)
    errors = _validate_skeleton(pack)
    if not errors:
        return SkeletonResult(success=True, pack=pack, cycles_used=1)
    return SkeletonResult(
        success=False, pack=pack, validation_errors=errors, cycles_used=1,
        error="Validation failed",
    )


def _real_skeleton(
    profile_dict: dict[str, Any], vertical: str, intent: str, name: str,
    tenant_id: str, llm: Any,
) -> SkeletonResult:
    """Planner LLM → critic → one repair cycle → heuristic fallback."""
    from ..ai.gateway import call_tool, capture_spec_policy
    from ..ai.llm_service import LLMService, LLMUnavailableError

    if llm is None:
        llm = LLMService()
    policy = capture_spec_policy()

    feedback: list[str] = []
    last_errors: list[str] = []
    # cycle 1 = initial proposal; cycle 2 = repair with validation feedback.
    for cycle in range(1, _MAX_REPAIR_CYCLES + 2):
        payload: dict[str, Any] = {
            "vertical": vertical,
            "intent": intent,
            "profile": profile_dict,
        }
        if feedback:
            payload["validation_errors"] = feedback
        try:
            outcome = call_tool(
                llm, feature="generate_skeleton", system_prompt=_SYSTEM_PROMPT_PLANNER,
                payload=payload, tool=SKELETON_TOOL_SCHEMA, policy=policy,
                tenant_id=tenant_id,
            )
        except LLMUnavailableError:
            logger.warning("skeleton planner LLM unavailable; falling back to heuristic")
            return _heuristic_skeleton(profile_dict, vertical, intent, name)

        proposal = outcome.data if isinstance(outcome.data, dict) else None
        # A leaked redaction sentinel in the proposal (paraphrased «NAME_n») must not
        # be persisted into a pack — fall back to the PII-free heuristic.
        if proposal is None or outcome.leftover_tokens():
            if outcome.leftover_tokens():
                logger.warning(
                    "skeleton planner: %d unrestored redaction tokens; using heuristic",
                    len(outcome.leftover_tokens()),
                )
            return _heuristic_skeleton(profile_dict, vertical, intent, name)

        pack = _build_pack(profile_dict, vertical, intent, name, proposal)
        last_errors = _validate_skeleton(pack)  # real critic
        if not last_errors:
            return SkeletonResult(success=True, pack=pack, cycles_used=cycle)

        # Invalid: if a repair cycle remains, feed errors back; else fall back.
        if cycle <= _MAX_REPAIR_CYCLES:
            logger.info("skeleton validation failed cycle %d: %s. Repairing.", cycle, last_errors)
            feedback = last_errors
            continue
        break

    # Still invalid after the repair cycle ⇒ deterministic heuristic.
    logger.info("skeleton invalid after repair (%s); falling back to heuristic", last_errors)
    return _heuristic_skeleton(profile_dict, vertical, intent, name)


def _anthropic_key_configured() -> bool:
    """Whether a real Anthropic API key is configured (same attr LLMService reads)."""
    from services.api.config import settings
    return bool(getattr(settings, "anthropic_api_key", "") or "")
