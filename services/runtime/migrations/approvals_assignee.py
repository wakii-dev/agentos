"""approvals.assigned_sub — the ONE person a ticket's approval is for (ams-w1 R-9).

An ``approval`` step may name its approver from the run's data
(``approver_from: "${monitor_name}"``, a username == AgentOS subject). The resolved
subject is stamped on the row at create time (``store.create_approval``); the inbox
read and the decide gate (``workers/membership.may_decide`` / ``decidable_run_ids``)
then let ONLY that subject see and decide it (admin bypass as O-4).

NULL = no per-ticket assignee (every existing row): the O-4 / role behaviour is
unchanged. Idempotent (``IF NOT EXISTS``), same shape as ``approvals_tenant.py``.
"""
from __future__ import annotations

POSTGRES_APPROVALS_ASSIGNEE = [
    """
    DO $$ BEGIN
        ALTER TABLE approvals ADD COLUMN IF NOT EXISTS assigned_sub TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_approvals_assigned_sub ON approvals(assigned_sub) "
    "WHERE assigned_sub IS NOT NULL",
]


def apply_postgres(conn) -> None:
    """Apply ``approvals.assigned_sub`` to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_APPROVALS_ASSIGNEE:
            cur.execute(ddl)
    conn.commit()
