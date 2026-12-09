"""The run's message in its Portal conversation — written once per (run, kind).

Spec ``docs/specs/access-request-chat-self-service.html`` R-12, OQ-3 (B 2026-10-28:
the Portal notification IS a message in the same conversation; no bell). Harness
components: **Orchestration** (run end → conversation) + **Observability** (counted).

Where it is stored: a normal ASSISTANT ``kb_message`` row of the conversation, written
through the ONE row writer ``kb_answer_store.insert_message`` (so the transcript read
``GET /kb/conversations/{id}`` returns it like any answer):

* ``content`` — the guard-cleared text (``chat_run_followup.compose``);
* ``tier = 'intent'``, ``intent`` = ``run_follow`` | ``run_result`` | ``run_recap`` (the
  model-written summary, :mod:`run_recap`, spec kb-chat-run-recap);
* ``next_step`` — ``{"run_id", "kind", "phase", "cards": [...]}``: the validated
  ``chat_card`` items the live turn showed (final ``run_status`` card, recheck chip).
  ``next_step`` is the assistant row's JSONB "đi đâu tiếp" column, ``None`` for every
  KB answer in v3 (``kb_intent_guards.leave_next_step``), so no reader is confused;
  a dedicated column + index is ledgered (needs a migration — handoff).

This module is the second door onto ``kb_message`` for run-linked rows only, the same
way ``kb_conversation_page`` holds the transcript SELECTs: ``kb_answer_store`` sits at
its 500-LOC budget.

**Idempotent per (run, kind)** — "the signal repeats" (a Temporal activity retry, the
relay and the run-end hook racing): a transaction-scoped advisory lock on
``kb_run_message:<run>:<kind>`` serialises writers, and the existence check runs under
it, so a second caller gets the first row back instead of a duplicate.

**The link run → conversation** is the run's own ``run_follow`` / ``run_result`` row:
the relay writes one when its window closes, so the run-end hook (``worker.py``) finds
the conversation the person confirmed in. A run started outside the chat has no row,
and the hook does nothing.

**A hand-off** (spec chat-inline-approval R-1/R-5): the message is about the EFFECTIVE run
of the chain (``chat_run_chain``), so ``next_step.run_id`` is that run and the idempotency
key above follows it. Its own run-end hook then finds the conversation, whether by its own
row or by an ancestor's (:func:`_linked_conversation`). ``next_step.chain_run_ids`` (only
when a hand-off is involved) lists every run the message speaks for, which is how a client
stops waiting on the parent. A run with no hand-off gets the same row as before.
"""
from __future__ import annotations

import dataclasses
import logging
from typing import Any, Callable, Mapping

from .chat_card_schema import TERMINAL_RUN_PHASES
from .chat_run_followup import CHAT_RUN_MESSAGE, KIND_RECAP, KIND_RESULT, KINDS, RunMessage

logger = logging.getLogger("agentos.runtime.ai.kb_run_message")

#: ``kb_message.tier`` of a run message (the ``done.tier`` of a gateway turn).
TIER = "intent"
#: Run statuses whose write fires :func:`run_end_hook` (``worker.py``): every END, so a
#: failed / cancelled run is reported too — a person told "em sẽ báo" is never left
#: waiting on silence.
RESULT_STATUSES: frozenset[str] = TERMINAL_RUN_PHASES
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))"
_FIND_SQL = (
    "SELECT id FROM kb_message WHERE tenant_id = %s AND conversation_id = %s "
    "AND role = 'assistant' AND intent = %s AND next_step ->> 'run_id' = %s "
    "ORDER BY created_at LIMIT 1")
#: Unindexed JSONB probe (ledgered): bounded to the run's lifetime by created_at.
_LINK_SQL = (
    "SELECT conversation_id FROM kb_message WHERE tenant_id = %s AND role = 'assistant' "
    "AND intent = ANY(%s) AND next_step ->> 'run_id' = %s "
    "ORDER BY created_at LIMIT 1")


def envelope(message: RunMessage) -> dict[str, Any]:
    """The ``next_step`` JSONB of a run message — the live turn's own cards."""
    out = {"run_id": message.run_id, "kind": message.kind, "phase": message.phase,
           "cards": [dict(c) for c in message.cards]}
    if message.chain_run_ids:
        out["chain_run_ids"] = list(message.chain_run_ids)
    if message.recap_expected:  # only when true: every other envelope is unchanged
        out["recap_expected"] = True
    return out


def conversation_of(conn: Any, *, tenant_id: str, run_id: str) -> str | None:
    """The conversation a chat-started run reports into, or ``None``."""
    with conn.cursor() as cur:
        cur.execute(_LINK_SQL, (tenant_id, list(KINDS), str(run_id)))
        row = cur.fetchone()
    return str(row["conversation_id"]) if row else None


