"""``agent_invocations.agent_id`` — DROP NOT NULL so a dynamic workflow step whose
persona is NOT a registry agent can still record an invocation (TD-0154).

The workflow STEP identity is ``task_id`` (always present). ``agent_id`` is a REGISTRY
reference (FK → ``agents.agent_id`` ON DELETE RESTRICT). A dynamic-team node
(``file_giao_dich`` / ``transform_*`` / ``report_output``) is NOT a row in ``agents``,
so binding the raw step id there failed the FK and the invocation (AgentOps
audit/telemetry) was dropped — a successful run wrote ZERO ``agent_invocations``.

Making the column NULLABLE lets the writer record the invocation DECOUPLED
(``agent_id=NULL``; identity carried by ``task_id`` + ``display_name_at_decision``)
when there is no registry agent, while a real registry agent still binds the FK. A
NULL FK value is exempt from the constraint, so the RESTRICT FK is preserved unchanged.

Idempotent: ``DROP NOT NULL`` on an already-nullable column is a no-op. Postgres-only
(the SQLite TestStore never enforced the constraint).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(
    "agentops.runtime.migrations.agent_invocations_agent_id_nullable"
)


def apply_postgres(conn) -> None:
    """Drop the NOT NULL on ``agent_invocations.agent_id`` (idempotent)."""
    with conn.cursor() as cur:
        cur.execute(
            "ALTER TABLE agent_invocations ALTER COLUMN agent_id DROP NOT NULL"
        )
    conn.commit()
    logger.info("agent_invocations.agent_id is now NULLABLE (registry-decoupled, TD-0154)")
