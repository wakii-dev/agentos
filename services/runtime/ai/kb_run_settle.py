"""What a run's card still has to say after other runs moved on (#2997).

Two small writes beside :mod:`kb_run_message`'s one-card-per-run writer:

* :func:`settle_ancestors` — a card written while its run was still going (``run_follow``) is
  never rewritten, so the declared reason of a part the run did not do would be lost once the
  tab stopped relaying. When a later card of the chain is written, every ENDED run of that chain
  gets its sentence: on its own card, or — it never had one — as «name»: … on the earliest card
  that speaks for it. Marked by run id in ``next_step.settled``, so it is said once;
  :func:`carried_lines` keeps it when the card is taken over by its result.
* :func:`name_conversation` — a conversation the route named after the pasted request is named
  after the work once its first card is written.

Same rules as the card itself: the text passes the output guard, a held (refused) card is never
amended, and only this person's chain is read (a borrowed run, #2372, is not).
"""
from __future__ import annotations

import json
import logging
from typing import Any, Mapping

from .chat_run_followup import CHAT_RUN_MESSAGE, KIND_FOLLOW, KIND_RESULT, NOTICE_LINE, RunMessage
from .kb_answer_store import TITLE_CHARS

logger = logging.getLogger("agentos.runtime.ai.kb_run_settle")

HELD_VERDICT = "abstained"
_NOTICE_START = NOTICE_LINE.split("{")[0]
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))"
_CARDS_SQL = (
    "SELECT id, content, verdict, intent, next_step FROM kb_message WHERE tenant_id = %s "
    "AND conversation_id = %s AND intent = ANY(%s) ORDER BY created_at")
#: Compare-and-set on the text read: a writer in between wins and the amend is retried.
_AMEND_SQL = (
    "UPDATE kb_message SET content = %s, next_step = %s "
    "WHERE id = %s AND tenant_id = %s AND content = %s")
_USER_ROWS_SQL = (
    "SELECT content FROM kb_message WHERE tenant_id = %s AND conversation_id = %s "
    "AND role = %s LIMIT 2")
_RETITLE_SQL = "UPDATE kb_conversation SET title = %s WHERE id = %s AND tenant_id = %s AND title = %s"


def _step(row: Mapping[str, Any]) -> dict[str, Any]:
    value = row.get("next_step")
    return dict(value) if isinstance(value, Mapping) else json.loads(value or "{}")


def _after_headline(text: str, *lines: str) -> str:
    """``lines`` under the headline, after the card's own notice when it has one there."""
    head, *rest = text.split("\n")
    own = 1 if rest and rest[0].startswith(_NOTICE_START) else 0
    return "\n".join([head, *rest[:own], *lines, *rest[own:]])


def carried_lines(old_step: Any, message: RunMessage) -> tuple[str, dict[str, str]]:
    """``(text, settled)`` of the result that takes a follow card over: what the card said
    about OTHER runs stays (this run's own reason is in the result's headline). A held result
    carries nothing — the refusal stands alone."""
    settled = _step({"next_step": old_step}).get("settled") or {}
    if message.held or not settled:
        return message.text, {}
    lines = [line for run_id, line in settled.items()
             if line and run_id != message.run_id and line not in message.text]
    return _after_headline(message.text, *lines), dict(settled)


def name_conversation(conn: Any, *, tenant_id: str, conversation_id: str, title: str) -> None:
    """Retitle a conversation still named after its one and only request (the route titles a
    new chat with what was typed — often a pasted link). Never touches any other title."""
    with conn.cursor() as cur:
        cur.execute(_USER_ROWS_SQL, (tenant_id, conversation_id, "user"))
        asked = cur.fetchall()
        if len(asked) == 1:
            cur.execute(_RETITLE_SQL, (title[:TITLE_CHARS], conversation_id, tenant_id,
                                       str(asked[0]["content"] or "")[:TITLE_CHARS]))
    conn.commit()


