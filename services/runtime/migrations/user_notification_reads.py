"""Migration: per-user read state of the portal notification feed.

Spec ``portal-notifications`` (§Dữ liệu). The feed itself is built at READ time from
``audit_events`` + ``approvals`` (nothing is written per notification); only what the
user marked read is stored:

* ``user_notification_reads`` — one row per item key the user marked read (pruned past
  14 days on write; the feed window is 7);
* ``user_notification_cursor`` — "mark all as read": everything created at or before
  ``read_all_before`` counts as read.

No new index on ``audit_events``: the feed query is driven from the caller's own
workflows (``workflows`` → ``idx_runs_workflow_started`` → ``idx_audit_run``); measured
with EXPLAIN ANALYZE on dev EKS (handoff ``portal-notifications-stage-1-be-done``).

Idempotent (``CREATE TABLE IF NOT EXISTS``); applied by the same registry step as
``user_notification_prefs`` (``_steps_platform._apply_user_notification_prefs_postgres``).
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS user_notification_reads (
        tenant_id TEXT NOT NULL,
        username  TEXT NOT NULL,
        notif_key TEXT NOT NULL,
        read_at   TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (tenant_id, username, notif_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_notification_cursor (
        tenant_id       TEXT NOT NULL,
        username        TEXT NOT NULL,
        read_all_before TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (tenant_id, username)
    )
    """,
]


def apply_postgres(conn) -> None:
    """Apply the notification read-state DDL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
