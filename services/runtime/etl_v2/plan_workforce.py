"""Plan rows for the workforce half: identity · workflows · recordings.

Data only — the vocabulary is :mod:`services.runtime.etl_v2.spec` and the engine is
:mod:`services.runtime.etl_v2.engine`. Split from ``plan.py`` for the file-size
budget (rules §6.2); ``plan.py`` assembles this module and ``plan_knowledge`` into
the ONE plan. Column lists were introspected from a migrated v2 database (worktree
at ``54d9eed``) against a migrated v3 database — see ``plan.py`` for the provenance
and for what is deliberately not derived.
"""
from __future__ import annotations

from services.runtime.etl_v2.naming import value_map
from services.runtime.etl_v2.spec import DEFAULT_TENANT, TENANT_MERGE, DerivedId, EntitySpec
from services.runtime.etl_v2.workflow_scope import USED_BY_KEPT_WORKFLOW

#: v2 ``workflows.status`` vocabulary is (draft, active, archived); v3 is
#: (draft, tested, published, deprecated, archived). The translation is declared in
#: ``contracts/naming-map.json::enum_values`` and re-asserted by
#: :func:`services.runtime.etl_v2.naming.verify_plan_against_contract`.
ACTIVE_TO_PUBLISHED = {"active": "published"}

#: Built-in worker ids v3 renamed in code (ADR-0058 vocabulary; the v3 seed lives in
#: ``workers/bootstrap_finance.py``). Declared ONCE in ``contracts/naming-map.json::
#: enum_values`` and read from there, then applied to every column that carries a v2
#: agent id — otherwise the v2 row arrives as a second worker with the same display
#: name and hits ``uq_workers_display_name_ci`` (v3 CI, 2026-10-22).
WORKER_ID_RENAMES = value_map("workers", "worker_id")

#: v2's own seeder stamped ``'seed'`` on its rows; in v3 that value means "owned by the
#: v3 boot seed", which then rewrites the row. A migrated row keeps its provenance under
#: a name no v3 seed claims (``naming-map.json::enum_values``, v3 CI 2026-10-22).
V2_SEED_CREATED_BY = value_map("workflows", "created_by")
V2_SEED_PUBLISHED_BY = value_map("workflow_versions", "published_by")

TS = {"created_at": "created_at", "updated_at": "updated_at"}