def _chain_of(store: Any, message: RunMessage, tenant_id: str) -> list[Mapping[str, Any]]:
    """The other runs of this card's own chain: those it speaks for whose hand-off parent it
    also speaks for (a borrowed run's parent is not), and the runs that led to it."""
    from .chat_run_chain import HANDOFF_INITIATOR, MAX_DEPTH

    listed = list(message.chain_run_ids)
    runs: dict[str, Mapping[str, Any]] = {}

    def read(run_id: str) -> Mapping[str, Any] | None:
        run = store.get_run(run_id) if run_id else None
        return run if run and str(run.get("tenant_id") or "") == tenant_id else None

    cursor = read(message.run_id)
    for _ in range(MAX_DEPTH):
        if not cursor or str(cursor.get("initiator") or "") != HANDOFF_INITIATOR:
            break
        cursor = read(str(cursor.get("parent_run_id") or ""))
        if cursor:
            runs[str(cursor["run_id"])] = cursor
    for index, run_id in enumerate(listed):
        run = read(run_id)
        if run and (index == 0 or str(run.get("parent_run_id") or "") in listed):
            runs[run_id] = run
    runs.pop(message.run_id, None)
    return list(runs.values())


def _reason(run: Mapping[str, Any]) -> str | None:
    """The sentence an ended run owes the chat; ``None`` when it owes none, ``""`` when it
    owes one that cannot be shown."""
    from .chat_run_chain import public_reason, safe_failure_reason

    status = str(run.get("status") or "")
    if status == "degraded":
        return public_reason(run.get("error"))
    return safe_failure_reason(run) if status == "failed" else None


def _cards(conn: Any, tenant_id: str, conversation_id: str) -> list[tuple[Any, dict]]:
    with conn.cursor() as cur:
        cur.execute(_CARDS_SQL, (tenant_id, conversation_id, [KIND_FOLLOW, KIND_RESULT]))
        return [(row, _step(row)) for row in cur.fetchall()]


def _amend(conn: Any, row: Mapping[str, Any], step: dict, content: str,
           settled: dict[str, str], *, run_id: str, tenant_id: str,
           conversation_id: str) -> bool:
    """Write ``content`` + ``settled`` onto the card ``row``. It holds the card writers' own
    locks — the card's and that of ``run_id``, the run the sentence is about (sorted, so two
    amends cannot deadlock) — and reads again under them. ``False`` ⇒ somebody wrote in
    between: the card changed, or the sentence is now said by another card."""
    old = str(row["content"] or "")
    with conn.cursor() as cur:
        for key in sorted({str(step.get("run_id") or ""), run_id}):
            cur.execute(_LOCK_SQL, (f"kb_run_message:{key}",))
    rows = _cards(conn, tenant_id, conversation_id)
    now = next((p for p in rows if p[0]["id"] == row["id"]), None)
    elsewhere = bool(settled.get(run_id)) and any(
        str(other.get("run_id") or "") == run_id or (other.get("settled") or {}).get(run_id)
        for card, other in rows if card["id"] != row["id"])
    written = 0
    unchanged = now is not None and str(now[0]["content"] or "") == old and now[1] == step
    if unchanged and not elsewhere:
        with conn.cursor() as cur:
            cur.execute(_AMEND_SQL, (
                content, json.dumps({**step, "settled": settled}, ensure_ascii=False, default=str),
                row["id"], tenant_id, old))
            written = cur.rowcount
    conn.commit()
    return bool(written)


def _own_line(old: str, line: str) -> str:
    """``old`` saying ``line`` on its own card: it takes the place of the notice written while
    the run was still going (parked: «gửi», fewer reasons), else goes under the headline."""
    notice = next((x for x in old.split("\n") if x.startswith(_NOTICE_START)), None)
    return old.replace(notice, line, 1) if notice else _after_headline(old, line)


