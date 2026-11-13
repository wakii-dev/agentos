"""``pack_lint`` readiness checks (factory S3i-gen): what a workflow still waits for.

A workflow may install as ``tested`` while it waits for something only the real world can
give — and must say so, loudly, instead of reaching ``published``:

* ``planned_tool`` — a step calls a server the catalog marks PLANNED (``dwf_catalog.
  PLANNED``: its MCP does not exist yet — the FPTShop team's Web/App server, a social
  platform behind the external MCP gateway, the AgentOS survey sub-system). The finding
  names the server and the catalog's reason ("chờ MCP gateway ngoài (spec
  mcp-external-gateway)");
* ``recording`` — a machine step (``activity: edge_dispatch``, ``kind: replay_web``) has no
  ``recording_id``. A recording only comes from a real user session (never generated); the
  publish door refuses the same definition (``devices.recording_readiness``).

Both are findings only for a workflow whose requested ``status`` is ``published``; a
``tested`` one passes (that IS the hold) and the mapping report lists the reason.
"""
from __future__ import annotations

from _pack_lint_checks import Finding

from services.runtime.devices.recording_readiness import unbound_recording_steps
from services.runtime.tools.mcp_targets import target_servers


def check_readiness(workflow: dict, definition: dict, ctx, where: str) -> list[Finding]:
    """Readiness findings of one workflow (module doc) — ``definition`` is the compiled one."""
    if workflow.get("status") != "published":
        return []
    planned = getattr(ctx.catalog, "PLANNED", {}) or {}
    out: list[Finding] = []
    for step in definition.get("steps") or []:
        if step.get("activity") != "mcp_call":
            continue
        for server in target_servers(step.get("inputs") or {}):  # bound: each listed server
            if server in planned:
                out.append(Finding("planned_tool", f"{where}.steps.{step.get('id')}",
                                   f"calls planned server {server!r} ({planned[server]}) — "
                                   "keep the workflow 'tested' until its MCP exists"))
    for sid, reason in unbound_recording_steps(definition):
        out.append(Finding("recording", f"{where}.steps.{sid}",
                           f"machine step has no recording ({reason}) — keep the workflow "
                           "'tested' until a recording from a real session is bound"))
    return out


__all__ = ["check_readiness"]