# ── Group 1: identity — tenant · org unit · digital worker · user→role ──────
IDENTITY: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="tenants",
        group="identity",
        src_table="tenants",
        dst_table="tenants",
        key=("slug",),
        column_map={"slug": "slug", "display_name": "display_name", "status": "status"},
        optional_column_map={
            "sub_label": "sub_label",
            "logo": "logo",
            "brand_color": "brand_color",
            "timezone": "timezone",
            **TS,
        },
        # The merge happens on the PK: a legacy 'ho' row collapses into 'frt'. The
        # reconciliation counts DISTINCT TRANSLATED keys, so the fold is expected
        # arithmetic rather than a "missing row".
        value_maps={"slug": TENANT_MERGE},
        # v2 gained the column with its own ADR-0074 port; v3 seeds the same read-side
        # hierarchy once (migrations/tenants.py) and owns it from then on (/admin/tenants).
        # Carrying it would let a v2 edit overwrite v3's admin-owned KB read scope — a
        # change the ETL must not make on its own (the v2 values equal v3's seed today).
        dropped_columns={
            "parent_slug": "v3 owns the read-side tenant hierarchy (ADR-0074 seed + "
            "/admin/tenants, TD-0455 #5); a v2 value must not overwrite an admin's "
            "v3 decision",
        },
        watermark_column="updated_at",
        notes="ADR-0062 §1 as decided by B 2026-10-22 (TD-1202): frt and ho are one "
        "head office, canonical slug 'frt'; no 'ho' tenant is ever created.",
    ),
    EntitySpec(
        entity="domains",
        group="identity",
        src_table="domains",
        dst_table="domains",
        key=("slug",),
        column_map={"slug": "slug", "name": "name"},
        optional_column_map={
            "vertical": "vertical",
            "owner_role": "owner_role",
            "default_approver_role": "default_approver_role",
            "status": "status",
            "template_ids": "template_ids",
            "keywords": "keywords",
            **TS,
        },
        watermark_column="updated_at",
        notes="Reference data, carried unchanged. Must land before "
        "user_domain_assignments: domain_id REFERENCES domains(slug).",
    ),
    EntitySpec(
        entity="org_units",
        group="identity",
        src_table="departments",
        dst_table="org_units",
        key=("id",),
        column_map={"slug": "slug", "name": "name"},
        optional_column_map={
            "domain": "domain",
            "domain_filters": "domain_filters",
            "icon": "icon",
            "display_order": "display_order",
            "enabled": "enabled",
            **TS,
        },
        constants={"tenant_id": DEFAULT_TENANT, "kind": "unit"},
        derived_id=DerivedId(column="id", prefix="ou_", parts=("slug",)),
        watermark_column="updated_at",
        notes="v2 departments(slug PK) → v3 org_units(id PK); v2 has no tenant column "
        "at all. 'kind' takes the v3 default 'unit' — the division/department shape is "
        "T-1's org tree, not the ETL's to invent.",
    ),
    EntitySpec(
        entity="workers",
        group="identity",
        src_table="agents",
        dst_table="workers",
        key=("worker_id",),
        column_map={"agent_id": "worker_id", "status": "status"},
        optional_column_map={
            "display_name": "display_name",
            "owner_role": "owner_role",
            "version": "version",
            "risk_level": "risk_level",
            "config_json": "config_json",
            "description": "description",
            "retry_policy": "retry_policy",
            "created_at": "created_at",
        },
        # TD-1202 (B 2026-10-22): the tenant of the v2 workflows that use this agent;
        # unused or used by several tenants → head office, the latter reported by id.
        tenant_from_usage="agent_id",
        value_maps={"worker_id": WORKER_ID_RENAMES},
        # v3's persona naming rule (the registry's own check): a carried v2 name such as
        # "Report Frt" made the registry SKIP the row at boot (v3 CI 2026-10-22).
        transforms={"display_name": "v3_persona_display_name"},
        watermark_column="updated_at",
        notes="agents.archetype is READ (to infer a job role later) and deliberately "
        "NOT written — naming-map::columns_dropped, OQ-22 / ADR-0058 §6. "
        "updated_at is NOT carried: v3 owns it through BEFORE UPDATE trigger "
        "trg_workers_updated_at (set_updated_at), so a carried value would be "
        "overwritten on any later pass and make the checksum unstable.",
    ),
    EntitySpec(
        entity="user_domain_assignments",
        group="identity",
        src_table="user_domain_assignments",
        dst_table="user_domain_assignments",
        key=("username", "tenant_id", "domain_id", "skill_type"),
        column_map={
            "username": "username",
            "tenant_id": "tenant_id",
            "domain_id": "domain_id",
            "archetype": "skill_type",
        },
        optional_column_map={"created_by": "created_by", "created_at": "created_at"},
        value_maps={"tenant_id": TENANT_MERGE},
        watermark_column="created_at",
        notes="The user→role grant. archetype → skill_type per naming map. A legacy 'ho' "
        "merge can fold two grants of the same (user, domain, skill_type) into one.",
    ),
)

# ── Group 2: workflows + immutable versions ─────────────────────────────────
WORKFLOWS: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="workflows",
        group="workflows",
        src_table="workflows",
        dst_table="workflows",
        key=("id",),
        column_map={"id": "id", "name": "name", "status": "status"},
        optional_column_map={
            "description": "description",
            "domain": "domain",
            "owner_role": "owner_role",
            "version": "version",
            "definition_json": "definition_json",
            "based_on": "based_on",
            "created_by": "created_by",
            "tenant_id": "tenant_id",
            "published_at": "published_at",
            "activated_by_session": "activated_by_session",
            **TS,
        },
        value_maps={"status": ACTIVE_TO_PUBLISHED, "tenant_id": TENANT_MERGE,
                    "created_by": V2_SEED_CREATED_BY},
        # TD-1206: only workflows the ONE v2 converter accepts cross, with the converted
        # definition; the rest are dropped and listed in the report (workflow_scope).
        where="id = ANY(%(kept_workflows)s)",
        transforms={"definition_json": "converted_workflow_definition"},
        dropped_columns={
            "input_count": "GENERATED in v3 (from definition_json)",
            "step_count": "GENERATED in v3 (from definition_json)",
        },
        watermark_column="updated_at",
        notes="input_count / step_count are GENERATED in v3 — never written.",
    ),
    EntitySpec(
        entity="workflow_versions",
        group="workflows",
        src_table="workflow_versions",
        dst_table="workflow_versions",
        key=("id",),
        column_map={"id": "id", "workflow_id": "workflow_id", "version": "version"},
        optional_column_map={
            "definition_json": "definition_json",
            "published_by": "published_by",
            "published_at": "published_at",
            "changelog": "changelog",
        },
        # v2 workflow_versions has no tenant column while v3's is NOT NULL; the
        # version inherits its parent workflow's tenant instead of landing blank
        # (a blank tenant_id is invisible to every tenant-scoped v3 query).
        select_exprs={
            "tenant_id": "(SELECT w.tenant_id FROM workflows w WHERE w.id = s.workflow_id)"
        },
        value_maps={"tenant_id": TENANT_MERGE, "published_by": V2_SEED_PUBLISHED_BY},
        null_fill={"tenant_id": DEFAULT_TENANT},
        # TD-1206: versions of crossing workflows only, converted by the same converter;
        # a label v3 already uses for another definition is appended after, not overwritten.
        where="id = ANY(%(kept_versions)s)",
        transforms={"definition_json": "converted_version_definition",
                    "version": "appended_version_label"},
        watermark_column="published_at",
        notes="Version history is kept whole (ADR-0069 §4) — no window applies. v3 "
        "guards the table with BEFORE UPDATE trigger workflow_versions_immutable: a "
        "re-run with an UNCHANGED definition is a no-op, and a source definition that "
        "changed under a published version raises instead of being overwritten.",
    ),
)

