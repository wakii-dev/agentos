"""MCP servers an activity calls from INSIDE its own code (#3019).

Harness component (rules.md §0): **Governance** + **Security**. ``definition_usages`` reads
"which step calls which server" from ``mcp_call`` steps. An activity such as ``mail_send``
calls ``mcp_call`` itself, so its step names no server. Without this table the pack's
strategy for that server was never written for the workflow (``_seed_usage_strategies``)
and the call ran with the server default of whichever pack was installed first
(FADS-53496: ``wf_mail_send`` sent as the owner instead of the approver).

Plain data, no import of the activities (the workflow sandbox reads this module). The
activity pins its own servers against this table in a test.
"""
from __future__ import annotations

#: activity name → the servers it calls, in call order.
ACTIVITY_MCP_SERVERS: dict[str, tuple[str, ...]] = {
    "mail_send": ("mail", "mail-dispatch"),
    "mail_track_replies": ("mail-replies",),
}

#: The activity that calls the server its own inputs name (``mcp_gate.FOLDER_TRANSFER_ACTIVITY``,
#: pinned by a test; a literal here so this module imports nothing).
SERVER_FROM_INPUTS = "folder_transfer"


def activity_usages(step: object) -> list[dict]:
    """One usage per server the step's activity calls (``usage_id`` = the step id);
    ``[]`` for a step that is not a dict or whose activity calls no MCP server."""
    if not isinstance(step, dict):
        return []
    servers = ACTIVITY_MCP_SERVERS.get(str(step.get("activity") or ""), ())
    if step.get("activity") == SERVER_FROM_INPUTS:
        inputs = step.get("inputs") if isinstance(step.get("inputs"), dict) else {}
        servers = (str(inputs["server"]),) if inputs.get("server") else ()
    return [{"usage_id": str(step.get("id")), "server_key": s, "skill_id": None}
            for s in servers]


__all__ = ["ACTIVITY_MCP_SERVERS", "SERVER_FROM_INPUTS", "activity_usages"]
