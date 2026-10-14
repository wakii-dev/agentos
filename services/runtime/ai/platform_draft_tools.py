"""Draft projection and turn-owned tool stubs split from platform_context."""
from __future__ import annotations

from typing import Any


def fallback_graph(team_proposal: dict[str, Any]) -> dict[str, Any]:
    """Derive a persona-labelled graph when orchestration design is unavailable."""
    orchestration = team_proposal.get("orchestration") or {}
    return {
        "nodes": [
            {"id": agent["id"], "type": agent.get("archetype", "transform"),
             "data": {"label": agent["name"], "title": agent["name"]}}
            for agent in (team_proposal.get("agents") or [])
            if agent.get("id") and agent.get("name")
        ],
        "edges": orchestration.get("edges", []),
        "parallel_groups": orchestration.get("parallel_groups", []),
    }


def exec_get_current_draft(tool_input: dict[str, Any], *, session_id: str,
                           tenant_id: str) -> dict[str, Any]:
    from services.api.teams_session_store import get_teams_session_store
    from services.runtime.ai.agent_identity import canonical_agent_id

    sess = get_teams_session_store().get(session_id)
    if not sess or sess.get("tenant_id") != tenant_id:
        return {"error": "SESSION_NOT_FOUND", "message_vi": "Không tìm thấy phiên tạo đội."}
    proposal = sess.get("team_proposal") or {}
    specs = {
        canonical_agent_id(spec.get("agent_id")): spec
        for spec in (sess.get("agent_specs") or []) if isinstance(spec, dict)
    }
    agents = [
        {
            **{k: a.get(k) for k in ("id", "name", "archetype", "mission") if k in a},
            "operations": (specs.get(canonical_agent_id(a.get("id"))) or {}).get("operations", []),
        }
        for a in (proposal.get("agents") or []) if isinstance(a, dict)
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
        "agents": agents,
        "graph": sess.get("current_graph"),
        "new_types_needed": proposal.get("new_types_needed") or [],
    }


def exec_apply_draft_operations(tool_input: dict[str, Any], *, session_id: str,
                                tenant_id: str) -> dict[str, Any]:
    raise NotImplementedError("apply_draft_operations is wired in the chat_agent stage")


def exec_edit_agent_operations(tool_input: dict[str, Any], *, session_id: str,
                               tenant_id: str) -> dict[str, Any]:
    raise NotImplementedError(
        "edit_agent_operations is wired in chat_agent_tools through prepare_spec_edit"
    )


def exec_ask_user(tool_input: dict[str, Any], *, session_id: str,
                  tenant_id: str) -> dict[str, Any]:
    raise NotImplementedError(
        "ask_user is intercepted by the chat_agent loop (turn-ending tool)"
    )


__all__ = [
    "exec_apply_draft_operations", "exec_ask_user", "exec_edit_agent_operations",
    "exec_get_current_draft", "fallback_graph",
]
