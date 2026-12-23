"""``human_tasks`` — the human-in-the-loop inbox (OTP / captcha / manual entry / issue).

v3 columns (``contracts/naming-map.json``):

* ``agent_id`` → ``skill_id``. The id stored here identifies the taught STEP that
  stalled — ``replay_engine`` passes it alongside ``recording_id`` + ``step_seq``,
  and a recording belongs to a skill, not to a person.
* ``worker_id`` is NEW (map ``columns_add_in_t33``). An L3+ approval is answered on
  behalf of a DIGITAL WORKER, so the inbox has to be able to say *whose* work is
  waiting; with only the step id, a task could not be attributed to a worker or
  filtered by workforce scope.
* ``workflow_id`` is NEW (T-29, handoff lifecycle IR-L3) and ``skill_id`` became
  NULLABLE in the same change. Both halves of one fix: a task does not always
  belong to a taught step. A reported error against a whole PROCESS
  (``runtime/issues/notify.open_owner_task``) has a workflow and no skill, and
  writing the workflow id into ``skill_id`` would be silent-wrong — no FK would
  complain and every consumer joining ``skill_id → skills.id`` would then read a
  workflow id as a skill.

  Keeping ``skill_id NOT NULL`` was also an active P1: ``human_inbox.create_task``
  never passed it, so EVERY human task raised ``NotNullViolation`` on the v3
  schema — including the carried OTP / manual-data-entry path at
  ``replay_engine.py:451``, i.e. the whole HITL inbox was down. The writer now
  passes both ids; this column had to stop being mandatory for the ones that
  genuinely have no skill.

The status CHECK is named ``chk_human_tasks_status`` and rendered from
``_status_vocab`` (B-P0-2) instead of being an anonymous inline list.
Idempotent — the ALTERs below converge a database created before the change
(``ADD COLUMN IF NOT EXISTS`` / ``DROP NOT NULL`` are both replayable, and no
column is ever renamed).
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
        skill_id TEXT,
        worker_id TEXT,
        workflow_id TEXT,
        recording_id TEXT,
        step_seq INTEGER,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        expires_at TIMESTAMPTZ,
        completed_at TIMESTAMPTZ,
        completed_by TEXT
    )
    """,
    # Converge a table created by an earlier boot of this schema (both statements
    # are no-ops on a fresh database created by the CREATE TABLE above).
    "ALTER TABLE human_tasks ADD COLUMN IF NOT EXISTS workflow_id TEXT",
    "ALTER TABLE human_tasks ALTER COLUMN skill_id DROP NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_human_tasks_tenant_status "
    "ON human_tasks(tenant_id, status)",
    # Left exactly as it was: ``CREATE INDEX IF NOT EXISTS`` matches on NAME, so
    # narrowing this to a partial index would only apply to new databases and
    # leave two index shapes in the fleet for no behavioural gain.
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
