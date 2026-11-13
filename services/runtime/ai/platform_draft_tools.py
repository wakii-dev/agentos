"""Draft projection and turn-owned tool stubs split from platform_context."""
from __future__ import annotations

from typing import Any


def fallback_graph(team_proposal: dict[str, Any]) -> dict[str, Any]:
    """Derive a persona-labelled graph when orchestration design is unavailable."""
    orchestration = team_proposal.get("orchestration") or {}
    return {
        "nodes": [
            {"id": skill["id"], "type": skill.get("skill_type", "transform"),
             "data": {"label": skill["name"], "title": skill["name"]}}
            for skill in (team_proposal.get("skills") or [])
            if skill.get("id") and skill.get("name")
        ],
        "edges": orchestration.get("edges", []),
        "parallel_groups": orchestration.get("parallel_groups", []),
    }


def exec_get_current_draft(tool_input: dict[str, Any], *, session_id: str,
                           tenant_id: str) -> dict[str, Any]:
    from services.api.teams_session_store import get_teams_session_store
    from services.runtime.ai.skill_identity import canonical_skill_id

    sess = get_teams_session_store().get(session_id)
    if not sess or sess.get("tenant_id") != tenant_id:
        return {"error": "SESSION_NOT_FOUND", "message_vi": "Không tìm thấy phiên tạo đội."}
    proposal = sess.get("team_proposal") or {}
    specs = {
        canonical_skill_id(spec.get("skill_id")): spec
        for spec in (sess.get("skill_specs") or []) if isinstance(spec, dict)
    }
    skills = [
        {
            **{k: a.get(k) for k in ("id", "name", "skill_type", "mission") if k in a},
            "operations": (specs.get(canonical_skill_id(a.get("id"))) or {}).get("operations", []),
        }
        for a in (proposal.get("skills") or []) if isinstance(a, dict)
    ]
    intake_spec = sess.get("intake_spec") or {}
    return {
        "session_id": session_id, "phase": sess.get("phase"), "status": sess.get("status"),
        "name": sess.get("name"), "typed_description": sess.get("typed_description") or "",
        "analysis": sess.get("analysis"),
        # Structured intake is the executable SoT before a team is built. Expose the
        # full user-owned intake so requirement changes can copy the current transform
        # and alter only the requested field instead of guessing from analysis text.
        "intake": intake_spec.get("intake") if isinstance(intake_spec, dict) else None,
        "skills": skills,
        "graph": sess.get("current_graph"),
        "new_types_needed": proposal.get("new_types_needed") or [],
        **_v2_open_questions(sess),
    }


def _v2_open_questions(sess: dict[str, Any]) -> dict[str, Any]:
    """Compose-v2 draft: the IR's open questions (minus recorded gaps) so the model can
    name the one the person answers (``build_team.element_id``). Platform copy, no
    customer value; absent for a v1 draft."""
    state = sess.get("process_ir")
    if not isinstance(state, dict):
        return {}
    from .process_ir.clarify import open_questions

    return {"open_questions": [
        {k: q.get(k) for k in ("id", "element_id", "reason", "text")}
        for q in open_questions(state)]}


def exec_apply_draft_operations(tool_input: dict[str, Any], *, session_id: str,
                                tenant_id: str) -> dict[str, Any]:
    raise NotImplementedError("apply_draft_operations is wired in the chat_worker stage")


def exec_edit_skill_operations(tool_input: dict[str, Any], *, session_id: str,
                               tenant_id: str) -> dict[str, Any]:
    raise NotImplementedError(
        "edit_skill_operations is wired in chat_worker_tools through prepare_spec_edit"
    )


def exec_ask_user(tool_input: dict[str, Any], *, session_id: str,
                  tenant_id: str) -> dict[str, Any]:
    raise NotImplementedError(
        "ask_user is intercepted by the chat_worker loop (turn-ending tool)"
    )


__all__ = [
    "exec_apply_draft_operations", "exec_ask_user", "exec_edit_skill_operations",
    "exec_get_current_draft", "fallback_graph",
]
