"""``notify_once`` — the cross-run "send this business key once" ledger of the
``notify_send`` digest (spec hr-07b-econtract-signing-reminder R-6, G-4).

ONE row per ``(tenant_id, workflow_id, once_key_hash)``: a digest step with
``config.digest.once_key`` claims the row of every line it is about to send BEFORE the
FPT Chat call, so the same business key (``"{envelope_id}:lan1"``) is told once per
(tenant, workflow) — across runs and days — while the per-run ``notify_sends`` ledger
keeps handling the retries inside one run. ``status`` is the ``notify_sends``
vocabulary: ``sending`` (claimed, in flight or delivery unknown — never re-sent,
at-most-once) | ``sent`` | ``failed`` (refused / not sendable; a later run may send) |
``skipped``. Only the sha256 of the key is stored (a key usually carries a document id),
never the key itself, and no recipient address.

Idempotent (``IF NOT EXISTS`` + guarded policy); no FK — the row must outlive a run, and
the tenant is stamped from the workflow by the writer (``tenant_stamp``).
"""
from __future__ import annotations

from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS notify_once (
        tenant_id      TEXT NOT NULL,
        workflow_id    TEXT NOT NULL,
        once_key_hash  TEXT NOT NULL,
        status         TEXT NOT NULL DEFAULT 'sending'
                       CONSTRAINT chk_notify_once_status
                       CHECK (status IN ('sending', 'sent', 'failed', 'skipped')),
        attempts       INT NOT NULL DEFAULT 1,
        run_id         TEXT,
        step_id        TEXT,
        message_id     TEXT,
        error          TEXT,
        created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (tenant_id, workflow_id, once_key_hash)
    )
    """,
    *tenant_rls_statements("notify_once"),
)


def apply_postgres(conn) -> None:
    """Apply the table and its tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
