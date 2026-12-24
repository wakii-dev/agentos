"""Migration: registry ORGANIZATION (B chốt 2026-12-22 — dự án = organization).

- 1 org = 1 dự án: nhiều repos + nhiều NHÂN VIÊN (portal users — người dùng
  portal, khác bots) + bots orca làm việc tự động.
- Nhân viên thao tác chỉ task của mình → ``task_owners`` ghi chủ portal user
  cho mỗi task orca tạo qua portal (trạng thái sống vẫn đọc từ orca).
- org_role: owner điều hành toàn org; member chỉ thấy task của mình.
Idempotent, wired vào migrations/__init__.apply.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS organizations (
        id         TEXT PRIMARY KEY,
        name       TEXT NOT NULL,
        run_id     TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    ALTER TABLE organizations
    ADD COLUMN IF NOT EXISTS autonomy_bypass_gate BOOLEAN NOT NULL DEFAULT FALSE
    """,
    """
    CREATE TABLE IF NOT EXISTS org_members (
        org_id   TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        email    TEXT NOT NULL,
        org_role TEXT NOT NULL DEFAULT 'member' CHECK (org_role IN ('owner', 'member')),
        PRIMARY KEY (org_id, email)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS org_repos (
        org_id  TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        repo_id TEXT NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
        PRIMARY KEY (org_id, repo_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS task_owners (
        task_id    TEXT PRIMARY KEY,
        org_id     TEXT NOT NULL,
        created_by TEXT NOT NULL,
        title      TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS task_owners_by ON task_owners (created_by)",
    "CREATE INDEX IF NOT EXISTS task_owners_org ON task_owners (org_id)",
    """
    CREATE TABLE IF NOT EXISTS tickets (
        id          TEXT PRIMARY KEY,
        org_id      TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        route       TEXT NOT NULL CHECK (route IN ('fullflow', 'quickfix', 'discovery')),
        title       TEXT NOT NULL,
        status      TEXT NOT NULL DEFAULT 'open',
        worktree_id TEXT NOT NULL DEFAULT '',
        created_by  TEXT NOT NULL,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS root_task_id TEXT NOT NULL DEFAULT ''",
    # bot nhận ticket (advance phase sau tự dispatch đúng bot đó)
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS bot_id TEXT NOT NULL DEFAULT ''",
    """
    CREATE TABLE IF NOT EXISTS ticket_repos (
        ticket_id TEXT NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
        repo      TEXT NOT NULL,
        PRIMARY KEY (ticket_id, repo)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS gate_decisions (
        gate_id     TEXT PRIMARY KEY,
        ticket_id   TEXT,
        decided_by  TEXT NOT NULL,
        action      TEXT NOT NULL,
        note        TEXT NOT NULL DEFAULT '',
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS org_bots (
        org_id          TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        orca_session_id TEXT NOT NULL,
        title           TEXT NOT NULL DEFAULT '',
        added_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (org_id, orca_session_id)
    )
    """,
    # org chạy trên host nào (multi-host sau này; default = máy local)
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS host TEXT NOT NULL DEFAULT 'local'",
    # repo registry map sang orca checkout (repo.list: uuid + path) — worktree/
    # dispatch cần đúng checkout trên đúng host
    "ALTER TABLE repos ADD COLUMN IF NOT EXISTS orca_repo_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE repos ADD COLUMN IF NOT EXISTS path TEXT NOT NULL DEFAULT ''",
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
