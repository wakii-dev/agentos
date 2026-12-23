"""Migration: per-user notification channel preferences table.

Backs the personal ``/settings`` page's notification-channel toggles
(``GET/PUT /me/notifications/channels``). One row per user (username PK) with four
boolean channels + ``updated_at``.

Idempotent (``CREATE TABLE IF NOT EXISTS``) and wired into
``migrations/__init__.apply`` like the other per-feature migrations. Safe to
re-run. Booleans are stored as native BOOLEAN (the store binds Python ``bool``).
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS user_notification_prefs (
        username   TEXT PRIMARY KEY,
        in_app     BOOLEAN NOT NULL DEFAULT TRUE,
        email      BOOLEAN NOT NULL DEFAULT FALSE,
        teams      BOOLEAN NOT NULL DEFAULT FALSE,
        zalo       BOOLEAN NOT NULL DEFAULT FALSE,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
]


def apply_postgres(conn) -> None:
    """Apply the user_notification_prefs DDL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