def _settle(conn: Any, run: Mapping[str, Any], reason: str, *, tenant_id: str,
            conversation_id: str) -> None:
    from .chat_cards import display_title
    from .surface_cowork import guard_answer, workflow_context

    run_id = str(run.get("run_id") or "")
    for _attempt in range(2):
        rows = _cards(conn, tenant_id, conversation_id)
        if any(run_id in (step.get("settled") or {}) for _row, step in rows):
            return
        own = next((p for p in rows if str(p[1].get("run_id") or "") == run_id), None)
        found = own or next((p for p in rows if run_id in (p[1].get("chain_run_ids") or ())
                             and p[0]["verdict"] != HELD_VERDICT), None)
        if found is None:
            return
        row, step = found
        if own and (row["intent"] != KIND_FOLLOW or row["verdict"] == HELD_VERDICT):
            return  # its result says the reason itself; a refusal stays alone
        old = str(row["content"] or "")
        context = workflow_context(conn, str(run.get("workflow_id") or ""), tenant_id)
        raw = str(run.get("workflow_name") or context.get("name") or run.get("workflow_id") or "")
        line = NOTICE_LINE.format("làm") + reason
        if not own:
            line = f"«{display_title(raw, context.get('domain'))}»: {line}"
        content = old
        if line not in old.split("\n"):
            content = _own_line(old, line) if own else _after_headline(old, line)
            conn.commit()  # the guard may call a model: no transaction held meanwhile
            if guard_answer(conn, question=raw, answer=content, tenant_id=tenant_id,
                            turn_id=run_id) is not None:
                CHAT_RUN_MESSAGE.labels(kind=row["intent"], outcome="amend_held").inc()
                return
        settled = {**(step.get("settled") or {}), run_id: line}
        if _amend(conn, row, step, content, settled, run_id=run_id, tenant_id=tenant_id,
                  conversation_id=conversation_id):
            CHAT_RUN_MESSAGE.labels(kind=row["intent"], outcome="amended").inc()
            return
    CHAT_RUN_MESSAGE.labels(kind=row["intent"], outcome="amend_conflict").inc()


def _withdraw(conn: Any, message: RunMessage, *, tenant_id: str, conversation_id: str) -> None:
    """The run got a card of its own that says its reason (its hook came late): the sentence
    put on another run's card for it is taken back, so it is still said once."""
    run_id = message.run_id
    for _attempt in range(3):
        lost = False
        for row, step in _cards(conn, tenant_id, conversation_id):
            settled = step.get("settled") or {}
            line = settled.get(run_id)
            if not line or str(step.get("run_id") or "") == run_id:
                continue
            if line.partition(NOTICE_LINE.format("làm"))[2] not in message.text:
                continue
            content = "\n".join(x for x in str(row["content"] or "").split("\n") if x != line)
            lost = not _amend(conn, row, step, content, {**settled, run_id: ""}, run_id=run_id,
                              tenant_id=tenant_id, conversation_id=conversation_id) or lost
        if not lost:
            return
    CHAT_RUN_MESSAGE.labels(kind=message.kind, outcome="withdraw_conflict").inc()


def settle_ancestors(conn: Any, store: Any, *, tenant_id: str, conversation_id: str,
                     message: RunMessage) -> None:
    """After ``message`` was written: every ended run of its chain gets its reason said once.
    Idempotent. Never raises — the card just written is already the truth."""
    try:
        if message.kind == KIND_RESULT and not message.held:
            _withdraw(conn, message, tenant_id=tenant_id, conversation_id=conversation_id)
        for run in _chain_of(store, message, tenant_id):
            reason = _reason(run)
            if reason:
                _settle(conn, run, reason, tenant_id=tenant_id, conversation_id=conversation_id)
            elif reason == "":
                CHAT_RUN_MESSAGE.labels(kind=message.kind, outcome="no_reason").inc()
    except Exception:  # noqa: BLE001 — best effort; counted and logged
        CHAT_RUN_MESSAGE.labels(kind=message.kind, outcome="error").inc()
        logger.warning("chat card amend failed (run=%s)", message.run_id, exc_info=True)


__all__ = ["carried_lines", "name_conversation", "settle_ancestors"]
