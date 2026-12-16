"""Starting a confirmed chat plan — the route's one call into the executor.

Split out of ``routes_chat_gateway`` when that file reached its 400-LOC route
budget (rules.md §6.2): the route owns request shapes, error mapping and the
stream; starting a run is a service concern with its own invariants, documented
below.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Mapping

from .auth import Principal
from .errors import workflow_problem

logger = logging.getLogger("agentos.api.chat_dispatch")

#: ``reason`` of a confirm refused because the plan's MCP tool no longer admits the
#: caller (its server's ``allowed_roles``, R-11) — re-judged at confirm time (#3038).
TOOL_REFUSED_REASON = "tool_not_allowed"


def assert_tool_still_allowed(conn: Any, principal: Principal, stored: Mapping[str, Any],
                              tenant_id: str, decision: str = "approve") -> None:
    """R-11 on the confirm doors, BEFORE the confirmation is consumed (a refusal must
    not burn it): a tool plan is re-judged by ``mcp_chat_plan.recheck_tool_plan`` (THE
    gate ``compile_tool_plan`` used when parking). A cancel, or a plan that is not a
    tool plan, passes untouched. Refusal ⇒ 403 ``PERMISSION_DENIED``, reason
    :data:`TOOL_REFUSED_REASON`, the ``ERR_MCP_TOOL_*`` code in ``tool_error``."""
    from services.runtime.ai.mcp_chat_plan import recheck_tool_plan, tool_refusal_text
    from services.runtime.ai.mcp_tool_choice import ToolChoiceError

    if decision == "cancel":
        return
    try:
        recheck_tool_plan(conn, kind=str(stored.get("kind") or ""),
                          target=str(stored.get("target") or ""), principal=principal,
                          tenant_id=tenant_id)
    except ToolChoiceError as exc:
        logger.warning("tool confirm refused (actor=%s target=%s): %s",
                       principal.username, stored.get("target"), exc.code)
        raise workflow_problem(
            "PERMISSION_DENIED", detail=tool_refusal_text(exc),
            detail_en="This tool is not open to you.", scope="chat_gateway", phase="chat",
            extensions={"reason": TOOL_REFUSED_REASON, "tool_error": exc.code}) from exc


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
    from services.runtime.intent.sheet_page_read import KIND as SHEET_KIND

    from .routes_runs import _get_store, _get_temporal_client

    if prepared["plan"].kind == SHEET_KIND:
        return await _start_sheet_plan(principal, tenant_id, prepared)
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


# ── sheet_page_read (spec cowork-sheet-row-enrich H2) ─────────────────────────

async def _start_sheet_plan(principal: Principal, tenant_id: str,
                            prepared: Mapping[str, Any]) -> dict[str, Any]:
    """Start a confirmed ``sheet_page_read`` plan through ``page_read_plan.start`` (H1:
    activates the person's process, then starts its run on the canonical path).

    No read grant on the page's origin (``PermissionRequired``) ⇒ NOTHING is started,
    the confirmation is parked again for the same (turn, plan_hash) — so the client
    re-sends the very same ``confirm`` once the person allowed the site — and the turn
    streams a ``permission_request`` card instead of the run (``"stream"``; until the
    route consumes it, ``cancelled`` makes the route's own stream say nothing ran).
    """
    import inspect

    from services.runtime.intent import sheet_page_read as sheet
    from services.runtime.intent.dispatch import DispatchError

    from ._kb_db import kb_connection
    from .routes_runs import _get_store

    plan = prepared["plan"]
    plans = sheet.planner()
    proposal_id = sheet.proposal_id_of(plan.target)

    def _start_sync() -> Any:
        with kb_connection() as conn:
            return plans.start(conn, principal=principal, tenant_id=tenant_id,
                               proposal_id=proposal_id)

    try:
        if inspect.iscoroutinefunction(plans.start):
            with kb_connection() as conn:
                started = await plans.start(conn, principal=principal, tenant_id=tenant_id,
                                            proposal_id=proposal_id)
        else:
            started = await asyncio.to_thread(_start_sync)
    except plans.PermissionRequired as exc:
        origin = str(getattr(exc, "origin", "") or (exc.args[0] if exc.args else ""))
        await asyncio.to_thread(_repark, principal, tenant_id, plan)
        card = sheet.permission_card(origin)
        return {"cancelled": True, "stream": _cards_stream([card], text=(
            f"Em chưa chạy việc này: anh chị cần cho phép em đọc trang "
            f"{card['origin'].split('://', 1)[-1]} trước. Cho phép xong anh chị bấm Chạy "
            "lại giúp em nhé."))}
    except LookupError as exc:
        raise workflow_problem(
            "RESOURCE_CONFLICT", detail="Kế hoạch này không còn — anh chị gửi lại file giúp em.",
            detail_en=str(exc), scope="chat_gateway", phase="chat",
            extensions={"reason": "proposal_unavailable"}) from exc
    except DispatchError as exc:     # the canonical start path failed (same 503 as above)
        logger.error("chat confirm: could not start sheet plan %s: %s", proposal_id, exc)
        detail = "Em chưa gửi được việc vào hàng chờ. Anh chị thử lại nhé."
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE", detail=detail, detail_en=detail,
            scope="chat_gateway", phase="chat",
            extensions={"reason": "run_start_failed"}) from exc
    store = _get_store()
    run_id, workflow_id = str(started["run_id"]), str(started["workflow_id"])
    with kb_connection() as conn:
        context = run_context(conn, plan, str(prepared.get("turn_id") or ""), tenant_id,
                              workflow_id)
    out = {"run_id": run_id, "workflow_id": workflow_id, "store": store,
           "tenant_id": tenant_id, "definition": context["definition"],
           "steps_total": context["steps_total"]}
    return {**out, "stream": sheet_run_stream({**dict(prepared), **out, "principal": principal})}


async def chip_turn_stream(principal: Principal, tenant_id: str, body: Any,
                           label: str | None, turn_stream: Any, creds: Any = None) -> Any:
    """The stream of a text / chip / form turn. A ``retry_failed`` chip
    (``sheet_read:retry:<run_id>``, spec cowork-sheet-row-enrich R-9) starts the retry of
    that run's failed rows and relays it like a confirmed sheet run (``runs.trigger``, the
    run must be the caller's own); any other turn is ``turn_stream(...)`` with the caller's
    bearer (``creds``: read-tool choices of a slot load as the requester, R-4). Refusals are problem+json BEFORE the stream, like every other effect door here."""
    from services.runtime.intent import sheet_page_read as sheet

    if getattr(body.message, "kind", "") != "chip" or sheet.retry_run_of(label) is None:
        return turn_stream(principal, tenant_id, body, label,
                           getattr(creds, "credentials", None))
    from services.runtime.ai.surface_cowork import workflow_context

    from ._kb_db import kb_connection
    from .authz_evaluator import authorize
    from .routes_runs import _get_store

    def refuse(code: str, detail: str, reason: str, exc: Exception | None = None) -> Exception:
        return workflow_problem(code, detail=detail, detail_en=str(exc or detail),
                                scope="chat_gateway", phase="chat",
                                extensions={"reason": reason})

    if not authorize(principal, "runs.trigger").allow:
        raise refuse("PERMISSION_DENIED", "Anh chị chưa có quyền khởi chạy việc này.",
                     "runs_trigger_required")
    plans = sheet.planner()
    try:
        with kb_connection() as conn:
            started = await sheet.retry_chip(
                conn, principal=principal, tenant_id=tenant_id, label=str(label),
                turn_id=str(getattr(body.message, "of_turn", "") or "") or None)
    except plans.PermissionRequired as exc:
        card = sheet.permission_card(str(exc.origin))
        return _cards_stream([card], text=(
            f"Em chưa chạy lại được: anh chị cần cho phép em đọc trang "
            f"{card['origin'].split('://', 1)[-1]} trước, rồi bấm Thử lại giúp em nhé."))
    except plans.RetryNotFound as exc:
        raise refuse("RUN_NOT_FOUND", "Em không tìm thấy lượt chạy này của anh chị.",
                     "retry_run_not_found", exc) from exc
    except plans.RetryUnavailable as exc:
        raise refuse("RESOURCE_CONFLICT", str(exc), f"retry_{exc.reason}", exc) from exc
    run_id, workflow_id = str(started["run_id"]), str(started["workflow_id"])
    with kb_connection() as conn:
        definition = workflow_context(conn, workflow_id, tenant_id).get("definition") or {}
    steps = definition.get("steps")
    return sheet_run_stream({"run_id": run_id, "workflow_id": workflow_id,
                             "store": _get_store(), "tenant_id": tenant_id,
                             "principal": principal, "definition": definition,
                             "steps_total": len(steps) if isinstance(steps, list) else 0})


def _repark(principal: Principal, tenant_id: str, plan: Any) -> None:
    """Park the plan again under the same (turn, plan_hash) after a refused start."""
    from services.runtime.ai import chat_confirm
    from services.runtime.intent.sheet_page_read import TITLE

    from ._kb_db import kb_connection

    with kb_connection() as conn:
        chat_confirm.create_confirmation(
            conn, tenant_id=tenant_id, plan=plan, principal_sub=principal.username,
            title=f"Xác nhận: {TITLE.lower()}")


async def _cards_stream(cards_: list[dict[str, Any]], *, text: str = "") -> Any:
    """A whole turn made of templated text + already validated cards."""
    import secrets

    from services.runtime.ai.chat_stream import UiMessageStream

    out = UiMessageStream("msg_" + secrets.token_hex(6))
    yield out.start()
    for frame in out.text(text):
        yield frame
    for card in cards_:
        yield out.card(card)
    for frame in out.finish():
        yield frame


async def sheet_run_stream(prepared: Mapping[str, Any]) -> Any:
    """The confirm turn of a started sheet run: the route's run-status relay, then —
    when the run ended inside the relay window — ``run_result`` with ``diff`` /
    ``summary`` and, for a partial / failed run, ``error_recovery``. A run still going
    when the window closes ends the turn; the client follows ``/runs/{id}/events``."""
    import secrets

    from services.runtime.ai.chat_card_schema import TERMINAL_RUN_PHASES
    from services.runtime.ai.chat_stream import UiMessageStream, relay_run_status
    from services.runtime.ai.chat_run_followup import recheck_of_run
    from services.runtime.run_result_chat import result_card_for
    from services.runtime.intent.sheet_run_end import end_cards

    from .routes_chat_gateway import _pending_approval, _safe_error

    out = UiMessageStream("msg_" + secrets.token_hex(6))
    yield out.start()
    run_id, store = str(prepared["run_id"]), prepared["store"]
    viewer = prepared.get("principal")  # C-3: the card is read as the person who is chatting
    try:
        async for card in relay_run_status(
                run_id=run_id, workflow_id=str(prepared["workflow_id"]),
                steps_total=int(prepared.get("steps_total") or 0),
                read_run=lambda: store.get_run(run_id),
                read_steps=lambda: store.list_steps(run_id),
                read_approval=lambda: _pending_approval(store, run_id, viewer),
                read_recheck=lambda run: recheck_of_run(store, run)):
            yield out.card(card)
        run = await asyncio.to_thread(store.get_run, run_id) or {}
        phase = str(run.get("status") or "")
        if phase in TERMINAL_RUN_PHASES:
            steps = await asyncio.to_thread(store.list_steps, run_id)
            # the run's PINNED definition, loaded by the builder — never the live
            # ``prepared["definition"]`` (spec chat-run-result-tables AD-6)
            base = await asyncio.to_thread(result_card_for, run, store=store,
                                           door="cowork_chat", steps=steps)
            text, cards_ = end_cards(run_id=run_id, phase=phase, base_card=base, steps=steps)
            for frame in out.text(text):
                yield frame
            for card in cards_:
                yield out.card(card)
    except Exception as exc:  # noqa: BLE001 — terminal: never a torn stream
        logger.exception("sheet run relay failed (run=%s)", run_id)
        yield out.error(_safe_error(exc))
    for frame in out.finish():
        yield frame


def run_context(conn: Any, plan: Any, turn_id: str, tenant_id: str,
                workflow_id: str | None = None) -> dict[str, Any]:
    """What starting / relaying a confirmed plan needs (one place for both paths).

    ``workflow_id`` is the one the confirmation was parked with: a tool plan (R-7) runs
    the ephemeral workflow compiled at preview, not anything its label names."""
    from services.runtime.ai.mcp_chat_plan import is_tool_plan
    from services.runtime.ai.surface_cowork import definition_of, workflow_context
    from services.runtime.intent.labels import ref_of
    from services.runtime.intent.sheet_page_read import KIND as SHEET_KIND

    if plan.kind == SHEET_KIND:
        # The process is activated when the run starts (``page_read_plan.start``), so
        # its workflow is known only from then on — a same-key replay reads it back
        # from the confirmation (``chat_confirm.record_run``).
        context = workflow_context(conn, workflow_id, tenant_id) if workflow_id else {}
    elif is_tool_plan(plan.kind, plan.target):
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
            "workflow_id": workflow_id or "", "definition": definition,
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
                                    run_id=str(prepared["run_id"]),
                                    workflow_id=str(prepared.get("workflow_id") or "") or None)


__all__ = ["TOOL_REFUSED_REASON", "assert_tool_still_allowed", "await_tool_reply",
           "chip_turn_stream", "remember_run", "run_context", "sheet_run_stream",
           "start_confirmed_plan", "tool_reply_now"]
