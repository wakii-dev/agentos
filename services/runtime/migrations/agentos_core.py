"""AgentOS v3 core schema — **the one owner of the digital-workforce DDL**.

``apply_postgres(conn)`` is registered FIRST in ``migrations.__init__._apply_all``
(and therefore runs first on every pod boot and in the gated
``python -m services.runtime.migrate``). It creates, complete and in dependency
order: the organisation tree, job roles, digital workers, skills + versions +
taught recordings, workflows + immutable versions + schedules, the typed shift
record, report-an-error / upgrade proposals, and the linked-machine tables.

Why this module exists (SDD ch.2.3 + R-2b)
=========================================
AgentOS v3 is a **new system**, not an in-place upgrade of AgentOps v2: its own
repo, deployment, host and **its own database**. The direct consequence, and the
rule this file enforces:

    A fresh database is created with the FINAL names. There is no
    in-place column/table rename, no ``to_regclass`` guard, no compatibility view, no
    alias and no transitional release. Old data arrives through a one-way,
    re-runnable ETL (SDD 2.5) — never through rename DDL.

That is what closes **B-P0-1** (a rename racing the replay-DDL-on-every-boot
mechanism) and **OQ-23** (the maintenance window): with the names correct from the
first ``CREATE TABLE``, every boot replay is an idempotent no-op instead of a
migration that must detect which half of a rename it is in.

Invariants (verified by the stage exit gate)
--------------------------------------------
* the rename-free gate over ``services/runtime/migrations*`` counts 0 hits (the
  stage grep looks for the SQL rename keyword; this tree must not contain it, not
  even in a comment).
* Idempotent: ``IF NOT EXISTS`` everywhere, re-applied on every boot, and
  ``python -m services.runtime.migrate`` twice on a blank database is clean.
* ``TIMESTAMPTZ`` (UTC) for time, ``JSONB`` for soft config, soft delete via a
  ``status`` column — nothing is hard-deleted.
* Every CHECK has an explicit name and its value set is rendered from
  ``_status_vocab`` — one vocabulary for DDL and application validation (B-P0-2).
* **No ``archetype`` column on ``workers``** (OQ-22 / ADR-0058 §6): a worker's
  skill types come from ``job_roles.default_skill_types``.

Deliberately NOT here
---------------------
* **Seeds.** ``skill_types`` metadata is seeded from the code registry by
  ``sot_closeout``; the real organisation tree + sample job roles are T-1. A
  migration that invents organisation data would fight the real seed.
* **Monthly partitioning** of the high-write tables. ``PARTITION BY RANGE``
  requires the partition key inside every unique constraint, but
  ``worker_invocations.invocation_id`` is the PK *and* the FK target of
  ``policy_decisions``/``handoff_events``, and ``edge_jobs`` carries
  ``uq_edge_jobs_run_step`` — partitioning either today would break those keys.
  SDD 2.3 assigns partition/DETACH to the new ``services/runtime/housekeeping/``
  module; see the stage handoff for the two viable shapes.
* **Permission keys.** ``rbac_permissions`` seeds from the in-code registry
  (``services.api.permissions.PERMISSIONS``), so new v3 permissions need no DDL —
  adding a second list here would fork the single source of truth.
"""
from __future__ import annotations

import logging

from ._core_ddl_edge import EDGE
from ._core_ddl_lifecycle import ISSUES, RUNS, VERSIONS, WORKFLOWS
from ._core_ddl_workforce import INVOCATIONS, ORG, RECORDINGS, SKILLS, WORKERS

logger = logging.getLogger("agentos.runtime.migrations.agentos_core")

# The applied order IS the dependency order — do not reshuffle:
#   org_units → job_roles        (job_roles.org_unit_id → org_units.id)
#   → workers                    (workers.job_role_id / .org_unit_id)
#   → skills                     (skills.skill_type → skill_types; .org_unit_id)
#   → skill_recordings           (.skill_id → skills.id)
#   → workflows                  (.worker_id → workers; .org_unit_id → org_units)
#   → workflow_versions          (.workflow_id → workflows.id)
#   → runs / run_steps           (runs.workflow_version_id → workflow_versions.id)
#   → worker_invocations         (.run_id → runs.run_id, .worker_id → workers)
#   → issues / upgrade_proposals (issues.workflow_version_id → workflow_versions)
#   → edge_*                     (edge_jobs.run_id → runs.run_id)
POSTGRES_AGENTOS_CORE: list[str] = [
    *ORG,
    *WORKERS,
    *SKILLS,
    *RECORDINGS,
    *WORKFLOWS,
    *VERSIONS,
    *RUNS,
    *INVOCATIONS,
    *ISSUES,
    *EDGE,
]


def apply_postgres(conn) -> None:
    """Create the AgentOS core schema. Idempotent — safe on every boot replay.

    No statement is wrapped in an exception guard. That is deliberate: v2 lost a
    day to ~20 steps that swallowed their DDL errors (``EXCEPTION WHEN others THEN
    NULL``), so a lock timeout produced a green migration over an incomplete
    schema. Here a failure PROPAGATES — the boot or the deploy gate fails loud and
    the old pods stay up, which is the correct outcome for a schema this central.
    """
    with conn.cursor() as cur:
        for ddl in POSTGRES_AGENTOS_CORE:
            cur.execute(ddl)
    conn.commit()
    logger.debug("agentos_core: applied %d statements", len(POSTGRES_AGENTOS_CORE))


# Tables this module OWNS. No other migration module may CREATE or ALTER one of
# these; a test asserts that, so "just one more ALTER TABLE runs" cannot creep back
# in (B-P1-06). Later feature columns on a table listed here belong in this file.
OWNED_TABLES: tuple[str, ...] = (
    "org_units",
    "job_roles",
    "workers",
    "capabilities",
    "worker_capabilities",
    "worker_invocations",
    "skill_types",
    "skills",
    "skill_versions",
    "skill_recordings",
    "skill_recording_versions",
    "workflows",
    "workflow_versions",
    "workflow_schedules",
    "runs",
    "run_steps",
    "issues",
    "upgrade_proposals",
    "edge_devices",
    "edge_pairings",
    "edge_jobs",
    "edge_device_denylist",
    "edge_policy_packs",
)

__all__ = ["OWNED_TABLES", "POSTGRES_AGENTOS_CORE", "apply_postgres"]
