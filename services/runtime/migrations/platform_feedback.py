"""``platform_feedback*`` — the "Báo lỗi & góp ý" intake (spec platform-feedback T-2, R-8).

Three standalone tenant tables, one global sequence:

* ``platform_feedback`` — one report: ``code`` ``FB-0001…`` (AD-9, from
  ``platform_feedback_code_seq``, platform-wide so the AI team has ONE id across
  tenants), category / severity / status (CHECKs from ``_status_vocab``), the
  REDACTED description + context (JSONB), and the nullable phase-2 placeholders
  ``ai_category`` / ``ai_summary`` / ``jira_key`` (OQ-1: no logic in phase 1).
* ``platform_feedback_events`` — the timeline: ``created`` / ``status_changed`` /
  ``reply``, by ``reporter`` / ``team`` / ``system``; ``body`` is redacted.
* ``platform_feedback_attachments`` — a stored object (MinIO only, server-minted
  key ``tenants/<t>/feedback/<feedback_id>/<attachment_id>-<name>``); soft-delete
  via ``status``.

RLS is declarative (``_tenant_rls``, TD-0437): isolation rests on the store's
``WHERE tenant_id = %s`` / ``reporter_sub = %s``. Idempotent (``IF NOT EXISTS`` +
catalog-guarded policies); wired in ``migrations/__init__._apply_all`` right after
the guard tables (same "standalone tenant tables" group, AD-3).
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

TABLES = ("platform_feedback", "platform_feedback_events", "platform_feedback_attachments")

STATEMENTS: tuple[str, ...] = (
    "CREATE SEQUENCE IF NOT EXISTS platform_feedback_code_seq",
    f"""
    CREATE TABLE IF NOT EXISTS platform_feedback (
        feedback_id   TEXT PRIMARY KEY,                       -- 'fb_' + 16 hex
        code          TEXT NOT NULL UNIQUE,                   -- 'FB-' + zero-padded seq
        tenant_id     TEXT NOT NULL,
        reporter_sub  TEXT NOT NULL,
        category      TEXT NOT NULL {_chk('platform_feedback', 'category')},
        severity      TEXT NOT NULL {_chk('platform_feedback', 'severity')},
        status        TEXT NOT NULL DEFAULT 'received'
                      {_chk('platform_feedback', 'status')},
        description   TEXT NOT NULL,
        context       JSONB NOT NULL DEFAULT '{{}}',
        ai_category   TEXT NULL,
        ai_summary    TEXT NULL,
        jira_key      TEXT NULL,
        created_at    TIMESTAMPTZ NOT NULL,
        updated_at    TIMESTAMPTZ NOT NULL
    )
    """,
    # "My reports" (reporter view, keyset over created_at, feedback_id).
    "CREATE INDEX IF NOT EXISTS idx_platform_feedback_reporter "
    "ON platform_feedback (tenant_id, reporter_sub, created_at DESC, feedback_id DESC)",
    # Triage queue (all tenants, filtered by status).
    "CREATE INDEX IF NOT EXISTS idx_platform_feedback_status "
    "ON platform_feedback (status, created_at DESC, feedback_id DESC)",
    f"""
    CREATE TABLE IF NOT EXISTS platform_feedback_events (
        event_id      TEXT PRIMARY KEY,                       -- 'fbe_' + 16 hex
        feedback_id   TEXT NOT NULL REFERENCES platform_feedback (feedback_id),
        tenant_id     TEXT NOT NULL,
        actor_sub     TEXT NOT NULL,
        actor_kind    TEXT NOT NULL {_chk('platform_feedback_events', 'actor_kind')},
        kind          TEXT NOT NULL {_chk('platform_feedback_events', 'kind')},
        from_status   TEXT NULL,
        to_status     TEXT NULL,
        body          TEXT NULL,
        created_at    TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_platform_feedback_events_feedback "
    "ON platform_feedback_events (feedback_id, created_at)",
    f"""
    CREATE TABLE IF NOT EXISTS platform_feedback_attachments (
        attachment_id TEXT PRIMARY KEY,                       -- 'fba_' + 16 hex
        feedback_id   TEXT NOT NULL REFERENCES platform_feedback (feedback_id),
        event_id      TEXT NULL REFERENCES platform_feedback_events (event_id),
        tenant_id     TEXT NOT NULL,
        kind          TEXT NOT NULL {_chk('platform_feedback_attachments', 'kind')},
        object_key    TEXT NOT NULL,
        file_name     TEXT NOT NULL,
        content_type  TEXT NOT NULL,
        size_bytes    BIGINT NOT NULL,
        sha256        TEXT NOT NULL,
        status        TEXT NOT NULL DEFAULT 'active'
                      {_chk('platform_feedback_attachments', 'status')},
        created_at    TIMESTAMPTZ NOT NULL,
        CONSTRAINT chk_platform_feedback_attachments_size CHECK (size_bytes >= 0)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_platform_feedback_attachments_feedback "
    "ON platform_feedback_attachments (feedback_id, created_at)",
    *(stmt for table in TABLES for stmt in tenant_rls_statements(table)),
)


def apply_postgres(conn) -> None:
    """Apply the sequence, the three tables, their indexes and tenant policies.

    Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)
    conn.commit()


__all__ = ["STATEMENTS", "TABLES", "apply_postgres"]