def _linked_conversation(conn: Any, store: Any, run: Mapping[str, Any], *,
                         tenant_id: str) -> str | None:
    """:func:`conversation_of` for ``run``, else for the runs that handed work to it: a child
    can end before anything was written under its own id. Same tenant, bounded like the
    chain. A run with no parent costs exactly the one probe it always did."""
    from .chat_run_chain import MAX_DEPTH

    cursor: Mapping[str, Any] | None = run
    for _ in range(MAX_DEPTH + 1):
        if not cursor or str(cursor.get("tenant_id") or "") != tenant_id:
            return None
        found = conversation_of(conn, tenant_id=tenant_id, run_id=str(cursor.get("run_id") or ""))
        if found:
            return found
        parent = str(cursor.get("parent_run_id") or "")
        cursor = store.get_run(parent) if parent else None
    return None


def find(conn: Any, *, tenant_id: str, conversation_id: str, run_id: str,
         kind: str) -> str | None:
    """The id of the (run, kind) row already in the conversation, else ``None`` (no lock:
    a read-only probe; :func:`write` stays the one idempotent writer)."""
    with conn.cursor() as cur:
        cur.execute(_FIND_SQL, (tenant_id, conversation_id, kind, str(run_id)))
        row = cur.fetchone()
    return str(row["id"]) if row else None


def write(conn: Any, *, tenant_id: str, conversation_id: str,
          message: RunMessage) -> tuple[str, bool]:
    """``(message_id, created)`` — the row for (run, kind), written at most once.

    Commits (``insert_message`` commits; the lock is released with it)."""
    from . import kb_answer_store as store

    if message.kind not in KINDS:
        raise ValueError(f"unknown run message kind {message.kind!r}")
    with conn.cursor() as cur:
        cur.execute(_LOCK_SQL, (f"kb_run_message:{message.run_id}:{message.kind}",))
        cur.execute(_FIND_SQL, (tenant_id, conversation_id, message.kind, message.run_id))
        row = cur.fetchone()
    if row is not None:
        conn.commit()  # release the lock; nothing to write
        CHAT_RUN_MESSAGE.labels(kind=message.kind, outcome="duplicate").inc()
        return str(row["id"]), False
    message_id = store.insert_message(
        conn, tenant_id, conversation_id, role="assistant", content=message.text,
        verdict="abstained" if message.held else "answered", tier=TIER,
        intent=message.kind, next_step=envelope(message))
    store.touch_conversation(conn, tenant_id, conversation_id)
    CHAT_RUN_MESSAGE.labels(kind=message.kind,
                            outcome="held" if message.held else "written").inc()
    return message_id, True


def message_for(conn: Any, store: Any, run: Mapping[str, Any], *, turn_id: str | None,
                tool_reply: str | None = None,
                approval_card: Mapping[str, Any] | None = None,
                may_decide: Callable[[Mapping[str, Any]], bool] | None = None) -> RunMessage:
    """Compose the message from the rows of ``run``'s EFFECTIVE run (pinned definition,
    steps): ``run`` itself unless it handed work on (``chat_run_chain``). ``approval_card``
    counts only for that run; a parked one without it gets its pending approval read here,
    so the row is right also when the relay never saw the card (hook, client gone)."""
    from ..workflow_versions.runtime_load import definition_for_activity
    from . import chat_cards
    from .chat_run_chain import chain_context, chain_from_store, definition_of, pending_approval
    from .chat_cards import display_title
    from ..approval_ticket import ticket_key_of  # issue_key / ticket_key / ticket.key
    from .chat_run_followup import compose, request_params
    from .surface_cowork import guard_answer, workflow_context

    chain = chain_from_store(store, run, may_decide=may_decide)
    run = chain.effective
    run_id = str(run.get("run_id") or "")
    workflow_id = str(run.get("workflow_id") or "")
    tenant_id = str(run.get("tenant_id") or "")
    definition, _source = definition_for_activity(store, workflow_id, run_id=run_id)
    context = workflow_context(conn, workflow_id, tenant_id)
    raw_name = str(context.get("name") or workflow_id)
    name = display_title(raw_name, context.get("domain"))

    def name_of(item: Mapping[str, Any]) -> str:  # another run of the chain, same rule
        if str(item.get("workflow_id") or "") == workflow_id:
            return name
        other = workflow_context(conn, str(item.get("workflow_id") or ""), tenant_id)
        return display_title(str(item.get("workflow_name") or other.get("name")
                                 or item.get("workflow_id") or ""), other.get("domain"))

    def guard(text: str) -> str | None:
        return guard_answer(conn, question=raw_name, answer=text, tenant_id=tenant_id,
                            turn_id=str(turn_id or run_id))

    steps = store.list_steps(run_id)
    if approval_card is not None and str(approval_card.get("run_id") or "") != run_id:
        approval_card = None
    if approval_card is None and str(run.get("status") or "") == "awaiting_approval":
        row = pending_approval(store, run_id)
        approval_card = chat_cards.approval_from_row(row) if row else None
    earlier = tuple(
        card for card in (_result_card(store, r, definition=definition_of(store, r),
                                       steps=store.list_steps(str(r.get("run_id") or "")))
                          for r in chain.runs if str(r.get("run_id") or "") != run_id
                          and str(r.get("status") or "") in TERMINAL_RUN_PHASES)
        if card)
    message = compose(run=run, steps=steps, definition=definition or {},
                      name=name, turn_id=turn_id, tool_reply=tool_reply,
                      approval_card=approval_card, guard=guard,
                      result_card=None if run_id in chain.borrowed
                      else _result_card(store, run, definition=definition, steps=steps),
                      chain=chain_context(chain, result_cards=earlier, name_of=name_of))
    root = chain.runs[0]
    if root is not run:  # a conversation opened for the request is named after the request
        message = dataclasses.replace(message, title=name_of(root) or message.title)
    ticket = ticket_key_of(request_params(root.get("inputs_json") or root.get("inputs"))) or ""
    if ticket and message.title:  # two workflows may read alike once the code is cut: the ticket tells
        message = dataclasses.replace(message, title=f"{ticket} · {message.title}")
    if message.kind == KIND_RESULT and not message.held:
        from . import run_recap  # spec kb-chat-run-recap R-7: the Portal waits for it

        if run_recap.expected(run, store):
            message = dataclasses.replace(message, recap_expected=True)
    return message


