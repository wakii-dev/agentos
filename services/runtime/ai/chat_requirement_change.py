"""Atomic requirement change across intent and executable draft stores.

A requirement-bearing chat turn must not update only ``analysis``. This helper
validates and commits the full analysis plus every implementation lane currently
present: structured intake before build, and skill specs after build.
"""
from __future__ import annotations

from copy import deepcopy
import logging
from typing import Any

from services.api.teams_draft_mutations import (
    DraftInvariantError,
    DraftNoChangeError,
    DraftSpecEditRefused,
    MutationReceipt,
    mutate_draft,
)
from services.runtime.ai._analysis_grounding import ground_analysis, is_grounded
from services.runtime.ai.analysis_confidence import apply_grounded_confidence
from services.runtime.notify_recipient_policy import for_tenant_or_closed

logger = logging.getLogger("agentos.runtime.ai.chat_worker")
SEMANTIC_ANALYSIS_KEYS = (
    "business_rules", "decision_points", "detailed_operations",
)


def prepare_analysis(
    tool_input: dict[str, Any], sess: dict[str, Any], tenant_id: str,
    user_message: str, required_keys: tuple[str, ...], *, owner_email: str = "",
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Validate and ground the full analysis shared by both chat write doors."""
    raw = tool_input.get("analysis")
    if not isinstance(raw, dict):
        return None, {"error": "ANALYSIS_INVALID", "detail": "analysis must be an object"}
    missing = [key for key in required_keys if key not in raw]
    if missing:
        return None, {"error": "ANALYSIS_INVALID", "missing_fields": missing}

    analysis = dict(raw)
    snapshot = sess.get("analysis")
    try:
        from services.api.routes_teams import _detect_required_sessions
        analysis["required_sessions"] = _detect_required_sessions(
            analysis, tenant_id=tenant_id, extra_text=user_message,
        )
    except (ImportError, SystemExit) as exc:
        logger.warning("portal detection unavailable for chat refine: %s", exc)
        if isinstance(snapshot, dict) and "required_sessions" in snapshot:
            analysis["required_sessions"] = snapshot["required_sessions"]
    if isinstance(snapshot, dict) and is_grounded(snapshot):
        # Keep the analysis on the grounding contract across chat turns: a message, an
        # approval, a period or an operation the model adds must be in the person's own words — the
        # requirement they typed plus every chat turn they sent (this one included).
        turns = [str(t.get("content") or "") for t in sess.get("chat_history") or []
                 if isinstance(t, dict) and t.get("role") == "user"]
        text = "\n".join([str(sess.get("typed_description") or ""), *turns, user_message or ""])
        # What the snapshot already grounded (ops, a notify, approval quotes, recipients,
        # source addresses, the period, written headers) keeps its verdict when re-emitted
        # unchanged: its evidence may be an uploaded document this text lacks (CMP-4).
        # A recipient must also be inside the tenant's recipient policy (data; closed
        # when unreadable — no extra recipient proposed, the owner notify unaffected); the
        # person's own address counts as the tenant's, as on the analyze door (CMP-17).
        policy = for_tenant_or_closed(tenant_id, owner_emails=[owner_email] * bool(owner_email))
        analysis, events = ground_analysis(analysis, text, prior=snapshot,
                                           recipient_policy=policy)
        for event in events:
            logger.info("chat refine %s", event)
    apply_grounded_confidence(analysis)
    return analysis, None


def has_structured_intake(sess: dict[str, Any]) -> bool:
    intake_spec = sess.get("intake_spec")
    intake = intake_spec.get("intake") if isinstance(intake_spec, dict) else None
    return isinstance(intake, dict) and bool(intake.get("transforms"))


def semantic_analysis_changed(
    before: dict[str, Any] | None, after: dict[str, Any],
) -> bool:
    return isinstance(before, dict) and any(
        before.get(key) != after.get(key) for key in SEMANTIC_ANALYSIS_KEYS
    )


def _apply_intake_edits(
    fresh: dict[str, Any], edits: list[dict[str, Any]], tenant_id: str,
) -> dict[str, Any]:
    spec = deepcopy(fresh.get("intake_spec") or {})
    intake = deepcopy(spec.get("intake") or {})
    transforms = list(intake.get("transforms") or [])
    if not transforms:
        raise DraftInvariantError("structured intake has no editable transforms")
    if not edits:
        raise DraftInvariantError(
            "requirement change must include intake_transform_edits"
        )

    changed = False
    seen: set[int] = set()
    for edit in edits:
        index = edit.get("transform_index")
        transform = edit.get("transform")
        if not isinstance(index, int) or index < 0 or index >= len(transforms):
            raise DraftInvariantError("intake transform_index is out of range")
        if index in seen:
            raise DraftInvariantError("intake transform_index must be unique")
        if not isinstance(transform, dict):
            raise DraftInvariantError("intake transform must be an object")
        seen.add(index)
        if transforms[index] != transform:
            transforms[index] = deepcopy(transform)
            changed = True
    if not changed:
        raise DraftNoChangeError("intake transform edit produced no change")

    intake["transforms"] = transforms
    from services.runtime.ai.intake_schema import validate_intake
    errors = validate_intake(intake)
    if errors:
        raise DraftInvariantError("; ".join(errors))

    from services.runtime.ai.intake_mapper import map_intake
    try:
        mapped = map_intake(intake, tenant_id=tenant_id).as_dict()
    except (TypeError, ValueError) as exc:
        raise DraftInvariantError(f"intake mapping failed: {exc}") from exc

    spec["intake"] = intake
    spec["mapped"] = mapped
    spec["definition"] = None
    spec["overrides"] = {**(spec.get("overrides") or {}), "confirmed": True}
    readiness = dict(mapped.get("readiness") or {})
    from services.api._intake_column_gate import apply_column_gate
    spec["readiness"] = apply_column_gate(readiness, spec)
    return spec


def _apply_skill_edits(
    fresh: dict[str, Any], edits: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not edits:
        raise DraftInvariantError(
            "requirement change must include skill_operation_edits"
        )
    from services.api._teams_spec import find_skill_spec, prepare_spec_edit

    working = deepcopy(fresh)
    changed = False
    for edit in edits:
        skill_id = str(edit.get("skill_id") or "").strip()
        operations = edit.get("operations")
        if not skill_id or not isinstance(operations, list):
            raise DraftInvariantError(
                "skill operation edit requires skill_id and operations"
            )
        prior = find_skill_spec(working, skill_id)
        if prior is None:
            raise DraftInvariantError(f"skill spec not found: {skill_id}")
        if prior.get("operations") == operations:
            continue
        raw_spec = deepcopy(prior)
        raw_spec["operations"] = deepcopy(operations)
        outcome = prepare_spec_edit(working, skill_id, raw_spec)
        if outcome.get("status") != "ok":
            raise DraftSpecEditRefused(outcome)
        working["skill_specs"] = outcome["skill_specs"]
        working["team_proposal"] = outcome["team_proposal"]
        changed = True
    if not changed:
        raise DraftNoChangeError("skill operation edits produced no change")
    return working["skill_specs"], working["team_proposal"]

def apply_requirement_change(
    store: Any,
    session_id: str,
    tenant_id: str,
    *,
    analysis: dict[str, Any],
    intake_transform_edits: list[dict[str, Any]],
    skill_operation_edits: list[dict[str, Any]],
) -> MutationReceipt:
    """Validate and commit intent + all present implementation lanes once."""

    def build(fresh: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        patch: dict[str, Any] = {"analysis": deepcopy(analysis)}
        fields = ["analysis"]
        has_implementation = False

        intake_spec = fresh.get("intake_spec")
        intake = intake_spec.get("intake") if isinstance(intake_spec, dict) else None
        if isinstance(intake, dict) and (intake.get("transforms") or []):
            patch["intake_spec"] = _apply_intake_edits(
                fresh, intake_transform_edits, tenant_id,
            )
            fields.append("intake_spec")
            has_implementation = True

        if fresh.get("skill_specs"):
            specs, proposal = _apply_skill_edits(fresh, skill_operation_edits)
            patch["skill_specs"] = specs
            patch["team_proposal"] = proposal
            fields.extend(["skill_specs", "team_proposal"])
            has_implementation = True

        if not has_implementation:
            raise DraftInvariantError(
                "draft has no implementation; use submit_refined_analysis first"
            )
        return patch, fields

    return mutate_draft(
        store,
        session_id,
        tenant_id,
        action="apply_requirement_change",
        target="requirement",
        build_patch=build,
        invalidate_trial=True,
    )


__all__ = [
    "apply_requirement_change", "has_structured_intake", "prepare_analysis",
    "semantic_analysis_changed",
]
