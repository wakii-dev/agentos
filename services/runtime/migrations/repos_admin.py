"""Migration: bảng ``repos`` (Phase 3 Lô 2 — repo là đơn vị thi công).

- 1 repo = 1 dev-bot chủ quản (quyết 2026-12-22 "bot & đa repo"): cột ``bot``
  giữ tên bot orca đã đăng ký (đọc live qua RPC — platform KHÔNG nhân bản bot).
- ``team_id`` trỏ teams.id (governance nhóm repo).
Idempotent, wired vào migrations/__init__.apply.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS repos (
        id         TEXT PRIMARY KEY,
        name       TEXT NOT NULL,
        url        TEXT NOT NULL DEFAULT '',
        team_id    TEXT NOT NULL DEFAULT '',
        bot        TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    ALTER TABLE repos
    ADD COLUMN IF NOT EXISTS mr_target_branch TEXT NOT NULL DEFAULT ''
    """,
    "CREATE INDEX IF NOT EXISTS repos_team_idx ON repos (team_id)",
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
