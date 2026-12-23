"""``platform_feedback*`` — the "Báo lỗi & góp ý" intake (spec platform-feedback T-2, R-8).

Three standalone tenant tables, one global sequence:

* ``platform_feedback`` — one report: ``code`` ``FB-0001…`` (AD-9, from
  ``platform_feedback_code_seq``, platform-wide so the AI team has ONE id across
  tenants), category / severity / status (CHECKs from ``_status_vocab``), the
  REDACTED description + context (JSONB), and the nullable phase-2 placeholders
  ``ai_category`` / ``ai_summary`` / ``jira_key`` (OQ-1: no logic in phase 1), and
  ``reporter_domains`` (1c: the reporter's domains at submit — what a lead may read).
* ``platform_feedback_events`` — the timeline: ``created`` / ``status_changed`` /
  ``reply``, by ``reporter`` / ``team`` / ``system``; ``body`` is redacted.
* ``platform_feedback_attachments`` — a stored object (MinIO only, server-minted
  key ``tenants/<t>/feedback/<feedback_id>/<attachment_id>-<name>``); soft-delete
  via ``status``.

RLS is declarative (``_tenant_rls``, TD-0437): isolation rests on the store's
``WHERE tenant_id = %s`` / ``reporter_sub = %s``. Idempotent (``IF NOT EXISTS`` +
catalog-guarded policies); wired in ``migrations/__init__._apply_all`` right after
the guard tables (same "standalone tenant tables" group, AD-3). A DB created before a
vocabulary change gets its CHECK converged in place (:func:`converge_checks`, R-16).
"""
from __future__ import annotations

import logging
import re

from . import _status_vocab as _vocab
from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

logger = logging.getLogger(__name__)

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
    # 1c (R-18, AD-33): the reporter's domains, frozen at submit. Added in place for a DB
    # created before 1c; no backfill (no token left to derive them) and no index (B
    # 2026-11-17: small table, add one when measured slow).
    "ALTER TABLE platform_feedback "
    "ADD COLUMN IF NOT EXISTS reporter_domains TEXT[] NOT NULL DEFAULT '{}'",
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
    # Retention sweep (R-16): ``status = 'active'`` keyset over (created_at, attachment_id).
    "CREATE INDEX IF NOT EXISTS idx_platform_feedback_attachments_status_created "
    "ON platform_feedback_attachments (status, created_at, attachment_id)",
    *(stmt for table in TABLES for stmt in tenant_rls_statements(table)),
)


def _vocab_columns() -> list[tuple[str, str]]:
    return [(table, column) for table in TABLES for column in _vocab.VOCAB.get(table, {})]


_QUOTED = re.compile(r"'([^']*)'")


def _drifted_checks(cur) -> list[tuple[str, str]]:
    """Lock-free catalog probe: the vocabulary CHECKs that are missing or do not admit
    every ``_status_vocab`` value (a DB created before a vocabulary change — e.g.
    ``expired``, R-16).

    WIDEN-ONLY (``kb_sod_self_edit.schema_complete`` precedent): a live CHECK that admits
    MORE than the vocabulary (wanted ⊂ live) is left alone — narrowing it would fail the
    re-ADD's validation on rows that still hold the dropped value, on every pod boot.
    Narrowing is an explicit data migration, never this step.

    ``CREATE TABLE IF NOT EXISTS`` never touches an existing table's CHECK, so without
    this step an older DB would refuse the new value at write time."""
    out = []
    for table, column in _vocab_columns():
        live = _live_values(cur, table, column)
        if live is None or not set(_vocab.values(table, column)) <= live:
            out.append((table, column))
    return out


#: A value read back from the catalog is re-emitted into DDL only if it is a plain
#: vocabulary identifier (defence in depth — the catalog is ours, but never interpolate
#: anything else).
_VOCAB_TOKEN = re.compile(r"[a-z0-9_]{1,64}")


def _live_values(cur, table: str, column: str) -> set[str] | None:
    """The quoted values of the live named CHECK, or ``None`` when it is missing."""
    cur.execute("SELECT pg_get_constraintdef(con.oid) AS d FROM pg_constraint con "
                "JOIN pg_class rel ON rel.oid = con.conrelid "
                "WHERE rel.relname = %s AND con.conname = %s AND con.contype = 'c' "
                "AND rel.relnamespace = current_schema()::regnamespace",
                (table, _vocab.constraint_name(table, column)))
    row = cur.fetchone()
    live = row["d"] if isinstance(row, dict) else (row[0] if row else None)
    return None if live is None else set(_QUOTED.findall(live))


def _widened_clause(table: str, column: str, live: set[str] | None) -> str:
    """Named CHECK over ``wanted ∪ live`` (review 1b pass 2 #3): a live CHECK that both
    lacks a wanted value AND holds an extra one (two branches, blue/green) keeps the
    extra value, so the re-ADD never fails on rows that hold it."""
    wanted = list(_vocab.values(table, column))
    extra = sorted(v for v in (live or set())
                   if v not in wanted and _VOCAB_TOKEN.fullmatch(v))
    items = ", ".join("'" + v + "'" for v in (*wanted, *extra))
    return f"CONSTRAINT {_vocab.constraint_name(table, column)} CHECK ({column} IN ({items}))"


def converge_checks(conn) -> list[tuple[str, str]]:
    """Replace every missing / too-narrow vocabulary CHECK by ``wanted ∪ live`` (same
    explicit name, ``kb_retire_status`` precedent; never narrows). Idempotent: a
    converged DB is only probed, never altered (no lock). Returns the ``(table, column)``
    pairs it rewrote."""
    with conn.cursor() as cur:
        drifted = _drifted_checks(cur)
        for table, column in drifted:
            live = _live_values(cur, table, column)
            name = _vocab.constraint_name(table, column)
            cur.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
            cur.execute(f"ALTER TABLE {table} ADD {_widened_clause(table, column, live)}")
    if drifted:
        conn.commit()
        logger.info("platform_feedback: converged vocabulary CHECK(s) %s", drifted)
    return drifted


def apply_postgres(conn) -> None:
    """Apply the sequence, the three tables, their indexes and tenant policies, then
    converge the vocabulary CHECKs of a DB created before a vocabulary change.

    Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)
    conn.commit()
    converge_checks(conn)


__all__ = ["STATEMENTS", "TABLES", "apply_postgres", "converge_checks"]
