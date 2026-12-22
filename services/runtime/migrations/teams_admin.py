"""Migration: bảng ``teams`` + ``admin_audit`` (Phase 3 admin DB-first, slice team).

- ``teams``: định danh team trong DB (thay mock ở map sau khi nguồn thật lên).
  ``project`` là khoá project dạng TEXT (vd "wakii") — bảng ``projects`` DB-first
  thêm ở slice sau; Team↔Project nhiều-nhiều sẽ qua ``team_projects``.
- ``admin_audit``: MỌI thao tác admin (team/user) ghi 1 dòng — bắt buộc theo
  quyết "admin DB-first, audit mandatory" (docs/decisions.md).

Idempotent, wired vào migrations/__init__.apply như các migration khác.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS teams (
        id          TEXT PRIMARY KEY,
        name        TEXT NOT NULL,
        project     TEXT NOT NULL DEFAULT '',
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS admin_audit (
        id      BIGSERIAL PRIMARY KEY,
        actor   TEXT NOT NULL,
        action  TEXT NOT NULL,
        detail  JSONB NOT NULL DEFAULT '{}'::jsonb,
        at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
]


def apply_postgres(conn) -> None:
    """Apply teams + admin_audit DDL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
