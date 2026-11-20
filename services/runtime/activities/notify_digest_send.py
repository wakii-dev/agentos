"""Per-message ledger transactions of the ``notify_send`` digest (spec
hr-07b-econtract-signing-reminder R-6, AD-10; review I-1).

One digest message touches two ledgers: its ``notify_sends`` row (per run, Temporal
retry) and, with ``once_key``, the ``notify_once`` rows of every row it lists (across
runs). Each phase is ONE transaction over both, so a DB fault part-way can never leave
a ``sending`` row behind (``sending`` ⇒ "maybe told" ⇒ never sent again — a silent
never-sent):

* :func:`claim_message` — ``notify_sends`` claim + ``notify_once.claim_many`` of all the
  message's keys, all-or-nothing. A fault or a key held by another run rolls the whole
  transaction back (the ``notify_sends`` row too).
* :func:`settle_message` — the outcome written to both ledgers in one commit.
* :func:`record_not_sendable` — the once keys of a message that will not be sent (too
  long) recorded ``failed`` in one commit (a later run may retry them).

The ledger helpers (``notify_send._claim`` / ``_settle``, ``notify_once.*``) are reused
unchanged: they run on :class:`_OneTx`, a store view whose ``_conn()`` hands them the one
open connection of the caller (commit on clean exit / rollback on error stay with
``store._conn()``).
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

#: ``claim_message`` result sources.
HELD_BY_LEDGER, HELD_BY_ONCE = "ledger", "once"


class _OneTx:
    """A store view bound to ONE open connection: ``_conn()`` yields it without
    committing, so every helper called with this view joins the same transaction."""

    def __init__(self, store: Any, con: Any) -> None:
        self._store, self._con = store, con

    @contextmanager
    def _conn(self) -> Iterator[Any]:
        yield self._con

    def _exec(self, con: Any, sql: str, params: tuple = ()) -> Any:
        return self._store._exec(con, sql, params)

    def _fetchone(self, con: Any, sql: str, params: tuple = ()) -> Any:
        return self._store._fetchone(con, sql, params)

    def _fetchall(self, con: Any, sql: str, params: tuple = ()) -> list[Any]:
        return self._store._fetchall(con, sql, params)


def claim_message(store: Any, *, run_id: str, lkey: str, tenant_id: str, channel: str,
                  workflow_id: str, once_keys: list[str],
                  step_id: str) -> tuple[str, str] | None:
    """Claim one message in ONE transaction. ``None`` = claimed, send it. Otherwise
    ``(source, previous)``: ``("ledger", "sent"|"sending")`` — this run's
    ``notify_sends`` row already holds it; ``("once", "sent"|"sending")`` — another run
    holds one of its keys (``sending`` when any held key is ``sending``). In both cases
    nothing was written (a held once key rolls the ``notify_sends`` claim back too)."""
    from . import notify_once as no
    from . import notify_send as ns

    try:
        with store._conn() as con:
            tx = _OneTx(store, con)
            previous = ns._claim(tx, run_id=run_id, step_id=lkey, tenant_id=tenant_id,
                                 channel=channel)
            if previous in no.DONE:
                return HELD_BY_LEDGER, str(previous)
            no.claim_many(tx, tenant_id=tenant_id, workflow_id=workflow_id,
                          once_keys=once_keys, run_id=run_id, step_id=step_id)
    except no.OnceKeyHeld as held:
        worst = "sending" if "sending" in held.statuses.values() else "sent"
        return HELD_BY_ONCE, worst
    return None


def settle_message(store: Any, *, run_id: str, lkey: str, tenant_id: str,
                   workflow_id: str, once_keys: list[str], status: str,
                   message_id: str | None, error: str | None) -> None:
    """The message outcome in both ledgers, one commit."""
    from . import notify_once as no
    from . import notify_send as ns

    with store._conn() as con:
        tx = _OneTx(store, con)
        ns._settle(tx, run_id=run_id, step_id=lkey, status=status, count=1,
                   message_id=message_id, error=error)
        no.settle_many(tx, tenant_id=tenant_id, workflow_id=workflow_id,
                       once_keys=once_keys, status=status, message_id=message_id,
                       error=error)


def record_not_sendable(store: Any, *, tenant_id: str, workflow_id: str,
                        once_keys: list[str], run_id: str, step_id: str,
                        error: str) -> None:
    """The once keys of a message that is not sent (e.g. too long) ⇒ ``failed``, one
    commit; ``sent`` / ``sending`` rows untouched (``notify_once.record_failed``)."""
    from . import notify_once as no

    if not once_keys:
        return
    with store._conn() as con:
        tx = _OneTx(store, con)
        for key in once_keys:
            no.record_failed(tx, tenant_id=tenant_id, workflow_id=workflow_id,
                             once_key=key, run_id=run_id, step_id=step_id, error=error)


__all__ = ["HELD_BY_LEDGER", "HELD_BY_ONCE", "claim_message", "record_not_sendable",
           "settle_message"]
