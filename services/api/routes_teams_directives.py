"""Team directive lifecycle — /teach/{session_id}/directive[/approve|/undo].

Split out of routes_teams.py (code-health 400-LOC guardrail). The directive
parse → preview → approve(with graph validation)/undo flow. Shared session/SSE/
audit helpers are imported from _teams_helpers (same as routes_teams).
"""
from __future__ import annotations

import asyncio
import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from services.runtime.specs.ids import slug_skill_id
from .auth import Principal, current_principal
from .error_models import ValidationIssue
from .errors import canonical_errors, workflow_problem
from .config import llm_mock_enabled
from ._teams_decompose import approve_team_directive, handle_decompose
from ._teams_helpers import (
    check_tenant_limit,
    _get_tenant_id,
    _get_store,
    _require_session,
    _emit_sse,
    _get_directive_history,
    _record_audit,
)

logger = logging.getLogger("agentos.api.routes_teams")

router = APIRouter(prefix="/teach", tags=["teach"])

from .routes_teams_graph_operations import router as graph_operations_router  # noqa: E402

router.include_router(graph_operations_router)


# ── POST /{session_id}/directive ────────────────────────────────────────────

class DirectiveBody(BaseModel):
    directive: str
    scope: str = "team"
    skill_id: str | None = None


def _find_spec(specs: list[dict] | None, skill_id: str | None) -> dict | None:
    """Pick the skill_spec a spec-scoped directive targets.

    Matches ``skill_id`` against ``skill_spec.skill_id``. The UI sends the RAW
    proposal id (e.g. ``skill-01``) while the spec id is the canonical slug
    (``skill_01``) — match either form (dual-id convention) so chat-edit doesn't
    404 for a hyphen-id team. If only one spec exists and no skill_id is given,
    default to it (single-skill teams).
    """
    specs = specs or []
    if skill_id:
        candidates = {skill_id, slug_skill_id(skill_id, "skill")}
        return next((s for s in specs if s.get("skill_id") in candidates), None)
    return specs[0] if len(specs) == 1 else None


@router.post("/{session_id}/directive")
async def post_directive(session_id: str, body: DirectiveBody, request: Request, p: Principal = Depends(current_principal)) -> dict:
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)

    if not check_tenant_limit(tenant_id, f"directives:{session_id}", 100, 86400):
        raise HTTPException(429, "directive limit exceeded (100/session)")

    locale = (request.headers.get("accept-language", "") if request else "")[:2] or "vi"

    if body.scope == "spec":
        return await _post_spec_directive(session_id, body, sess, store, tenant_id, p, locale)

    current_graph = sess.get("current_graph")
    if not current_graph:
        raise HTTPException(400, "no graph available — call /propose first")

    from services.runtime.ai.directive_parser import parse_directive
    result = await asyncio.to_thread(
        parse_directive,
        body.directive, current_graph, scope=body.scope, skill_id=body.skill_id,
        tenant_id=tenant_id, session_id=session_id, locale=locale,
        mock=llm_mock_enabled(),
    )

    if not result.get("ok"):
        raise HTTPException(500, {"error": result.get("error", "DIRECTIVE_FAILED")})

    data = result["data"]
    directive_id = data["directive_id"]
    operations = data["operations"]
    preview_graph = data["preview_graph"]
    validation_errors = data.get("validation_errors", [])

    # Fail-closed: only park a clean preview in history. A preview that already
    # carries validation_errors (e.g. an invalid cron — which validate_graph at
    # approve does NOT re-check) must never become approvable, or approve would
    # silently commit a broken graph. Mirrors the spec-scope gating below.
    history = _get_directive_history()
    if not validation_errors:
        history.record(
            session_id=session_id, directive_id=directive_id,
            before_graph=current_graph, after_graph=preview_graph,
            operations=operations, interpretation=data.get("interpretation", body.directive),
        )

    _emit_sse(session_id, "phase_complete", {"phase": "directive", "session_id": session_id, "directive_id": directive_id})
    _record_audit(tenant_id, session_id, p, "directive", "orchestrate", before_state={"graph_node_count": len(current_graph.get("nodes", []))}, after_state={"operations": operations})

    return {"ok": True, "data": {"directive_id": directive_id, "interpretation": data.get("interpretation", body.directive), "operations": operations, "changes": data.get("changes", []), "preview_graph": preview_graph, "validation_errors": validation_errors, "suggestions": data.get("suggestions", [])}}


