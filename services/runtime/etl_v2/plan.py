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
Both are post-ETL steps in ``docs/runbook/etl-v2-to-v3.md``.

Vectors (kb-v2-port R-28, supersedes the ADR-0069 §4 "re-embed" default): v2 and v3
serve the same e5-base model, revision and 768 dims, so ``kb_chunk`` / ``kb_faq`` /
``kb_intent_example`` / ``kb_faq_variant`` vectors ARE carried and
``reembed --check`` gates them after the pass (runbook). If the embedding bake-off
picks another model, the full ``reembed`` path applies instead.

Every source column is mapped or declared in ``dropped_columns``, and every v2
``kb_*`` / ``guard_*`` table is planned or in ``plan_knowledge_v2.NOT_MIGRATED``
(R-25, enforced by :mod:`services.runtime.etl_v2.coverage` before any write).
"""
from __future__ import annotations

from services.runtime.etl_v2.plan_knowledge import KNOWLEDGE, RUNS
from services.runtime.etl_v2.plan_knowledge_derived import KNOWLEDGE_DERIVED, KNOWLEDGE_LINKS
from services.runtime.etl_v2.plan_knowledge_v2 import GUARD, KB_CHAT, KB_PREREQ, KB_V2_ONLY
from services.runtime.etl_v2.plan_workforce import IDENTITY, RECORDINGS, WORKFLOWS
from services.runtime.etl_v2.spec import DEFAULT_TENANT, TENANT_MERGE, DerivedId, EntitySpec
from services.runtime.etl_v2.value_map_check import check_value_maps

#: The whole plan, in dependency order (a parent before anything referencing it).
PLAN: tuple[EntitySpec, ...] = (
    IDENTITY + WORKFLOWS + RECORDINGS
    + KB_PREREQ + KNOWLEDGE + KNOWLEDGE_DERIVED + KB_V2_ONLY + KB_CHAT + KNOWLEDGE_LINKS
    + GUARD
    + RUNS
)
check_value_maps(PLAN)  # R-8: a translation into a state v3 lacks stops the ETL here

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
