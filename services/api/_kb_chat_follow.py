"""Portal Tím follows the run it started — the relay stream + the recheck chip.

Spec ``docs/specs/access-request-chat-self-service.html`` R-8 / R-12 (OQ-1, OQ-3).
Split out of ``routes_kb_chat_intent`` (400-LOC route budget, rules §6.2): the route
owns request shapes and refusals; this module owns the stream and the recheck plan.

The stream speaks the KB chat SSE vocabulary (``event: <name>\\ndata: <json>``, the
same frames ``POST /kb/chat`` sends, one FE parser):

* ``card`` — a ``run_status`` card each time the run changes, from the EXISTING relay
  (``chat_stream.relay_run_status``, ``RELAY_MAX_SECONDS``). ``degraded_reason`` is
  held back on these: it is shown only in the final, guard-cleared message (§4.6).
  A run that hands work on is followed into the child in the same turn and the same
  ``RELAY_MAX_SECONDS`` (``chat_run_chain``, spec chat-inline-approval R-1), so
  ``run_id`` on these cards changes when the chain moves;
* ``done`` — the pinned ``done`` payload (``_kb_chat_contract.done_payload``):
  ``reply`` = the message text, ``cards`` = final ``run_status`` (+ ``approval`` when
  parked, carrying what THIS viewer may do — ``_kb_chat_viewer``, never stored —, +
  ``next_steps`` recheck chip when degraded), ``conversation_id`` /
  ``message_id`` = the row now in the transcript (``ai/kb_run_message``);
* ``error`` — ``{error: "STREAM_FAILED", message_vi}``, like the KB stream.

The message the ``done`` frame carries is WRITTEN before the frame goes out, so a
reload shows it; when the client goes away mid-relay it is still written (shielded
``finally``), so the run-end hook can find the conversation (the link is that row).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator
from typing import Any, Mapping

import anyio

from services.runtime.ai.chat_cards import _PHASE_TEXT

from ._chat_dispatch import tool_reply_now
from ._kb_chat_contract import done_payload
from ._kb_chat_sse import _sse_frame
from .auth import Principal
from .errors import workflow_problem

logger = logging.getLogger("agentos.api.kb_chat_follow")

#: ``kb_conversation.title`` of a conversation opened by a confirm with none.
_TITLE_FALLBACK = "Việc đã gửi từ trò chuyện"
_STREAM_ERROR = {"error": "STREAM_FAILED",
                 "message_vi": "Em mất dấu lượt chạy này — anh chị mở trang lượt chạy giúp em."}


def _without_reason(card: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(card)
    if out.get("card") == "run_status":
        out["degraded_reason"] = None
        if out.get("phase") == "failed":  # its sentence carries the reason (#3345)
            out["status_text"] = _PHASE_TEXT["failed"]
    return out


def _record(prepared: Mapping[str, Any], state: dict[str, Any], *, principal: Principal,
            tenant_id: str, turn_id: str, reply: str | None,
            approval: Mapping[str, Any] | None) -> dict[str, Any]:
    """Compose + write the message for the run as it stands; the ``done`` data."""
    from services.runtime.ai import kb_answer_store, kb_run_message, kb_run_settle

    from ._kb_chat_viewer import asker_may_decide, viewer_cards
    from ._kb_db import kb_connection

    store, run_id = prepared["store"], str(prepared["run_id"])
    run = store.get_run(run_id) or {}
    with kb_connection() as conn:
        message = kb_run_message.message_for(conn, store, run, turn_id=turn_id,
                                             tool_reply=reply, approval_card=approval,
                                             may_decide=asker_may_decide(store, principal))
        if not state.get("conversation_id"):
            state["conversation_id"] = kb_answer_store.create_conversation(
                conn, tenant_id, principal.username, title=message.title or _TITLE_FALLBACK)
        message_id, created = kb_run_message.write(
            conn, tenant_id=tenant_id, conversation_id=str(state["conversation_id"]),
            message=message)
        kb_run_settle.settle_ancestors(conn, store, tenant_id=tenant_id, message=message,
                                       conversation_id=str(state["conversation_id"]))
    state["message_id"] = message_id
    if message.kind == kb_run_message.KIND_FOLLOW:
        _catch_up(store, message.run_id)
    if created and message.kind == kb_run_message.KIND_RESULT and message.recap_expected:
        # This relay created the run_result row ⇒ it owns the recap (spec kb-chat-run-recap
        # R-5), on the recap's own threads: never a model call in the request thread.
        from services.runtime.ai import run_recap

        run_recap.schedule(message.run_id, str(state["conversation_id"]), tenant_id=tenant_id)
    return {"reply": message.text, "verdict": "abstained" if message.held else "answered",
            "tier": kb_run_message.TIER, "intent": message.kind, "turn_id": turn_id,
            "conversation_id": state["conversation_id"], "message_id": message_id,
            "cards": viewer_cards(message.cards, principal, store=store)}


def _catch_up(store: Any, run_id: str) -> None:
    """The run ended while its follow card was composed (#2997): its hook found no row yet
    and will not fire again, so the card is brought up to date here."""
    from services.runtime.ai import kb_run_message
    from services.runtime.ai.chat_card_schema import TERMINAL_RUN_PHASES

    try:
        if str((store.get_run(run_id) or {}).get("status") or "") in TERMINAL_RUN_PHASES:
            kb_run_message.post_result(run_id, store=store, schedule_recap=True)
    except Exception:  # noqa: BLE001 — the follow card is written; best effort, logged
        logger.warning("kb chat follow: run %s result not written", run_id, exc_info=True)


async def _relay_chain(prepared: Mapping[str, Any], *, tenant_id: str,
                       principal: Principal) -> AsyncIterator[dict[str, Any]]:
    """The started run's relay, then its hand-off children's while time is left: one window
    for the whole chain, not one per run. Ends on the run the chain now points at."""
    from services.runtime.ai import chat_stream
    from services.runtime.ai.chat_run_followup import recheck_of_run
    from services.runtime.ai.chat_run_chain import chain_from_store, definition_of

    from ._kb_chat_viewer import asker_may_decide
    from .routes_chat_gateway import _pending_approval

    store, root_id = prepared["store"], str(prepared["run_id"])
    loop = asyncio.get_running_loop()
    deadline = loop.time() + chat_stream.RELAY_MAX_SECONDS
    run_id, workflow_id = root_id, str(prepared["workflow_id"])
    steps_total = int(prepared.get("steps_total") or 0)
    followed: set[str] = set()
    while True:
        followed.add(run_id)
        watched = run_id
        async for card in chat_stream.relay_run_status(
                run_id=watched, workflow_id=workflow_id, steps_total=steps_total,
                read_run=lambda: store.get_run(watched),
                read_steps=lambda: store.list_steps(watched),
                read_approval=lambda: _pending_approval(store, watched, principal),
                read_recheck=lambda run: recheck_of_run(store, run),
                max_seconds=deadline - loop.time()):
            yield card
        if loop.time() >= deadline:
            return

        def _next() -> tuple[Mapping[str, Any], int, bool]:
            chain = chain_from_store(store, store.get_run(root_id) or {},
                                     may_decide=asker_may_decide(store, principal))
            target = chain.effective
            borrowed = str(target.get("run_id") or "") in chain.borrowed
            if borrowed or str(target.get("run_id") or "") in followed:
                return target, 0, borrowed
            return target, len((definition_of(store, target) or {}).get("steps") or ()), False

        target, steps_total, borrowed = await asyncio.to_thread(_next)
        if borrowed:  # #2372: another person's run — no progress cards; the message shows its
            return    # pending card, re-gated by ``message_for`` (never relayed, never polled)
        run_id, workflow_id = str(target.get("run_id") or ""), str(target.get("workflow_id") or "")
        if not run_id or run_id in followed:
            return


async def follow_stream(prepared: Mapping[str, Any], *, principal: Principal,
                        tenant_id: str, turn_id: str,
                        conversation_id: str | None) -> AsyncIterator[str]:
    """Relay the started run, then write + send its message (module docstring)."""
    run_id = str(prepared["run_id"])
    state: dict[str, Any] = {"conversation_id": conversation_id}
    approval: dict[str, Any] | None = None
    record = {"principal": principal, "tenant_id": tenant_id, "turn_id": turn_id}
    try:
        async for card in _relay_chain(prepared, tenant_id=tenant_id, principal=principal):
            if card.get("card") == "approval":
                approval = card  # shown in the final message, after the guard
                continue
            yield _sse_frame("card", _without_reason(card))
        reply = await asyncio.to_thread(tool_reply_now, prepared)  # R-7: the tool's answer
        data = await asyncio.to_thread(_record, prepared, state, reply=reply,
                                       approval=approval, **record)
        yield _sse_frame("done", done_payload(data))
    except Exception:  # noqa: BLE001 — terminal: never a torn stream
        logger.exception("kb chat follow failed (run=%s)", run_id)
        yield _sse_frame("error", dict(_STREAM_ERROR))
    finally:
        if not state.get("message_id"):  # client left / failed before the message
            with anyio.CancelScope(shield=True):
                try:
                    await asyncio.to_thread(_record, prepared, state, reply=None,
                                            approval=None, **record)
                except Exception:  # noqa: BLE001 — best effort; logged, never raised
                    logger.warning("kb chat follow: run %s message not written", run_id,
                                   exc_info=True)


async def answer_stream(reply: str, *, turn_id: str, conversation_id: str | None,
                        cards: list[dict[str, Any]] | None = None) -> AsyncIterator[str]:
    """A follow request that started nothing (cancel, R-15 hold): one ``done`` frame."""
    yield _sse_frame("done", done_payload({
        "reply": reply, "verdict": "abstained" if cards else "answered", "tier": "intent",
        "intent": None, "turn_id": turn_id, "conversation_id": conversation_id,
        "message_id": None, "cards": list(cards or ())}))


# ── recheck:<run_id> (R-8) ───────────────────────────────────────────────────

def _refuse(code: str, detail: str, reason: str) -> Exception:
    return workflow_problem(code, detail=detail, detail_en=reason, scope="kb_chat",
                            phase="chat", extensions={"reason": reason})


def recheck_turn(source_run_id: str, key: str) -> str:
    """The turn a recheck parks under — the SAME key ⇒ the same turn ⇒ a replay."""
    digest = hashlib.sha256(f"{source_run_id}\x00{key}".encode()).hexdigest()[:16]
    return f"rck_{digest}"


def prepare_recheck(principal: Principal, tenant_id: str, source_run_id: str,
                    key: str) -> dict[str, Any]:
    """The person's OWN ended run ⇒ the same request parked + consumed through the
    canonical confirm door (``routes_chat_gateway._prepare_confirm``: ``runs.trigger``,
    one consume, ``Idempotency-Key`` replay). SYNC (DB only); refusals are problems.

    "Same request" is proved, not assumed: ``chat_confirm.rebuild_plan`` recomputes the
    hash over ``workflow:<id>`` + the run's own inputs and compares it with the
    ``plan_hash`` the run was started with — any difference refuses (409)."""
    from services.runtime.ai import chat_confirm
    from services.runtime.ai.chat_card_schema import TERMINAL_RUN_PHASES
    from services.runtime.ai.chat_run_followup import request_params

    from ._kb_db import kb_connection
    from .routes_chat_gateway import ConfirmMessage, _prepare_confirm
    from .routes_runs import _get_store

    store = _get_store()
    run = store.get_run(source_run_id)
    if not run or str(run.get("tenant_id") or "") != tenant_id \
            or str(run.get("initiator") or "") != principal.username:
        raise _refuse("RUN_NOT_FOUND", "Em không tìm thấy lượt chạy này của anh chị.",
                      "recheck_run_not_found")
    if str(run.get("status") or "") not in TERMINAL_RUN_PHASES:
        raise _refuse("RESOURCE_CONFLICT", "Yêu cầu trước vẫn đang chạy hoặc chờ duyệt. "
                      "Có kết quả em sẽ báo ngay trong hội thoại này, rồi anh chị kiểm "
                      "lại giúp em nhé.", "recheck_run_active")
    inputs = dict(run.get("inputs_json") or {})
    turn_id = recheck_turn(source_run_id, key)
    try:
        plan = chat_confirm.rebuild_plan(
            {"kind": "run_workflow", "target": f"workflow:{run.get('workflow_id')}",
             "params": request_params(inputs), "plan_hash": inputs.get("plan_hash")},
            turn_id=turn_id)
    except chat_confirm.ConfirmationError as exc:
        raise _refuse("RESOURCE_CONFLICT", "Em không dựng lại được đúng yêu cầu cũ — "
                      "anh chị gửi lại yêu cầu giúp em nhé.", "recheck_request_changed"
                      ) from exc
    with kb_connection() as conn:
        replay = chat_confirm.find_replay(
            conn, tenant_id=tenant_id, turn_id=turn_id, plan_hash=plan.plan_hash,
            principal_sub=principal.username, idempotency_key=key)
        if replay is None:
            chat_confirm.create_confirmation(
                conn, tenant_id=tenant_id, plan=plan, principal_sub=principal.username,
                title="Kiểm lại yêu cầu", workflow_id=str(run.get("workflow_id") or ""),
                worker_id=str(inputs.get("worker_id") or "") or None)
    message = ConfirmMessage(kind="confirm", of_turn=turn_id, plan_hash=plan.plan_hash,
                             decision="approve")
    return {**dict(_prepare_confirm(principal, tenant_id, message, key)), "turn_id": turn_id}


__all__ = ["answer_stream", "follow_stream", "prepare_recheck", "recheck_turn"]
