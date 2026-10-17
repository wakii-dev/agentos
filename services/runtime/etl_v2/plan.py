"""The ETL plan: every entity as **data**, so one engine moves all five groups.

Why a registry instead of five functions
========================================
rules §0/§3: a use case that needs its own code path is a generic gap. A
``migrate_workflows()`` / ``migrate_kb()`` / ``migrate_runs()`` shape would put five
copies of "read, translate, upsert, count, checksum" in the tree, and a sixth group
would add a sixth copy. Here each group is a row in :data:`PLAN` and
:mod:`services.runtime.etl_v2.engine` is the only code that moves data — so
idempotency, the reconciliation and the status audit are implemented once and are
impossible for a new entity to skip.

Order is dependency order (same convention as ``migrations/agentos_core.py``): a
parent is listed before anything that references it, because the engine honours the
list order and the destination FKs are real.

Provenance of every column list below
-------------------------------------
Both sides were introspected, not read off the DDL text: a v2 database migrated from
a detached worktree at commit ``54d9eed`` (the v2 import point) and a v3 database
migrated with ``services.runtime.migrate``. That is why, for example, ``agents`` has
no ``tenant_id`` here (v2 never added one) and why the ``kb_*`` maps are near-1:1
(the knowledge schema crossed over unchanged apart from ``embedding``).

What is deliberately NOT derived here
-------------------------------------
* ``workers.job_role_id`` stays NULL. ``job_roles`` is seeded by T-1 (the real
  organisation tree) and the naming map only says ``agents.archetype`` is *read* to
  infer a job role — inventing ``job_roles`` rows from an archetype string would both
  violate that FK and fabricate organisation data the business never approved.
* ``workflow_versions.definition_hash`` keeps its v3 default (``''``). The DDL
  comment defines it as ``sha256(canonical_json(definition))`` but nothing in v3
  computes it yet (T-26 owns version pinning); inventing a canonicalisation here
  would produce a hash that disagrees with the one T-26 later adopts.
* ``kb_chunk.embedding`` / ``kb_faq.embedding`` are not carried: the vector dimension
  is a property of the serving model, so v3 re-embeds (ADR-0069 §4). The chunk COUNT
  is reconciled, which is what the ADR asks for.

Both are post-ETL steps in ``docs/runbook/etl-v2-to-v3.md``.
"""
from __future__ import annotations

from services.runtime.etl_v2.plan_knowledge import KNOWLEDGE, RUNS
from services.runtime.etl_v2.plan_knowledge_derived import KNOWLEDGE_DERIVED
from services.runtime.etl_v2.plan_workforce import IDENTITY, RECORDINGS, WORKFLOWS
from services.runtime.etl_v2.spec import DEFAULT_TENANT, TENANT_MERGE, DerivedId, EntitySpec

#: The whole plan, in dependency order (a parent before anything referencing it).
PLAN: tuple[EntitySpec, ...] = IDENTITY + WORKFLOWS + RECORDINGS + KNOWLEDGE + KNOWLEDGE_DERIVED + RUNS

#: Group → entities, for ``--group`` selection and the report layout.
GROUPS: tuple[str, ...] = ("identity", "workflows", "recordings", "knowledge", "runs")

def specs_for(groups: tuple[str, ...] | None = None) -> tuple[EntitySpec, ...]:
    """Plan entries for the requested groups, keeping dependency order."""
    if not groups:
        return PLAN
    unknown = sorted(set(groups) - set(GROUPS))
    if unknown:
        raise ValueError(f"unknown ETL group(s) {unknown}; valid groups: {list(GROUPS)}")
    wanted = set(groups)
    return tuple(s for s in PLAN if s.group in wanted)


def spec_by_entity(entity: str) -> EntitySpec:
    """One plan entry by entity name. Raises on an unknown entity (no silent None)."""
    for spec in PLAN:
        if spec.entity == entity:
            return spec
    raise ValueError(f"unknown ETL entity {entity!r}; known: {[s.entity for s in PLAN]}")


__all__ = [
    "DEFAULT_TENANT",
    "GROUPS",
    "PLAN",
    "TENANT_MERGE",
    "DerivedId",
    "EntitySpec",
    "spec_by_entity",
    "specs_for",
]