def _result_card(store: Any, run: Mapping[str, Any], *, definition: dict | None,
                 steps: list) -> dict[str, Any] | None:
    """The ``run_result`` card with the run's result tables (spec chat-run-result-tables
    R-1) — ONLY when the pinned definition declares ``result_steps`` (R-8: otherwise the
    message is exactly as before). Best-effort: a card that cannot be built is logged
    and counted, the message still goes."""
    from ..run_result_chat import CHAT_RUN_RESULTS, result_card_for
    from ..run_result_tables import declared_result_steps

    if not declared_result_steps(definition):
        return None
    try:
        return result_card_for(run, store=store, door="kb_chat", definition=definition,
                               steps=steps)
    except Exception:  # noqa: BLE001 — the text message is the truth; the card is extra
        CHAT_RUN_RESULTS.labels(door="kb_chat", outcome="error").inc()
        logger.warning("run result card failed (run=%s)", run.get("run_id"), exc_info=True)
        return None


def post_result(run_id: str, *, store: Any | None = None) -> str | None:
    """Run-end hook: write the message of a chat-started run that ended (R-12): its
    ``run_result``, or the ``run_follow`` of the child it handed work to while that child is
    still going (spec chat-inline-approval R-1).

    Returns the message id, or ``None`` (run unknown / not ended / not started from a
    Portal conversation). Idempotent — the hook fires again on an activity retry."""
    if store is None:
        from ..store import Store
        store = Store()
    run = store.get_run(run_id)
    if not run or str(run.get("status") or "") not in TERMINAL_RUN_PHASES:
        return None
    tenant_id = str(run.get("tenant_id") or "")
    with store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
        conversation_id = _linked_conversation(conn, store, run, tenant_id=tenant_id)
        if conversation_id is None:
            return None
        message = message_for(conn, store, run, turn_id=None)
        message_id, created = write(conn, tenant_id=tenant_id,
                                    conversation_id=conversation_id, message=message)
    if created and message.recap_expected:
        # Only the writer that CREATED the run_result row asks for the recap (the advisory
        # lock in ``write`` makes that exactly one caller); same worker thread, after the
        # result is durable, so a slow model never delays it (spec kb-chat-run-recap R-5).
        from . import run_recap

        run_recap.post(message.run_id, conversation_id, tenant_id=tenant_id, store=store)
    return message_id


def run_end_hook(run_id: str) -> None:
    """Thread body of the worker's run-end hook: :func:`post_result`, never raising —
    the run's status is already written; a miss is logged and counted, not retried."""
    try:
        post_result(run_id)
    except Exception:  # noqa: BLE001 — best-effort hook; the run row stays the truth
        CHAT_RUN_MESSAGE.labels(kind=KIND_RESULT, outcome="error").inc()
        logger.warning("chat result hook failed (run=%s)", run_id, exc_info=True)


__all__ = ["KIND_RECAP", "KIND_RESULT", "RESULT_STATUSES", "TIER", "conversation_of", "envelope",
           "find", "message_for", "post_result", "run_end_hook", "write"]
