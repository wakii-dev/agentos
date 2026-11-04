"""The run's message in its Portal conversation — written once per (run, kind).

Spec ``docs/specs/access-request-chat-self-service.html`` R-12, OQ-3 (B 2026-10-28:
the Portal notification IS a message in the same conversation; no bell). Harness
components: **Orchestration** (run end → conversation) + **Observability** (counted).

Where it is stored: a normal ASSISTANT ``kb_message`` row of the conversation, written
through the ONE row writer ``kb_answer_store.insert_message`` (so the transcript read
``GET /kb/conversations/{id}`` returns it like any answer):

* ``content`` — the guard-cleared text (``chat_run_followup.compose``);
* ``tier = 'intent'``, ``intent`` = ``run_follow`` | ``run_result``;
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
"""
from __future__ import annotations

import logging
from typing import Any, Mapping

from .chat_card_schema import TERMINAL_RUN_PHASES
from .chat_run_followup import CHAT_RUN_MESSAGE, KIND_RESULT, KINDS, RunMessage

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
    return {"run_id": message.run_id, "kind": message.kind, "phase": message.phase,
            "cards": [dict(c) for c in message.cards]}


def conversation_of(conn: Any, *, tenant_id: str, run_id: str) -> str | None:
    """The conversation a chat-started run reports into, or ``None``."""
    with conn.cursor() as cur:
        cur.execute(_LINK_SQL, (tenant_id, list(KINDS), str(run_id)))
        row = cur.fetchone()
    return str(row["conversation_id"]) if row else None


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
                approval_card: Mapping[str, Any] | None = None) -> RunMessage:
    """Compose the message for ``run`` from its own rows (pinned definition, steps)."""
    from ..workflow_versions.runtime_load import definition_for_activity
    from .chat_run_followup import compose
    from .surface_cowork import guard_answer, workflow_context

    run_id = str(run.get("run_id") or "")
    workflow_id = str(run.get("workflow_id") or "")
    tenant_id = str(run.get("tenant_id") or "")
    definition, _source = definition_for_activity(store, workflow_id, run_id=run_id)
    name = str(workflow_context(conn, workflow_id, tenant_id).get("name") or workflow_id)

    def guard(text: str) -> str | None:
        return guard_answer(conn, question=name, answer=text, tenant_id=tenant_id,
                            turn_id=str(turn_id or run_id))

    steps = store.list_steps(run_id)
    return compose(run=run, steps=steps, definition=definition or {},
                   name=name, turn_id=turn_id, tool_reply=tool_reply,
                   approval_card=approval_card, guard=guard,
                   result_card=_result_card(store, run, definition=definition, steps=steps))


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
    """Run-end hook: write the ``run_result`` message of a chat-started run (R-12).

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
        conversation_id = conversation_of(conn, tenant_id=tenant_id, run_id=run_id)
        if conversation_id is None:
            return None
        message = message_for(conn, store, run, turn_id=None)
        if message.kind != KIND_RESULT:  # cannot happen for a terminal run
            return None
        message_id, _created = write(conn, tenant_id=tenant_id,
                                     conversation_id=conversation_id, message=message)
    return message_id


def run_end_hook(run_id: str) -> None:
    """Thread body of the worker's run-end hook: :func:`post_result`, never raising —
    the run's status is already written; a miss is logged and counted, not retried."""
    try:
        post_result(run_id)
    except Exception:  # noqa: BLE001 — best-effort hook; the run row stays the truth
        CHAT_RUN_MESSAGE.labels(kind=KIND_RESULT, outcome="error").inc()
        logger.warning("chat result hook failed (run=%s)", run_id, exc_info=True)


__all__ = ["RESULT_STATUSES", "TIER", "conversation_of", "envelope", "message_for",
           "post_result", "run_end_hook", "write"]
