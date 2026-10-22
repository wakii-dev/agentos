"""The turn's transcript, read once, and the model's redacted view of it.

Split out of ``kb_answer_stages`` (500-LOC budget, kb-v2-port T-11) with no behaviour
change; ``kb_answer_stages`` re-exports every name, so callers and tests keep using
``kb_answer_stages.history_rows`` / ``model_history`` / ``prior_assistant_replies``.
"""
from __future__ import annotations

from typing import Any

from . import kb_answer_store as store
from .injection_defense import sanitize_input
from .kb_answer_frames import KbTurn


#: Where :func:`history_rows` memoizes the turn's transcript rows. A private
#: attribute on the turn instance (``KbTurn`` is a plain dataclass, so this is a
#: normal attribute) rather than a declared field, because the field belongs on
#: ``KbTurn`` in :mod:`kb_answer_frames` — out of this change's file scope, logged
#: as tech debt. The lifetime is exactly the turn's, so nothing leaks.
_HISTORY_ATTR = "_kb_history_rows"


def history_rows(turn: KbTurn) -> list[dict[str, Any]]:
    """The turn's transcript — read ONCE per turn, at :data:`store.FRAME_LOOKBACK`.

    Several stages need the thread (the rewrite, the model prompt, and the
    persona's frame policy). They all go through here so one turn costs ONE
    ``kb_message`` read instead of one per consumer. Safe to memoize: the rows
    cannot change during a turn — the user row is written (and committed) by
    ``run_kb_turn`` before the cascade starts, and the assistant row is written at
    ``emit_done``, i.e. after every consumer has read it.

    WIDTH: the CONVERSATION's rows, not the model's last-6 window. The frame policy
    asks a conversation-wide question ("has Tím greeted in this thread yet?"), and
    the narrow window answered it wrong from the 4th turn on — the greeting had
    scrolled out, so the policy concluded "first answer" and greeted again
    (kb-dialog-quality G1). The model's window is derived from these same rows by
    :func:`_model_window`, so widening the read added no query and changed nothing
    about what the model sees.
    """
    rows = getattr(turn, _HISTORY_ATTR, None)
    if rows is None:
        rows = store.list_messages(
            turn.conn, turn.tenant_id, turn.conversation_id,
            limit=store.FRAME_LOOKBACK, newest=True)
        setattr(turn, _HISTORY_ATTR, rows)
    return rows


def _model_window(turn: KbTurn) -> list[dict[str, str]]:
    """The model's bounded window ``[{role, content}]``, trimmed from the rows
    :func:`history_rows` already holds — :func:`store.trim_history_window`, the
    SAME three steps ``store.history_for_model`` applies, so what the model sees is
    unchanged. The last row is this turn's own question."""
    return store.trim_history_window(history_rows(turn))


def prior_assistant_replies(turn: KbTurn) -> list[str]:
    """What Tím already SAID in this conversation (oldest → newest), raw text.

    Feeds the persona's frame policy (:func:`kb_persona.frame_for`, G1): an opener
    only on the thread's first answered reply, and never a closer this thread has
    already used. Read from the FULL :func:`history_rows` lookback rather than the
    model window, so a thread is greeted once however long it runs.

    Raw (not redacted) on purpose — these strings never leave the process; they are
    only matched against the closed frame list, and a redaction sentinel in the
    middle of a body would not change that match.
    """
    return [
        str(row.get("content") or "")
        for row in history_rows(turn)
        if row.get("role") == "assistant"
    ]


def model_history(turn: KbTurn) -> list[dict[str, str]]:
    """Prior turns as the MODEL may see them: injection-sanitised + redacted.

    R-08 / ADR-0050 §6 require the question **and the history** to be redacted
    before any LLM call — the stored transcript keeps the employee's own raw words,
    but a name or phone number they typed two turns ago must not travel to the
    provider either. Redaction uses THIS turn's shared ``TurnRedaction`` map, so
    ``stream_unredact`` can still restore a sentinel the model echoes back.

    The last row is the question of this very turn (persisted before streaming);
    it is dropped here because it rides in the per-turn envelope instead.
    """
    rows = _model_window(turn)
    out: list[dict[str, str]] = []
    for row in rows[:-1]:
        text = str(row.get("content") or "")
        if row.get("role") == "user":
            text, events = sanitize_input(text)
            turn.security_events.extend(events)
        clean = turn.red.redact_text(text).strip()
        if clean:
            out.append({"role": str(row.get("role") or "user"), "content": clean})
    # Messages API requires the first history row to be a user turn.
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out