async def _post_spec_directive(session_id, body, sess, store, tenant_id, p, locale) -> dict:
    """Spec-scoped directive: edit a skill_spec via chat by WHOLE-SPEC RE-PROPOSAL.

    (spec: llm-skill-edit-spec-reproposal R-01/R-03). The model re-proposes a complete
    revised spec (or honestly signals it can't); we diff it against the current spec and
    return a FeedbackState so the UI is never a silent no-op. Only a ``proposed`` edit
    with a non-empty diff is parked under ``pending_spec_directives`` for /approve.
    """
    specs = sess.get("skill_specs")
    if not specs:
        # Honest, not a 500 — spec editing needs finalized specs.
        return {"ok": True, "data": {
            "directive_id": None, "status": "not_applicable", "interpretation": body.directive,
            "change_summary": "Đội chưa có đặc tả chi tiết (skill_spec) — hãy hoàn tất đội trước khi chỉnh sửa.",
            "diff": _empty_diff(), "validation_errors": [], "suggestion": None, "clarification_question": None,
        }}

    current_spec = _find_spec(specs, body.skill_id)
    if current_spec is None:
        raise HTTPException(404, {"error": "SPEC_NOT_FOUND", "skill_id": body.skill_id})

    from services.runtime.ai.spec_edit_proposer import propose_spec_edit
    from services.runtime.ai.spec_diff import spec_diff, is_empty
    result = await asyncio.to_thread(
        propose_spec_edit, current_spec, body.directive,
        tenant_id=tenant_id, locale=locale, mock=llm_mock_enabled(),
        analysis=sess.get("analysis"),
        # The proposal card holds the skill's OWN role mission — used by re-synth to
        # correct a spec.mission that was stored as the team summary.
        skill_mission=next((a.get("mission") for a in (sess.get("team_proposal") or {}).get("skills") or []
                            if slug_skill_id(a.get("id", ""), "skill") == current_spec.get("skill_id")), None),
    )

    status = result["status"]
    directive_id = f"sd_{uuid4().hex[:12]}"
    diff = _empty_diff()

    if status == "decompose":
        # Wave 3: split this skill into N per-entity skills (team-level change).
        return handle_decompose(session_id, sess, store, tenant_id, p,
                                current_spec, result, directive_id)

    if status == "proposed":
        proposed = result["proposed_spec"]
        diff = spec_diff(current_spec, proposed)
        if is_empty(diff):
            status = "not_applicable"
            result["change_summary"] = (result.get("change_summary")
                                        or "Không có thay đổi nào so với đặc tả hiện tại.")
        else:
            pending = dict(sess.get("pending_spec_directives") or {})
            pending[directive_id] = {
                "skill_id": current_spec.get("skill_id"), "spec": proposed,
                "diff": diff, "summary": result.get("change_summary", ""),
            }
            store.update(session_id, pending_spec_directives=pending)

    _emit_sse(session_id, "phase_complete", {"phase": "directive", "session_id": session_id, "directive_id": directive_id})
    _record_audit(tenant_id, session_id, p, "directive_spec", "orchestrate",
                  before_state={"skill_id": current_spec.get("skill_id")},
                  after_state={"status": status, "validation_errors": result.get("validation_errors", []),
                               "diff_paths": _diff_paths(diff)})

    return {"ok": True, "data": {
        "directive_id": directive_id if status == "proposed" else None,
        "status": status,
        "interpretation": result.get("change_summary") or body.directive,
        "change_summary": result.get("change_summary", ""),
        "diff": diff,
        "validation_errors": result.get("validation_errors", []),
        "not_applicable_reason": result.get("not_applicable_reason"),
        "suggestion": result.get("suggestion"),
        "clarification_question": result.get("clarification_question"),
    }}


def _empty_diff() -> dict:
    return {"added": [], "removed": [], "changed": []}


def _diff_paths(diff: dict) -> list[str]:
    return [*diff.get("added", []), *diff.get("removed", []),
            *[c["path"] for c in diff.get("changed", [])]]


def _sync_config_drafts(after_graph: dict, sess: dict, store, session_id: str) -> None:
    """Project approved node configuration back to proposal cards."""
    proposal = sess.get("team_proposal")
    if not proposal or not proposal.get("skills"):
        return
    node_cfg = {
        node.get("id"): (node.get("data") or {}).get("config", {})
        for node in after_graph.get("nodes", [])
    }
    changed = False
    for skill in proposal["skills"]:
        config = node_cfg.get(skill.get("id"))
        if config is not None and skill.get("config_draft") != config:
            skill["config_draft"] = config
            changed = True
    if changed:
        store.update(session_id, team_proposal=proposal)


