"""Source 4 of the approval-card ticket info: ONE fresh ``jira_get_issue`` read with the workflow
OWNER's credential (spec ams-approval-card-ticket-info R-2 (c)(d), AD-5, AD-10, T-5).

Harness component: **Tool** (the read goes through the shared MCP read door
``mcp_options.call_read``, same as ``services/api/_approval_actor_ready._read_field``) under
**Governance** (only a ``skill_owner_secret`` server is ever called; a person's PAT is never
borrowed: ``principal_token=None``).

:func:`build_reader` returns the closure :func:`approval_ticket._reader_for` hands to
``enrich_card``. It raises :class:`TicketReadFailed` with a reason from the closed list
``no_server | not_owner_server | no_usage | auth | timeout | error``. The 8 s cap is applied by
the caller (``READ_TIMEOUT_S``). Nothing of the ticket (summary, description) is logged.
"""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Mapping

from services.runtime.approval_ticket import TicketReadFailed

logger = logging.getLogger("agentos.runtime.approval_ticket")

TOOL = "jira_get_issue"
KEY_ARG = "issue_key"
_AUTH_REASONS = frozenset({"auth", "sso_required"})


def _gated_servers(definition: Mapping[str, Any], step_id: str | None) -> list[str]:
    """Distinct servers (definition order) of the MCP usages the approval step GATES — the
    systems this approval is about; each names a connection system to look a read server up in."""
    from services.runtime.ai.mcp_step import McpStepError
    from services.runtime.tools.mcp_credentials_resolve import definition_usages
    from services.runtime.tools.mcp_gate import _gating_approvals

    steps = list(definition.get("steps") or [])
    try:
        usages = definition_usages(dict(definition))
    except McpStepError:
        return []
    out: list[str] = []
    for u in usages:
        gating = {str(a.get("id")) for a in _gating_approvals(steps, str(u["usage_id"]))}
        server = str(u["server_key"])
        if str(step_id) in gating and server not in out:
            out.append(server)
    return out


def _reason_of(exc: Exception) -> str:
    reason = str(getattr(exc, "reason", "") or "")
    if reason in _AUTH_REASONS:
        return "auth"
    return "timeout" if reason == "timeout" else "error"


def build_reader(store: Any, run: Mapping[str, Any], run_id: str, step_id: str | None,
                 definition: Mapping[str, Any], *,
                 call: Callable[..., Awaitable[Any]] | None = None,
                 resolve: Callable[..., Any] | None = None) -> Callable[[str], Awaitable[Any]]:
    """``await reader(key)`` → the raw ``jira_get_issue`` output of the owner-credential read.
    ``call`` / ``resolve`` are the hub / policy seams of ``call_read`` (tests inject fakes)."""
    tenant_id = str(run.get("tenant_id") or "")
    workflow_id = str(run.get("workflow_id") or "")

    async def read(key: str) -> Mapping[str, Any] | None:
        from services.runtime.db_async import options_connection
        from services.runtime.tools.mcp_client_hub import McpCallError
        from services.runtime.tools.mcp_options import (
            OptionsSourceError, call_read, owner_usage, server_serving_read)
        from services.runtime.workers.membership import worker_of_run

        if not tenant_id:
            raise TicketReadFailed("no_server")
        candidates = _gated_servers(definition, step_id)
        if not candidates:
            raise TicketReadFailed("no_usage")
        failure = "no_server"
        # off-loop acquire/release + the shared choices limit (#2711)
        async with options_connection(store) as conn:  # read-only
            for write_server in candidates:
                try:
                    server = server_serving_read(conn, tenant_id=tenant_id,
                                                 write_server=write_server, tool=TOOL)
                except OptionsSourceError:
                    continue
                try:
                    usage = owner_usage(
                        conn, tenant_id=tenant_id, workflow_id=workflow_id, run_id=run_id,
                        definition=definition, approval_step=str(step_id or ""), server=server)
                except OptionsSourceError:
                    failure = "no_usage"
                    continue
                if usage is None:  # runner_pat / approver_pat / item_actor_pat: never a PAT
                    if failure == "no_server":
                        failure = "not_owner_server"
                    continue
                try:
                    outcome = await call_read(
                        conn, tenant_id=tenant_id, server=server, tool=TOOL,
                        arguments={KEY_ARG: key}, principal_token=None, principal_sub=None,
                        worker_id=worker_of_run(conn, run_id) or None, usage=usage,
                        call=call, resolve=resolve)
                except (OptionsSourceError, McpCallError) as exc:
                    raise TicketReadFailed(_reason_of(exc)) from None
                output = getattr(outcome, "output", None)
                if not isinstance(output, Mapping) or not output:
                    raise TicketReadFailed("error")
                return output  # at most one read per card: first owner server wins
        raise TicketReadFailed(failure)

    return read
