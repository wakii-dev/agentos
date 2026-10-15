"""``human_tasks`` — the human-in-the-loop inbox (OTP / captcha / manual entry).

v3 columns (``contracts/naming-map.json``):

* ``agent_id`` → ``skill_id``. The id stored here identifies the taught STEP that
  stalled — ``replay_engine`` passes it alongside ``recording_id`` + ``step_seq``,
  and a recording belongs to a skill, not to a person.
* ``worker_id`` is NEW (map ``columns_add_in_t33``). An L3+ approval is answered on
  behalf of a DIGITAL WORKER, so the inbox has to be able to say *whose* work is
  waiting; with only the step id, a task could not be attributed to a worker or
  filtered by workforce scope.

The status CHECK is named ``chk_human_tasks_status`` and rendered from
``_status_vocab`` (B-P0-2) instead of being an anonymous inline list.
Idempotent.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk

POSTGRES_HUMAN_TASKS = [
    f"""
    CREATE TABLE IF NOT EXISTS human_tasks (
        id TEXT PRIMARY KEY,
        task_type TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        input_fields JSONB NOT NULL DEFAULT '[]'::jsonb,
        status TEXT NOT NULL DEFAULT 'pending' {_chk('human_tasks', 'status')},
        response_data JSONB,
        tenant_id TEXT NOT NULL,
        skill_id TEXT NOT NULL,
        worker_id TEXT,
        recording_id TEXT,
        step_seq INTEGER,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        expires_at TIMESTAMPTZ,
        completed_at TIMESTAMPTZ,
        completed_by TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_human_tasks_tenant_status "
    "ON human_tasks(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_human_tasks_skill ON human_tasks(skill_id)",
    "CREATE INDEX IF NOT EXISTS idx_human_tasks_worker "
    "ON human_tasks(worker_id) WHERE worker_id IS NOT NULL",
]


def apply_postgres(conn) -> None:
    """Apply the ``human_tasks`` table to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_HUMAN_TASKS:
            cur.execute(ddl)
    conn.commit()
