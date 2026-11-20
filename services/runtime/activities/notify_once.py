"""``notify_once`` ledger access — "send this business key once per (tenant, workflow)"
for the ``notify_send`` digest (spec hr-07b-econtract-signing-reminder R-6, G-4; table
``services/runtime/migrations/notify_once.py``).

Same claim discipline as the per-run ``notify_sends`` ledger (``notify_send._claim`` /
``_settle``): the keys are claimed in a committed transaction right before the FPT Chat
call (``INSERT … ON CONFLICT DO NOTHING RETURNING``, then ``SELECT … FOR UPDATE``), so
two runs racing for the same key never both send. ``sent`` / ``sending`` ⇒ never sent
again (at-most-once beats a duplicate); ``failed`` / ``skipped`` ⇒ a later run may.

ALL the keys of one message are claimed together (``claim_many``): one multi-row INSERT
+ one status read in ONE transaction, all-or-nothing — when any key is already
``sent`` / ``sending`` it raises :class:`OnceKeyHeld` inside the transaction, which is
rolled back, so no key of that message is left ``sending`` (review I-1). Every helper
uses ``store._conn()``: given ``notify_digest_send``'s one-transaction view it joins the
caller's transaction (claim / settle of the message's ``notify_sends`` row in the same
commit).

Only ``key_hash(once_key)`` (sha256 hex) reaches the table — a key usually carries a
document id. The tenant is stamped like ``notify_sends`` (TD-1207, never ``''``): the
explicit tenant, else the workflow's, else head office; every read / write resolves it
through the same expression, so a blank tenant still finds its own rows.
"""
from __future__ import annotations

import hashlib
from typing import Any

from ..tenant_stamp import inherited_tenant_params, inherited_tenant_sql

#: Statuses that mean "told (or maybe told) — never again".
DONE = ("sent", "sending")
#: Statuses a later claim may take back to ``sending``.
RETRYABLE = ("failed", "skipped")
_TENANT = inherited_tenant_sql("workflows", "id")


class OnceKeyHeld(Exception):
    """Some key of the message is already ``sent`` / ``sending`` (another run told it or
    is telling it): nothing of the message may be sent. ``statuses`` = {key: status}
    of the held keys (never logged — keys may carry document ids)."""

    def __init__(self, statuses: dict[str, str]) -> None:
        super().__init__(f"NOTIFY_ONCE_KEY_HELD: {len(statuses)} key(s) already claimed")
        self.statuses = statuses


def key_hash(once_key: str) -> str:
    """sha256 hex of the rendered once key — the only form ever stored or logged."""
    return hashlib.sha256(once_key.encode("utf-8")).hexdigest()


def _scope(tenant_id: str, workflow_id: str) -> tuple[str, tuple]:
    return (f"tenant_id={_TENANT} AND workflow_id=%s",
            (*inherited_tenant_params(tenant_id, workflow_id), workflow_id))


def claim_many(store: Any, *, tenant_id: str, workflow_id: str, once_keys: list[str],
               run_id: str, step_id: str) -> dict[str, str | None]:
    """Claim every key of ONE message in one transaction. Returns {key: previous}:
    ``None`` = first claim, ``failed`` / ``skipped`` = taken back to ``sending``
    (``attempts + 1``). Any key ``sent`` / ``sending`` ⇒ :class:`OnceKeyHeld` raised
    before the transaction ends ⇒ rolled back, nothing claimed. Keys are inserted /
    locked in hash order (two runs with overlapping keys cannot deadlock)."""
    by_hash = {key_hash(k): k for k in once_keys}
    hashes = sorted(by_hash)
    if not hashes:
        return {}
    where, params = _scope(tenant_id, workflow_id)
    with store._conn() as c:
        cur = c.cursor()
        cur.execute(
            "INSERT INTO notify_once (tenant_id, workflow_id, once_key_hash, run_id, step_id) "
            f"SELECT {_TENANT}, %s, u.h, %s, %s FROM unnest(%s::text[]) AS u(h) ORDER BY u.h "
            "ON CONFLICT (tenant_id, workflow_id, once_key_hash) DO NOTHING "
            "RETURNING once_key_hash",
            (*inherited_tenant_params(tenant_id, workflow_id), workflow_id, run_id, step_id,
             hashes))
        fresh = {str(dict(r)["once_key_hash"]) for r in cur.fetchall()}
        rest = [h for h in hashes if h not in fresh]
        previous: dict[str, str | None] = {by_hash[h]: None for h in fresh}
        if rest:
            cur.execute(f"SELECT once_key_hash, status FROM notify_once WHERE {where} "
                        "AND once_key_hash = ANY(%s) ORDER BY once_key_hash FOR UPDATE",
                        (*params, rest))
            found = {str(dict(r)["once_key_hash"]): str(dict(r)["status"])
                     for r in cur.fetchall()}
            if len(found) != len(rest):  # nothing deletes rows: fail loud
                raise RuntimeError("NOTIFY_ONCE_CLAIM_LOST: a conflicting notify_once row "
                                   "is gone")
            held = {by_hash[h]: s for h, s in found.items() if s in DONE}
            if held:
                raise OnceKeyHeld(held)  # inside the transaction ⇒ rolled back
            cur.execute("UPDATE notify_once SET status='sending', attempts=attempts+1, "
                        "run_id=%s, step_id=%s, message_id=NULL, error=NULL, "
                        f"updated_at=NOW() WHERE {where} AND once_key_hash = ANY(%s)",
                        (run_id, step_id, *params, rest))
            previous.update({by_hash[h]: s for h, s in found.items()})
    return previous