# ── Group 3: taught recordings (+ the skill they belong to) ─────────────────
RECORDINGS: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="skills",
        group="recordings",
        src_table="agents",
        dst_table="skills",
        key=("id",),
        column_map={"agent_id": "id", "archetype": "skill_type", "status": "status"},
        optional_column_map={
            "display_name": "name",
            "description": "description",
            **TS,
        },
        tenant_from_usage="agent_id",  # same rule as workers (TD-1202)
        value_maps={"status": ACTIVE_TO_PUBLISHED, "id": WORKER_ID_RENAMES},
        # Big-bang (spec v3-v2-parity, B 2026-10-17): v2 put a persona on every DAG
        # node, so a 1→1 projection of all agents would import one "skill" per old
        # persona. Only agents that OWN a taught recording are real reusable skills
        # (system connectors: report portals, CQT, Inside…); the rest are rebuilt as
        # skills inside each workflow by the pack importer (workforce_seed/v2_import).
        where="agent_id IN (SELECT agent_id FROM agent_recordings WHERE COALESCE(agent_id, '') <> '') "
        "AND " + USED_BY_KEPT_WORKFLOW.format(col="agent_id"),
        watermark_column="updated_at",
        contract_table_override=(
            "The plan's ONE 1→2 projection: the naming map renames the v2 table to "
            "'workers', which this plan does in the 'workers' entity. The same source "
            "row is ALSO the DAG node a recording hangs off, which v3 models as a "
            "separate 'skills' table — a projection the contract's table map (a "
            "rename table) cannot express. Verified: agent_recordings.agent_id → "
            "skill_id in the map only resolves because this projection carries the "
            "same id as skills.id."
        ),
        contract_overrides={
            "agent_id": (
                "One v2 table, two v3 meanings (naming map §disambiguation): a v2 "
                "'agent' row is BOTH a roster identity (→ workers.worker_id, the "
                "contract's mapping) AND the DAG node a recording hangs off "
                "(→ skills.id). The contract models column renames, not a 1→2 table "
                "projection; agent_recordings.agent_id → skill_id only resolves "
                "because this projection carries the same id."
            ),
            "archetype": (
                "columns_dropped forbids archetype on WORKERS. On skills it is the "
                "required skill_type FK (skills.skill_type → skill_types.type_id)."
            ),
            "display_name": (
                "A skill never carries a person's name (DDL comment on "
                "workers.display_name); it is reused only as the skill's label."
            ),
        },
        notes="Projection so skill_recordings.skill_id has a parent row. "
        "status carries the same active→published translation as workflows.status "
        "(same v3 vocabulary); leaving every migrated skill at the v3 default 'draft' "
        "would make its carried recordings unusable at cutover. "
        "skills.skill_type is an FK to skill_types(type_id) — an archetype absent "
        "from the v3 seed fails loud here, by design (runbook has the preflight query).",
    ),
    EntitySpec(
        entity="skill_recordings",
        group="recordings",
        src_table="agent_recordings",
        dst_table="skill_recordings",
        key=("id",),
        # A recording with no owning node cannot be replayed by anything (v2 had no FK).
        where="COALESCE(agent_id, '') <> '' AND " + USED_BY_KEPT_WORKFLOW.format(col="agent_id"),
        column_map={
            "id": "id",
            "agent_id": "skill_id",
            "tenant_id": "tenant_id",
            "version": "version",
            "recorded_steps": "recorded_steps",
            "recorded_by": "recorded_by",
            "status": "status",
        },
        optional_column_map={
            "recorded_at": "recorded_at",
            "test_result": "test_result",
            "parent_recording_id": "parent_recording_id",
            "session_phase_end": "session_phase_end",
            "session_ref": "session_ref",
            "team_session_id": "team_session_id",
            "source_key": "source_key",
            "target_url": "target_url",
            "dynamic_param_config": "dynamic_param_config",
        },
        value_maps={"tenant_id": TENANT_MERGE, "skill_id": WORKER_ID_RENAMES},
        object_keys={"source_key": None},  # artifact copied by objects.py, key verbatim
        watermark_column="recorded_at",
        notes="Artifacts on the object store are copied by source_key — objects.py.",
    ),
)

