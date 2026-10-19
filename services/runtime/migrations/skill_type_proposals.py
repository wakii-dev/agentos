"""Migration: ``skill_type_proposals`` — the propose-a-new-skill-type queue.

v3 name (``contracts/naming-map.json`` → ``tables``): ``agent_type_proposals`` →
``skill_type_proposals``. A proposal asks for a new **type of skill** (what v2
called an archetype), so it is reviewed against ``skill_types``, not against a
digital worker.

Storage shape (hybrid, mirroring ``team_sessions`` / ``onboarding_sessions``): the
full proposal dict lives in a ``data`` JSONB blob so the public return contract of
the proposal service (top-level ``approved_by`` / ``rejection_reason`` / ``history``)
is preserved verbatim, while the columns that are filtered/indexed (``tenant_id``,
``status``, ``proposed_id``) are promoted out of the blob.

Where the approved result lands
-------------------------------
Approving a proposal **persists the type** into ``skill_types``
(``origin='proposal'`` + ``approved_by``/``approved_at``, created by
``agentos_core``) and the registry loads it at boot. That closes the v2 gap where
an approved type lived only in process memory and was lost on restart — this queue
is the inbox, ``skill_types`` is the durable result.

The v2 "widen the status CHECK for ``withdrawn``" step is gone: a v3 database is
created with the full value set inline, under an explicit name, rendered from
``_status_vocab``. Idempotent.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk

POSTGRES_DDL = [
    f"""
    CREATE TABLE IF NOT EXISTS skill_type_proposals (
        id           TEXT PRIMARY KEY,
        tenant_id    TEXT NOT NULL,
        proposed_id  TEXT NOT NULL,
        status       TEXT NOT NULL DEFAULT 'pending'
                     {_chk('skill_type_proposals', 'status')},
        data         JSONB NOT NULL DEFAULT '{{}}',
        created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_stp_tenant_status "
    "ON skill_type_proposals(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_stp_created ON skill_type_proposals(created_at)",
]


def apply_postgres(conn) -> None:
    """Apply the ``skill_type_proposals`` DDL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
