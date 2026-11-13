"""Tool wiring + turn-scoped redaction for the teams/new chat skill (T-1.2b).

Split out of ``chat_worker.py`` for the 500-LOC guardrail — ``chat_worker`` keeps
the agentic loop + public door; this module owns:

* :class:`TurnRedaction` — ONE shared tenant-scoped TokenMap per chat turn so
  user message, history, draft payloads and the streamed reply all resolve
  through the same sentinel map (gateway pattern, AC-8.2).
* :class:`TurnState` — per-turn mutable state shared between loop + executors.
* The REAL executors for the two mutating tools that were stubs in
  ``platform_context`` (T-1.2a): ``apply_draft_operations`` (directive_engine
  apply + validate_graph FAIL-CLOSED) and ``submit_refined_analysis``
  (analysis_refiner._REFINE_TOOL semantics, full-draft snapshot for per-turn undo).
* :func:`execute_tool` — the dispatch door the loop calls per tool_use block.
"""
from __future__ import annotations

import logging
from typing import Any

# _REFINE_TOOL is reused VERBATIM (same submit_refined_analysis semantics as the
# /refine endpoint) so both refine doors validate the identical analysis shape.
from .analysis_refiner import _REFINE_TOOL as REFINE_ANALYSIS_TOOL
from ._chat_contract_feedback import attach_contract_feedback
from .chat_worker_contract import BUILD_TEAM_TOOL, TOOL_SUMMARY_VI, TurnState, mutation_target
from .chat_worker_undo import undo_snapshot
from .chat_requirement_change import (
    apply_requirement_change,
    has_structured_intake,
    prepare_analysis,
    semantic_analysis_changed,
)
from .chat_turn_redaction import TurnRedaction
from .platform_context import _SOURCE_ERRORS, TOOL_EXECUTORS
from .teach_rule_tool import RULE_TOOL_EXECUTORS

logger = logging.getLogger("agentos.runtime.ai.chat_worker")

# Analysis shape contract — derived from the shared refine tool so the two
# refine doors (HTTP /refine and this chat loop) can never drift.
REQUIRED_ANALYSIS_KEYS: tuple[str, ...] = tuple(
    REFINE_ANALYSIS_TOOL["input_schema"]["properties"]["analysis"]["required"]
)

# Tool results whose payload can carry customer PII (the draft embeds the
# analysis + typed description) → redacted with the turn's shared TokenMap.
# Catalog tool results (skill_types/capabilities/personas/tools/portals) are
# platform metadata, NOT customer PII — they stay raw, consistent with
# build_platform_context going raw into the (cached) system prompt.
# NOTE: the draft redaction is BLANKET, so team-skill display names ("An Kiểm")
# mask too. That is deliberate: missions/analysis/configs interleave user
# content, and the SHARED map keeps it coherent — a user mentioning the same
# name gets the IDENTICAL sentinel, skill_id stays raw for operations, and
# stream_unredact restores names in the visible reply.
PII_BEARING_TOOLS = frozenset({"get_current_draft", "check_rule"})  # check_rule: sample rows

def _queue_receipt(state: TurnState, receipt: Any) -> dict[str, Any]:
    """DRY: append a committed mutation receipt + queue one canonical draft_updated."""
    receipt_data = receipt.to_dict()
    state.mutation_receipts.append(receipt_data)
    state.draft_events.append({"fields": receipt_data["changed_fields"],
                               "version": receipt.after_version, "action_id": receipt.action_id})
    return receipt_data


# ── Store / audit helpers ────────────────────────────────────────────────────


def _get_session(session_id: str, tenant_id: str) -> tuple[Any, dict[str, Any] | None]:
    """Tenant-gated session fetch — cross-tenant is indistinguishable from
    missing (no oracle; same policy as exec_get_current_draft)."""
    from services.api.teams_session_store import get_teams_session_store

    store = get_teams_session_store()
    sess = store.get(session_id)
    if not sess or sess.get("tenant_id") != tenant_id:
        return store, None
    return store, sess


def _bump_draft_version(sess: dict[str, Any]) -> int:
    """Monotonic per-session draft version for the draft_updated contract."""
    return int(sess.get("draft_version") or 0) + 1