def claim(store: Any, *, tenant_id: str, workflow_id: str, once_key: str, run_id: str,
          step_id: str) -> str | None:
    """Claim one key. ``None`` = first claim, send. Otherwise the PREVIOUS status:
    ``failed`` / ``skipped`` are taken back to ``sending`` and may be sent; ``sent`` /
    ``sending`` must not (row unchanged)."""
    try:
        return claim_many(store, tenant_id=tenant_id, workflow_id=workflow_id,
                          once_keys=[once_key], run_id=run_id, step_id=step_id)[once_key]
    except OnceKeyHeld as held:
        return held.statuses[once_key]


def settle_many(store: Any, *, tenant_id: str, workflow_id: str, once_keys: list[str],
                status: str, message_id: str | None, error: str | None) -> None:
    """Write the outcome of a message's claimed keys in one statement (``sending``
    keeps an ambiguous send)."""
    if not once_keys:
        return
    where, params = _scope(tenant_id, workflow_id)
    with store._conn() as c:
        store._exec(c, "UPDATE notify_once SET status=%s, message_id=%s, error=%s, "
                       f"updated_at=NOW() WHERE {where} AND once_key_hash = ANY(%s)",
                    (status, message_id, error, *params, [key_hash(k) for k in once_keys]))


def settle(store: Any, *, tenant_id: str, workflow_id: str, once_key: str, status: str,
           message_id: str | None, error: str | None) -> None:
    """Write the outcome of one claimed key."""
    settle_many(store, tenant_id=tenant_id, workflow_id=workflow_id, once_keys=[once_key],
                status=status, message_id=message_id, error=error)


def record_failed(store: Any, *, tenant_id: str, workflow_id: str, once_key: str,
                  run_id: str, step_id: str, error: str) -> None:
    """A key that will NOT be sent this time (the message is not sendable, e.g. too
    long): upsert ``failed`` in ONE statement — never a ``sending`` row left behind, and
    a ``sent`` / ``sending`` row is never overwritten."""
    digest = key_hash(once_key)
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO notify_once (tenant_id, workflow_id, once_key_hash, status, "
               f"run_id, step_id, error) VALUES ({_TENANT},%s,%s,'failed',%s,%s,%s) "
               "ON CONFLICT (tenant_id, workflow_id, once_key_hash) DO UPDATE SET "
               "status='failed', attempts=notify_once.attempts+1, run_id=EXCLUDED.run_id, "
               "step_id=EXCLUDED.step_id, message_id=NULL, error=EXCLUDED.error, "
               "updated_at=NOW() WHERE notify_once.status IN ('failed', 'skipped')",
            (*inherited_tenant_params(tenant_id, workflow_id), workflow_id, digest, run_id,
             step_id, error))


def already_sent(store: Any, *, tenant_id: str, workflow_id: str,
                 once_keys: list[str]) -> dict[str, str]:
    """{key: status} of the keys of ``once_keys`` whose row is ``sent`` or ``sending``
    (``sending`` = a send whose outcome is unknown — the caller counts it ambiguous)."""
    by_hash = {key_hash(k): k for k in once_keys}
    if not by_hash:
        return {}
    where, params = _scope(tenant_id, workflow_id)
    with store._conn() as c:
        rows = store._fetchall(
            c, f"SELECT once_key_hash, status FROM notify_once WHERE {where} "
               "AND once_key_hash = ANY(%s) AND status IN ('sent', 'sending')",
            (*params, list(by_hash)))
    return {by_hash[str(dict(r)["once_key_hash"])]: str(dict(r)["status"]) for r in rows}


__all__ = ["DONE", "RETRYABLE", "OnceKeyHeld", "already_sent", "claim", "claim_many",
           "key_hash", "record_failed", "settle", "settle_many"]
