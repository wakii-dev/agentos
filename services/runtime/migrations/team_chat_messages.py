"""Migration: ``team_chat_messages`` — persistent per-session chat transcript.

Backs the AI-native teams/new chat (spec ``teams-new-ai-native-redesign``
R-02/AC-2.1): every chat turn (user / assistant / tool) is appended as one row,
so F5 / resume restores the full conversation and the transcript doubles as the
audit trail of AI decisions (AC-2.3). ``analysis_snapshot`` is populated ONLY on
turns that changed the analysis — it backs the per-turn undo endpoint
(``POST /v1/teams/{sid}/chat/undo``).

Append-only by design (no UPDATE path); tenant-scoped on every read. A
dedicated table (not a JSONB blob on ``team_sessions``) per the 2026-06-11
decision in spec §D-2.2 — keeps the session blob lean and makes the transcript
searchable / analyzable.

Idempotent (``CREATE TABLE IF NOT EXISTS`` + ``CREATE INDEX IF NOT EXISTS``) and
wired into ``migrations/__init__._apply_all`` like the other per-feature
migrations; the advisory lock at the ``apply()`` layer serializes DDL across
concurrently booting pods.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS team_chat_messages (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        turn_id TEXT,
        role TEXT CHECK (role IN ('user', 'assistant', 'tool')),
        content TEXT,
        phase TEXT,
        tool_calls JSONB,
        analysis_snapshot JSONB,
        ts TIMESTAMPTZ DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_team_chat_messages_session_ts ON team_chat_messages(session_id, ts)",
    "CREATE INDEX IF NOT EXISTS idx_team_chat_messages_tenant ON team_chat_messages(tenant_id)",
]


def apply_postgres(conn) -> None:
    """Apply the team_chat_messages DDL to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