def _audit_mutation(
    tenant_id: str, session_id: str, actor: str, action: str, phase: str,
    *, before_state: dict | None = None, after_state: dict | None = None,
) -> None:
    """AC-2.3: every chat-driven mutation records the same audit trail as the
    HTTP mutation routes. record_audit_event itself never raises; only a
    partial-deployment import can fail here."""
    try:
        from .ai_team_audit import record_audit_event
    except ImportError as exc:
        logger.warning("chat audit unavailable (import): %s", exc)
        return
    record_audit_event(
        tenant_id=tenant_id, session_id=session_id, user_id=actor,
        action=action, phase=phase,
        before_state=before_state, after_state=after_state,
    )


# ── Mutating tool executors (the real wiring of the T-1.2a stubs) ────────────


def _exec_apply_draft_operations(
    tool_input: dict[str, Any], *, session_id: str, tenant_id: str,
    state: TurnState,
) -> tuple[dict[str, Any], bool]:
    """Wire of the platform_context stub: directive_engine.apply_operations +
    validate_graph FAIL-CLOSED (graph unchanged on any validation error), then
    persist + queue draft_updated. Mirrors routes_teams_directives
    post_graph_operations (the deterministic graph-ops door)."""
    store, sess = _get_session(session_id, tenant_id)
    if sess is None:
        return ({"error": "SESSION_NOT_FOUND",
                 "message_vi": "Không tìm thấy phiên tạo đội."}, True)
    operations = [o for o in (tool_input.get("operations") or []) if isinstance(o, dict)]
    if not operations:
        return ({"error": "NO_OPERATIONS",
                 "message_vi": "Không có operation hợp lệ nào để áp dụng."}, True)
    if not sess.get("current_graph"):
        return ({"error": "NO_GRAPH",
                 "message_vi": "Phiên chưa có đồ thị đội — cần đề xuất đội trước."}, True)

    from services.api.teams_draft_mutations import (
        DraftMutationError, build_graph_operations_patch, mutate_draft,
    )

    changes_holder: list[dict[str, Any]] = []

    def build(before: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        patch, fields, changes = build_graph_operations_patch(before, operations)
        changes_holder.extend(changes)
        return patch, fields

    try:
        receipt = mutate_draft(
            store, session_id, tenant_id, action="apply_draft_operations",
            target="team", build_patch=build, invalidate_trial=True,
        )
    except DraftMutationError as exc:
        # GRAPH_INVALID keeps its structured tool_result contract (code +
        # validation_errors[]) so the model's repair-and-try-again loop — driven by
        # the system prompt's explicit "if it returns validation errors, fix the
        # operations and try again" clause — still triggers instead of giving up.
        payload: dict[str, Any] = {
            "error": getattr(exc, "code", "DRAFT_MUTATION_FAILED"),
            "message_vi": f"Thay đổi chưa được lưu: {exc}",
        }
        validation_errors = getattr(exc, "validation_errors", None)
        if validation_errors:
            payload["validation_errors"] = list(validation_errors)
            payload["message_vi"] = "Thay đổi bị từ chối vì đồ thị không hợp lệ."
        return (payload, True)

    _audit_mutation(
        tenant_id, session_id, state.actor, "chat_graph_ops", state.phase or "orchestrate",
        before_state={"graph_node_count": len((sess.get("current_graph") or {}).get("nodes", []))},
        after_state={"op_types": [o.get("type") for o in operations],
                     "change_count": len(changes_holder), "via": "chat",
                     "action_id": receipt.action_id},
    )
    receipt_data = _queue_receipt(state, receipt)
    return ({"ok": True, "applied": len(changes_holder), "version": receipt.after_version,
             "mutation_receipt": receipt_data}, False)


def _exec_edit_skill_operations(
    tool_input: dict[str, Any], *, session_id: str, tenant_id: str, state: TurnState,
) -> tuple[dict[str, Any], bool]:
    skill_id = str(tool_input.get("skill_id") or "").strip()
    operations = tool_input.get("operations")
    if not skill_id or not isinstance(operations, list):
        return ({"error": "SPEC_EDIT_INVALID", "message_vi": "Thiếu skill_id hoặc operations."}, True)
    store, sess = _get_session(session_id, tenant_id)
    if sess is None:
        return ({"error": "SESSION_NOT_FOUND", "message_vi": "Không tìm thấy phiên tạo đội."}, True)
    from services.api._teams_spec import find_skill_spec, prepare_spec_edit
    from services.api.teams_draft_mutations import DraftMutationError, project_spec_edit
    prior = find_skill_spec(sess, skill_id)
    if prior is None:
        return ({"error": "SPEC_NOT_FOUND", "message_vi": "Không tìm thấy đặc tả kỹ năng."}, True)
    raw_spec = dict(prior)
    raw_spec["operations"] = operations
    try:
        receipt, outcome = project_spec_edit(
            store, session_id, tenant_id, skill_id=skill_id,
            prepare=lambda fresh: prepare_spec_edit(fresh, skill_id, raw_spec),
        )
    except DraftMutationError as exc:
        return ({"error": getattr(exc, "code", "SPEC_EDIT_INVALID"),
                 "message_vi": f"Đặc tả chưa được lưu: {exc}"}, True)
    receipt_data = _queue_receipt(state, receipt)
    return ({"ok": True, "spec": outcome["spec"], "version": receipt.after_version,
             "mutation_receipt": receipt_data}, False)


def _exec_submit_refined_analysis(
    tool_input: dict[str, Any], *, session_id: str, tenant_id: str,
    state: TurnState,
) -> tuple[dict[str, Any], bool]:
    """Persist initial/metadata analysis edits; reject structured partial writes."""
    store, sess = _get_session(session_id, tenant_id)
    if sess is None:
        return ({"error": "SESSION_NOT_FOUND",
                 "message_vi": "Không tìm thấy phiên tạo đội."}, True)
    analysis, error = prepare_analysis(
        tool_input, sess, tenant_id, state.user_message, REQUIRED_ANALYSIS_KEYS,
        owner_email=state.actor_email)
    if error is not None or analysis is None:
        return (error or {"error": "ANALYSIS_INVALID"}, True)

    snapshot = sess.get("analysis")
    if has_structured_intake(sess) and semantic_analysis_changed(snapshot, analysis):
        return ({
            "error": "REQUIREMENT_CHANGE_NEEDS_ATOMIC_TOOL",
            "message_vi": (
                "Bản nháp có công thức intake đang chạy. Hãy dùng "
                "apply_requirement_change để cập nhật phân tích và công thức "
                "trong cùng một giao dịch."
            ),
        }, True)

    from services.api.teams_draft_mutations import DraftMutationError, mutate_draft
    try:
        receipt = mutate_draft(
            store, session_id, tenant_id, action="submit_refined_analysis",
            target="analysis", build_patch=lambda _fresh: ({"analysis": analysis}, ["analysis"]),
            invalidate_trial=True,
        )
    except DraftMutationError as exc:
        return ({"error": getattr(exc, "code", "ANALYSIS_INVALID"),
                 "message_vi": f"Phân tích chưa được lưu: {exc}"}, True)
    _audit_mutation(
        tenant_id, session_id, state.actor, "chat_refine_analysis",
        state.phase or "recruit",
        before_state={"summary": (snapshot or {}).get("summary") if isinstance(snapshot, dict) else None},
        after_state={"summary": analysis.get("summary"), "via": "chat",
                     "action_id": receipt.action_id},
    )
    state.analysis_changed = True
    state.analysis = analysis
    state.analysis_snapshot = undo_snapshot(sess, receipt.changed_fields)  # TD-0169
    state.tool_reply = str(tool_input.get("reply") or "")
    receipt_data = _queue_receipt(state, receipt)
    return ({"ok": True, "applied": "analysis", "version": receipt.after_version,
             "mutation_receipt": receipt_data}, False)


def _exec_apply_requirement_change(
    tool_input: dict[str, Any], *, session_id: str, tenant_id: str,
    state: TurnState,
) -> tuple[dict[str, Any], bool]:
    """Commit intent and every currently-present executable lane atomically."""
    store, sess = _get_session(session_id, tenant_id)
    if sess is None:
        return ({"error": "SESSION_NOT_FOUND",
                 "message_vi": "Không tìm thấy phiên tạo đội."}, True)
    analysis, error = prepare_analysis(
        tool_input, sess, tenant_id, state.user_message, REQUIRED_ANALYSIS_KEYS,
        owner_email=state.actor_email)
    if error is not None or analysis is None:
        return (error or {"error": "ANALYSIS_INVALID"}, True)
    intake_edits = tool_input.get("intake_transform_edits") or []
    skill_edits = tool_input.get("skill_operation_edits") or []
    if not isinstance(intake_edits, list) or not isinstance(skill_edits, list):
        return ({"error": "REQUIREMENT_CHANGE_INVALID",
                 "message_vi": "Danh sách chỉnh sửa intake/kỹ năng không hợp lệ."}, True)

    from services.api.teams_draft_mutations import DraftMutationError
    snapshot = sess.get("analysis")
    try:
        receipt = apply_requirement_change(
            store, session_id, tenant_id,
            analysis=analysis,
            intake_transform_edits=intake_edits,
            skill_operation_edits=skill_edits,
        )
    except DraftMutationError as exc:
        return ({"error": getattr(exc, "code", "REQUIREMENT_CHANGE_INVALID"),
                 "message_vi": f"Yêu cầu và công thức chưa được lưu: {exc}"}, True)

    _audit_mutation(
        tenant_id, session_id, state.actor, "chat_apply_requirement_change",
        state.phase or "recruit",
        before_state={"summary": (snapshot or {}).get("summary") if isinstance(snapshot, dict) else None},
        after_state={"summary": analysis.get("summary"), "via": "chat",
                     "action_id": receipt.action_id},
    )
    state.analysis_changed = True
    state.analysis = analysis
    state.analysis_snapshot = undo_snapshot(sess, receipt.changed_fields)  # TD-0169
    state.tool_reply = str(tool_input.get("reply") or "")
    receipt_data = _queue_receipt(state, receipt)
    return ({"ok": True, "applied": "requirement", "version": receipt.after_version,
             "mutation_receipt": receipt_data}, False)


def _exec_build_team(
    tool_input: dict[str, Any], *, session_id: str, tenant_id: str,
    state: TurnState,
) -> tuple[dict[str, Any], bool]:
    """W2.5 conversational-entry team build: reuse team_composer.propose_team +
    orchestration_designer.design_orchestration (the SAME pipeline the /propose
    route runs — NOT a re-implementation), persist team_proposal + current_graph,
    and queue draft_updated so the canvas shows the proposed team live.

    The analysis must already be recorded (the prompt drives submit_refined_analysis
    first); a missing analysis goes back as a tool_result error so the model fixes
    its order instead of crashing the turn. Locale defaults to vi (the chat reply
    language); composition failures degrade to an error tool_result, not a 500."""
    from .orchestration_designer import design_orchestration, relabel_nodes_with_personas
    from .chat_worker_v2 import exec_build_team_v2, is_v1
    from .team_composer import propose_team

    store, sess = _get_session(session_id, tenant_id)
    if sess is None:
        return ({"error": "SESSION_NOT_FOUND",
                 "message_vi": "Không tìm thấy phiên tạo đội."}, True)
    if not is_v1(sess):  # teach-compose-v2 R-9/R-14: the v2 door owns v2/unknown sessions
        return exec_build_team_v2(tool_input, sess, store=store, state=state)
    analysis = sess.get("analysis")
    if not isinstance(analysis, dict) or not analysis:
        return ({"error": "NO_ANALYSIS",
                 "message_vi": "Chưa có phân tích nghiệp vụ — hãy ghi nhận phân tích "
                               "trước khi dựng đội."}, True)
    # The version this build is composed AGAINST. propose_team + design_orchestration
    # below run OUTSIDE the row lock (they call the LLM), so we CAS on this version at
    # persist time: any concurrent commit in the gap (a graph edit, a spec edit, a rival
    # build) bumps it and fails this build loud instead of clobbering that edit (R-7/R-8).
    expected_version = int(sess.get("draft_version") or 0)

    # AD-5: compose AGAINST the files the user actually uploaded — the binder pairs each
    # source with its own file, so the reconcile key and the per-skill columns come from a
    # real header instead of prose (``MISSING_SAMPLE_FOR_SOURCE`` / ``left missing key
    # columns`` both trace back to composing blind).
    from .sample_source_binding import read_uploaded_samples

    result = propose_team(analysis, tenant_id=tenant_id, session_id=session_id, locale="vi",
                          samples=read_uploaded_samples(sess))
    if not result.get("ok"):
        return ({"error": result.get("error", "COMPOSE_FAILED"),
                 "message_vi": "Không dựng được đội từ phân tích hiện tại."}, True)
    team_proposal = result["data"]

    # Orchestrate inline; fail-soft to a proposal-derived fallback graph (mirrors
    # the /propose route — never let a designer outage block the build).
    graph: dict[str, Any] | None = None
    try:
        orch = design_orchestration(team_proposal, analysis, tenant_id=tenant_id,
                                    session_id=session_id)
        if orch.get("ok"):
            graph = orch["data"]["graph"]
    except _SOURCE_ERRORS as exc:
        logger.warning("chat build_team: orchestration design failed: %s", exc)
    if not graph:
        from .platform_draft_tools import fallback_graph
        graph = fallback_graph(team_proposal)
    else:
        # Same rule as the /propose route (shared helper): nodes display the
        # persona name (An …), never the designer's task text.
        relabel_nodes_with_personas(graph, team_proposal.get("skills") or [])

    # Stamp the propose-idempotency hash (the SAME helper POST /propose uses) so
    # the user's next step into the propose phase short-circuits to THIS
    # chat-built team (and attaches skill_specs there) instead of silently
    # recomposing a different team over the one the user just saw in chat.
    proposal_input_hash: str | None = None
    try:
        from services.api.routes_teams import _analysis_input_hash
        proposal_input_hash = _analysis_input_hash(analysis)
    except ImportError as exc:  # pure-runtime deployment — propose will recompute
        logger.warning("propose-hash helper unavailable for chat build_team: %s", exc)

    updates: dict[str, Any] = {
        "team_proposal": team_proposal, "current_graph": graph,
    }
    # teams-wizard-coherence P2b: propose_team now returns op-derived skills that EMBED
    # their skill_spec (deterministic composer). Persist the flat skill_specs SoT so the
    # session is spec-complete — the next /propose short-circuit attaches them WITHOUT
    # re-running spec generation (parity with the wizard path; no LLM re-derive).
    skill_specs = [
        a["skill_spec"] for a in team_proposal.get("skills", [])
        if isinstance(a, dict) and isinstance(a.get("skill_spec"), dict)
    ]
    if not skill_specs:
        return ({"error": "COMPOSE_FAILED",
                 "message_vi": "Đội được dựng nhưng không có đặc tả thực thi hợp lệ."}, True)
    updates["skill_specs"] = skill_specs
    if proposal_input_hash:
        updates["proposal_input_hash"] = proposal_input_hash
    from services.api.teams_draft_mutations import (
        DraftMutationError, DraftStaleError, assert_membership_coherent, mutate_draft,
    )

    def build_team_patch(fresh: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        # Staleness is enforced by mutate_draft's expect_version CAS (catches ANY
        # concurrent commit — analysis, graph OR spec — not just an analysis change).
        assert_membership_coherent(graph, skill_specs, team_proposal)
        return updates, ["team_proposal", "current_graph", "skill_specs"]

    try:
        receipt = mutate_draft(
            store, session_id, tenant_id, action="build_team", target="team",
            build_patch=build_team_patch, invalidate_trial=True,
            expect_version=expected_version,
        )
    except DraftStaleError:
        # Fail-loud: a concurrent edit landed while composing. Tell the model to
        # re-read the draft and rebuild rather than blind-overwriting the edit.
        return ({"error": "DRAFT_STALE",
                 "message_vi": "Bản nháp đội vừa được thay đổi trong lúc dựng đội. "
                               "Hãy đọc lại bản nháp (get_current_draft) rồi dựng lại "
                               "để không ghi đè thay đổi đó."}, True)
    except DraftMutationError as exc:
        return ({"error": getattr(exc, "code", "COMPOSE_FAILED"),
                 "message_vi": f"Đội chưa được lưu: {exc}"}, True)
    _audit_mutation(
        tenant_id, session_id, state.actor, "chat_build_team",
        state.phase or "propose",
        before_state={"summary": analysis.get("summary")},
        after_state={"skill_count": len(team_proposal.get("skills") or []), "via": "chat",
                     "action_id": receipt.action_id},
    )
    from .chat_build_summary import record_build  # R-3: the reply comes from the stored team

    return ({"ok": True, "applied": "team", "skill_count": len(team_proposal.get("skills") or []),
             **record_build(state, team_proposal, graph), "version": receipt.after_version,
             "mutation_receipt": _queue_receipt(state, receipt)}, False)


_MUTATING_EXECUTORS = {
    "apply_draft_operations": _exec_apply_draft_operations,
    "edit_skill_operations": _exec_edit_skill_operations,
    "apply_requirement_change": _exec_apply_requirement_change,
    "submit_refined_analysis": _exec_submit_refined_analysis,
    "build_team": _exec_build_team,
}


def execute_tool(
    name: str, tool_input: dict[str, Any], red: TurnRedaction, *,
    session_id: str, tenant_id: str, state: TurnState,
) -> tuple[dict[str, Any], bool]:
    """Dispatch one tool call → ``(result_payload_for_model, is_error)``.

    Mutating tools are leftover-gated (a paraphrased sentinel must never reach
    the store) and run through the real wiring above; read-only catalog tools
    come from platform_context.TOOL_EXECUTORS; PII-bearing results are redacted
    with the turn's shared map before they go back to the model.
    """
    mutator = _MUTATING_EXECUTORS.get(name)
    if mutator is not None:
        key = (name, mutation_target(name, tool_input))
        leftover = red.leftover(tool_input)
        if leftover:
            state.mutation_outcomes[key] = False
            return ({"error": "REDACTION_LEFTOVER", "leftover_count": len(leftover),
                     "message_vi": "Dữ liệu chứa mã ẩn danh không khôi phục được — "
                                   "hãy giữ nguyên các mã «…» thay vì diễn giải lại."}, True)
        result, is_error = mutator(
            tool_input, session_id=session_id, tenant_id=tenant_id, state=state,
        )
        # LAST outcome per (action, target) wins → a same-target retry can recover.
        state.mutation_outcomes[key] = (not is_error) and bool(result.get("mutation_receipt"))
        if state.mutation_outcomes[key]:  # committed → O-1b: the activation gate's verdict
            state.contract_verdict = attach_contract_feedback(
                result, red, session_id=session_id, tenant_id=tenant_id)
        return result, is_error

    executor = TOOL_EXECUTORS.get(name) or RULE_TOOL_EXECUTORS.get(name)
    if executor is None or name == "ask_user":
        # ask_user is intercepted BEFORE dispatch — reaching here means the
        # model invented a tool; tell it so instead of crashing the turn.
        return ({"error": "UNKNOWN_TOOL", "tool": name}, True)
    try:
        result = executor(tool_input, session_id=session_id, tenant_id=tenant_id)
    except _SOURCE_ERRORS as exc:  # store/catalog outage → degrade, keep the loop alive
        logger.warning("chat tool %r failed: %s", name, exc)
        return ({"error": "TOOL_FAILED", "tool": name,
                 "message_vi": "Nguồn dữ liệu của công cụ này hiện không truy cập được."}, True)
    is_error = bool(result.get("error") or result.get("unavailable"))
    if name in PII_BEARING_TOOLS:
        result = red.redact_obj(result)
    return (result, is_error)


__all__ = [
    "BUILD_TEAM_TOOL",
    "PII_BEARING_TOOLS",
    "REFINE_ANALYSIS_TOOL",
    "REQUIRED_ANALYSIS_KEYS",
    "TOOL_SUMMARY_VI",
    "TurnRedaction",
    "TurnState",
    "execute_tool",
]
