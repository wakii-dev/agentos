"""Starting a confirmed chat plan — the route's one call into the executor.

Split out of ``routes_chat_gateway`` when that file reached its 400-LOC route
budget (rules.md §6.2): the route owns request shapes, error mapping and the
stream; starting a run is a service concern with its own invariants, documented
below.
"""
from __future__ import annotations

import logging
from typing import Any, Mapping

from .auth import Principal
from .errors import workflow_problem

logger = logging.getLogger("agentos.api.chat_dispatch")


async def start_confirmed_plan(
    principal: Principal, tenant_id: str, prepared: Mapping[str, Any],
    *, principal_token: str | None = None,
) -> dict[str, Any]:
    """Start the confirmed plan through the ONE executor (``intent/dispatch``).

    ``start_run`` is the canonical path ``POST /runs`` uses: it stamps the run
    row, then starts the durable workflow with the run id AS the Temporal
    workflow id — so a duplicate start is a no-op rather than a second run.

    Two pieces of request context travel with it, because a chat-started run has
    no HTTP request of its own once it reaches the worker:

    * ``principal_token`` — the caller's own bearer, vaulted against the run id
      for a ``token_strategy="user"`` tool server, so the company system
      authorises the real person. Never on the run row, never logged.
    * ``worker_id`` — the digital worker that owns the process: the identity the
      run acts as, and the one the vault lets read that credential.

    A dispatch failure is an honest 503 BEFORE the stream opens, never an error
    frame on a turn that looked like it had begun.
    """
    from services.runtime.intent.dispatch import DispatchError, start_run
    from services.runtime.tools.mcp_credential_gate import CredentialNotReady

    from .routes_runs import _get_store, _get_temporal_client

    store = _get_store()
    try:
        client = await _get_temporal_client()
        run_id = await start_run(
            prepared["plan"], principal=principal, store=store, client=client,
            workflow_id=str(prepared["workflow_id"]),
            principal_token=principal_token,
            worker_id=str(prepared.get("worker_id") or "") or None)
    except PermissionError as exc:
        raise workflow_problem(
            "PERMISSION_DENIED", detail="Việc này thuộc nhân viên số anh chị chưa được giao.",
            detail_en=str(exc), scope="chat_gateway", phase="chat",
            extensions={"reason": "worker_not_assigned"}) from exc
    except CredentialNotReady as exc:  # mcp-enabler T-6: owner connection missing
        raise workflow_problem(
            "RESOURCE_CONFLICT", detail=str(exc), detail_en=str(exc), scope="chat_gateway",
            phase="chat", extensions={"reason": "credential_not_ready",
                                      "missing": exc.missing}) from exc
    except DispatchError as exc:
        logger.error("chat confirm: could not start %s: %s",
                     prepared.get("workflow_id"), exc)
        detail = "Em chưa gửi được việc vào hàng chờ. Anh chị thử lại nhé."
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE", detail=detail, detail_en=detail,
            scope="chat_gateway", phase="chat",
            extensions={"reason": "run_start_failed"}) from exc
    return {"run_id": run_id, "store": store, "tenant_id": tenant_id}


def run_context(conn: Any, plan: Any, turn_id: str, tenant_id: str,
                workflow_id: str | None = None) -> dict[str, Any]:
    """What starting / relaying a confirmed plan needs (one place for both paths).

    ``workflow_id`` is the one the confirmation was parked with: a tool plan (R-7) runs
    the ephemeral workflow compiled at preview, not anything its label names."""
    from services.runtime.ai.mcp_chat_plan import is_tool_plan
    from services.runtime.ai.surface_cowork import definition_of, workflow_context
    from services.runtime.intent.labels import ref_of

    if is_tool_plan(plan.kind, plan.target):
        if not workflow_id:
            raise workflow_problem(
                "RESOURCE_CONFLICT", detail="Việc này cần xác nhận lại.",
                detail_en="tool confirmation has no compiled workflow", scope="chat_gateway",
                phase="chat", extensions={"reason": "tool_plan_unbound"})
        context = workflow_context(conn, workflow_id, tenant_id)
    else:
        workflow_id = ref_of(plan.target)
        context = definition_of(conn, plan.target, tenant_id)
    definition = context.get("definition") or {}
    steps = definition.get("steps")
    return {"cancelled": False, "plan": plan, "turn_id": turn_id,
            "workflow_id": workflow_id, "definition": definition,
            # The digital worker that OWNS the process = the identity the run
            # acts as; the vault binds the requester credential to it.
            "worker_id": str(context.get("worker_id") or ""),
            "steps_total": len(steps) if isinstance(steps, list) else 0}


def _reply_guard(prepared: Mapping[str, Any]):
    """The output guard for a tool reply (end-user surface ⇒ fail-closed in guard_answer)."""
    from services.runtime.ai.surface_cowork import guard_answer

    from ._kb_db import kb_connection

    def guard(text: str) -> str | None:
        with kb_connection() as conn:
            return guard_answer(conn, question=str(prepared["plan"].target), answer=text,
                                tenant_id=str(prepared["tenant_id"]),
                                turn_id=str(prepared.get("turn_id") or ""))

    return guard


def tool_reply_now(prepared: Mapping[str, Any]) -> str | None:
    """The quoted result of a FINISHED tool plan run (R-7), or ``None`` (not a tool plan,
    not finished successfully). SYNC — call after the run relay ended."""
    from services.runtime.ai.mcp_chat_plan import is_tool_plan, tool_reply

    plan, store, run_id = prepared.get("plan"), prepared.get("store"), prepared.get("run_id")
    if plan is None or store is None or not run_id or not is_tool_plan(plan.kind, plan.target):
        return None
    return tool_reply(store.list_steps(str(run_id)), run=store.get_run(str(run_id)),
                      guard=_reply_guard(prepared))


async def await_tool_reply(prepared: Mapping[str, Any]) -> str | None:
    """:func:`tool_reply_now` after a bounded wait — for the one-shot Portal door."""
    from services.runtime.ai import mcp_chat_plan

    plan, store, run_id = prepared.get("plan"), prepared.get("store"), prepared.get("run_id")
    if plan is None or store is None or not run_id or \
            not mcp_chat_plan.is_tool_plan(plan.kind, plan.target):
        return None
    return await mcp_chat_plan.await_tool_reply(
        read_run=lambda: store.get_run(str(run_id)),
        read_steps=lambda: store.list_steps(str(run_id)), guard=_reply_guard(prepared))


def remember_run(prepared: Mapping[str, Any]) -> None:
    """Link the started run to its confirmation so a same-key retry finds it."""
    from services.runtime.ai import chat_confirm

    from ._kb_db import kb_connection

    if prepared.get("task_id") and prepared.get("run_id"):
        with kb_connection() as conn:
            chat_confirm.record_run(conn, task_id=str(prepared["task_id"]),
                                    run_id=str(prepared["run_id"]))


__all__ = ["await_tool_reply", "remember_run", "run_context", "start_confirmed_plan",
           "tool_reply_now"]