# ── POST /{session_id}/directive/approve ────────────────────────────────────

class ApproveBody(BaseModel):
    directive_id: str | None = None


@router.post("/{session_id}/directive/approve")
@canonical_errors("WORKFLOW_CONTRACT_INVALID")
async def approve_directive(session_id: str, body: ApproveBody, p: Principal = Depends(current_principal)) -> dict:
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)

    # Team-level (decompose) directives are parked separately too.
    pending_team = sess.get("pending_team_directives") or {}
    if body.directive_id and body.directive_id in pending_team:
        return approve_team_directive(session_id, body.directive_id, sess, store, tenant_id, p)

    # Spec-scoped directives are parked separately from the graph history.
    pending_specs = sess.get("pending_spec_directives") or {}
    if body.directive_id and body.directive_id in pending_specs:
        return _approve_spec_directive(session_id, body.directive_id, sess, store, tenant_id, p)

    history = _get_directive_history()
    directive_id = body.directive_id
    if not directive_id:
        pending = history.get_pending(session_id)
        if not pending:
            raise HTTPException(400, "no pending directive to approve")
        directive_id = pending["directive_id"]

    pending = history.get_pending(session_id)
    if not pending or pending["directive_id"] != directive_id:
        raise HTTPException(404, "directive not found or not pending")

    after_graph = pending["after_graph"]

    # R-01: Graph integrity check before persisting.
    # Reject pending directive + return 422 so client can discard or submit new directive.
    from services.runtime.ai.directive_engine import validate_graph
    validation_errors = validate_graph(after_graph)
    if validation_errors:
        history.reject(session_id, directive_id)
        _record_audit(tenant_id, session_id, p, "approve_rejected", "orchestrate", after_state={"directive_id": directive_id, "validation_errors": validation_errors})
        issues = [ValidationIssue(
            code="GRAPH_INVALID", detail=str(message), pointer="/graph",
            location={"scope": "team_graph", "phase": "orchestrate",
                      "resource_id": session_id, "field": "graph", "json_pointer": "/graph"},
        ) for message in validation_errors]
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail="Sơ đồ quy trình từ chỉ thị này chưa hợp lệ và không thể áp dụng.",
            detail_en="The workflow graph resulting from this directive is invalid and cannot be applied.",
            resolution="Sửa các ràng buộc sơ đồ được liệt kê hoặc gửi chỉ thị mới.",
            resolution_en="Correct every listed graph constraint or submit a new directive.",
            scope="team_graph", phase="orchestrate",
            phase_label="Điều phối", phase_label_en="Orchestrate",
            step_name="Bước 3", step_name_en="Step 3",
            step_task="Sắp xếp các tác nhân và luồng xử lý.",
            step_task_en="Arrange skills and workflow steps.",
            resource_id=session_id, field="graph", errors=issues,
        )

    history.approve(session_id, directive_id)
    # R-11/R-13: a graph change invalidates the persisted trial verdict — the publish
    # gate must never accept a green earned by the PRE-edit team (stale-green hole).
    store.update(session_id, current_graph=after_graph, trial_status={})

    # Keep the proposal cards in sync with the graph the directive just changed:
    # the Đề xuất view reads team_proposal.skills[].config_draft, while directives
    # mutate current_graph node config. Without this, an approved config change
    # (e.g. An Tuấn → loop over 3 entity tokens) would not show on the skill card.
    _sync_config_drafts(after_graph, sess, store, session_id)

    _record_audit(tenant_id, session_id, p, "approve", "orchestrate", after_state={"directive_id": directive_id})

    return {"ok": True, "data": {"applied": True, "current_graph": after_graph}}


