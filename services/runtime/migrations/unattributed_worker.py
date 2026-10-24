"""Sentinel ``__unattributed__`` worker (TD-0373 / TD-0473).

Why this exists
---------------
``worker_invocations.worker_id`` is ``NOT NULL`` + FK → ``workers`` (SDD 2.3 / ADR-0058:
every skill call belongs to a worker on the roster). A dynamic-team node whose persona is
not a registered worker still has to bind SOME worker row, and until now it bound the
governance sentinel ``__governance__`` — so a real governance gate and an owner-less node
were indistinguishable in per-worker telemetry.

This module seeds a dedicated sentinel so ``specs/worker_invocation_writes.py``
(``_UNATTRIBUTED_WORKER_ID``) can point at it. ORDER MATTERS: the row must exist in every
environment (including the test template DB) BEFORE the constant switches, otherwise the
rerun path in ``api/_run_lifecycle_service.py`` breaks the FK.

Same shape as the ``__governance__`` sentinel (``phase4/phase4c_policy_extend.sql`` §7):
``status='archived'`` keeps it off the active roster; ``display_name=''`` is exempt from the
partial ``uq_workers_tenant_display_name_ci`` index, so the seed can never collide with a persona.
Idempotent (``WHERE NOT EXISTS``): a second pass inserts nothing.

Tenant: a platform sentinel, so the head office owns it (``tenant_stamp``, TD-1207 —
never the blank tenant).
"""
from __future__ import annotations

import logging

from ..tenant_stamp import HO_TENANT

logger = logging.getLogger("agentos.runtime.migrations.unattributed_worker")

#: The worker id dynamic, owner-less invocations are attributed to. Single owner of the
#: literal; ``specs/worker_invocation_writes.py`` imports it.
UNATTRIBUTED_WORKER_ID = "__unattributed__"

STATEMENTS: tuple[str, ...] = (
    "INSERT INTO workers (worker_id, display_name, status, owner_role, tenant_id) "
    "SELECT %(wid)s, '', 'archived', '', %(tenant)s "
    "WHERE NOT EXISTS (SELECT 1 FROM workers WHERE worker_id = %(wid)s)",
)


def apply_postgres(conn) -> None:
    """Seed the sentinel row. Safe to call repeatedly.

    A missing ``workers`` table is NOT papered over: ``agentos_core`` creates it first, so
    its absence means the migration order is wrong and must fail loud."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement, {"wid": UNATTRIBUTED_WORKER_ID, "tenant": HO_TENANT})
    logger.debug("sentinel worker %s ensured", UNATTRIBUTED_WORKER_ID)


__all__ = ["STATEMENTS", "UNATTRIBUTED_WORKER_ID", "apply_postgres"]
