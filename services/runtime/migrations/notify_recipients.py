"""``notify_recipients`` — who gets the FPT Chat message of a notify step (spec
teach-recorded-workflow-e2e D-12 / D-14, R-14).

One row per (tenant, workflow, step, email). ``role`` is ``owner`` (the workflow's
owner, added by default) | ``extra`` (someone the owner or a ``workflow.edit``
holder added). Removing a person sets ``status = 'removed'`` with ``removed_by`` /
``removed_at`` — the row stays, so "who was told, and who changed the list?" is
always answerable (audit per change). At most one ``active`` row per key (partial
unique index over the lower-cased email), which makes "add" idempotent.

Vocabularies from ``_status_vocab`` (named CHECKs). Idempotent (``IF NOT EXISTS``);
requires ``workflows`` (core DDL).

``notify_sends`` (T-5, same feature) is the idempotency ledger of the ``notify_send``
activity: ONE row per ``(run_id, step_id)`` — claimed before the FPT Chat call, so a
re-executed step never sends twice (R-15). ``status``: ``sending`` (claimed, the
call is in flight or the worker died mid-call — never re-sent, at-most-once) |
``sent`` | ``failed`` (the call was refused; a retry may send) | ``skipped`` (the
channel is switched off for the tenant). Recipient addresses are NOT stored here —
who was told is ``notify_recipients``; this row keeps only the count. The status
CHECK is inline (named) because ``_status_vocab`` is not this module's file
(TD candidate: fold it in when the vocabulary is next touched).
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS notify_recipients (
        id           BIGSERIAL PRIMARY KEY,
        tenant_id    TEXT NOT NULL,
        workflow_id  TEXT NOT NULL REFERENCES workflows(id),
        step_id      TEXT NOT NULL,
        email        TEXT NOT NULL,
        role         TEXT NOT NULL DEFAULT 'extra'
                     {_chk('notify_recipients', 'role')},
        status       TEXT NOT NULL DEFAULT 'active'
                     {_chk('notify_recipients', 'status')},
        added_by     TEXT NOT NULL,
        added_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        removed_by   TEXT,
        removed_at   TIMESTAMPTZ
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_notify_recipients_active "
    "ON notify_recipients (tenant_id, workflow_id, step_id, lower(email)) "
    "WHERE status = 'active'",
    "CREATE INDEX IF NOT EXISTS idx_notify_recipients_step "
    "ON notify_recipients (tenant_id, workflow_id, step_id, status)",
    *tenant_rls_statements("notify_recipients"),
    """
    CREATE TABLE IF NOT EXISTS notify_sends (
        run_id            TEXT NOT NULL REFERENCES runs(run_id),
        step_id           TEXT NOT NULL,
        tenant_id         TEXT NOT NULL,
        channel           TEXT NOT NULL,
        status            TEXT NOT NULL DEFAULT 'sending'
                          CONSTRAINT chk_notify_sends_status
                          CHECK (status IN ('sending', 'sent', 'failed', 'skipped')),
        recipients_count  INTEGER NOT NULL DEFAULT 0,
        attempts          INTEGER NOT NULL DEFAULT 1,
        message_id        TEXT,
        error             TEXT,
        created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (run_id, step_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_notify_sends_tenant "
    "ON notify_sends (tenant_id, created_at DESC)",
    *tenant_rls_statements("notify_sends"),
)


def apply_postgres(conn) -> None:
    """Apply the table, its indexes and the tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