def _approve_spec_directive(session_id, directive_id, sess, store, tenant_id, p) -> dict:
    """Commit a parked spec edit into skill_specs (fail-closed re-validation)."""
    pending = dict(sess.get("pending_spec_directives") or {})
    entry = pending.get(directive_id)
    if not entry:
        raise HTTPException(404, "spec directive not found or not pending")

    edited_spec = entry["spec"]
    target_skill_id = entry["skill_id"]

    # Defense in depth: re-validate before persisting. parse_directive already
    # rejected invalid edits, but never trust a parked payload blindly.
    from services.runtime.specs.validator import validate_skill_spec
    result = validate_skill_spec(edited_spec)
    if not result.ok:
        pending.pop(directive_id, None)
        store.update(session_id, pending_spec_directives=pending)
        errors = [str(e) for e in result.errors]
        _record_audit(tenant_id, session_id, p, "approve_spec_rejected", "orchestrate",
                      after_state={"directive_id": directive_id, "validation_errors": errors})
        raise HTTPException(422, {"error": "SPEC_INVALID", "validation_errors": errors, "directive_id": directive_id})

    # Apply through the transactional write door (spec: teams-chat-skill-draft-sot-
    # coherence R-7): the spec edit updates skill_specs AND its team_proposal
    # projection atomically under the row lock, so the Đặc tả/Đề xuất card can never
    # go stale against skill_specs (the drift this spec fixes — the pre-fix raw
    # store.update wrote skill_specs only). Version bump reads the FRESH spec inside
    # the lock, not the stale request snapshot, so two concurrent approves cannot
    # collide on the version. pending_spec_directives is popped in the SAME patch.
    from services.runtime.ai.spec_generator import compute_spec_hash
    from .teams_draft_mutations import (
        DraftMutationError,
        mutate_draft,
        project_specs_to_proposal,
    )

    applied: dict = {}

    def build(before: dict) -> tuple[dict, list[str]]:
        specs = list(before.get("skill_specs") or [])
        idx = next(
            (i for i, s in enumerate(specs) if s.get("skill_id") == target_skill_id),
            None,
        )
        if idx is None:
            raise DraftMutationError(f"skill spec {target_skill_id} not found")
        # R-04: bump version + stamp provenance so the edit is visible + traceable.
        new_spec = dict(edited_spec)
        new_spec["version"] = int(specs[idx].get("version", 1)) + 1
        prov = dict(new_spec.get("provenance") or {})
        prov["last_edit"] = {"by": p.username, "via": "chat", "summary": entry.get("summary", "")}
        new_spec["provenance"] = prov
        new_spec["code_hash"] = compute_spec_hash(new_spec)
        specs[idx] = new_spec
        proposal = project_specs_to_proposal(
            before.get("team_proposal") or {}, specs, before.get("current_graph"),
        )
        pend = dict(before.get("pending_spec_directives") or {})
        pend.pop(directive_id, None)
        applied["spec"] = new_spec
        return (
            {"skill_specs": specs, "team_proposal": proposal, "pending_spec_directives": pend},
            ["skill_specs", "team_proposal"],
        )

    try:
        receipt = mutate_draft(
            store, session_id, tenant_id, action="approve_spec_directive",
            target=target_skill_id, build_patch=build, invalidate_trial=True,
        )
    except DraftMutationError as exc:
        raise HTTPException(404, {"error": "SPEC_NOT_FOUND", "skill_id": target_skill_id,
                                  "detail": str(exc)}) from exc

    edited_spec = applied["spec"]
    _record_audit(tenant_id, session_id, p, "approve_spec", "orchestrate",
                  after_state={"directive_id": directive_id, "skill_id": target_skill_id,
                               "version": edited_spec["version"], "action_id": receipt.action_id})
    _emit_sse(session_id, "draft_updated", {
        "fields": list(receipt.changed_fields), "version": receipt.after_version,
        "action_id": receipt.action_id,
    })

    return {"ok": True, "data": {"applied": True, "skill_id": target_skill_id,
                                 "skill_spec": edited_spec, "diff": entry.get("diff"),
                                 "draft_version": receipt.after_version}}


# ── POST /{session_id}/directive/undo ───────────────────────────────────────

class UndoBody(BaseModel):
    directive_id: str | None = None


@router.post("/{session_id}/directive/undo")
async def undo_directive(session_id: str, body: UndoBody, p: Principal = Depends(current_principal)) -> dict:
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    _require_session(session_id, tenant_id, store, actor=p.username)

    history = _get_directive_history()
    try:
        previous_graph = history.undo(session_id, body.directive_id)
    except ValueError as e:
        raise HTTPException(400, str(e))

    # R-11/R-13: undo CHANGES the executable graph too — any persisted trial verdict
    # belonged to the pre-undo team, so the publish gate must not reuse it.
    store.update(session_id, current_graph=previous_graph, trial_status={})
    _record_audit(tenant_id, session_id, p, "undo", "orchestrate")

    return {"ok": True, "data": {"reverted": True, "current_graph": previous_graph}}
