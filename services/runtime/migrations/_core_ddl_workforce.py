"""AgentOS core DDL — part 1/3: organisation, digital workforce, skills.

Statement list only. The applied ORDER + the single public entrypoint live in
``agentos_core.py`` (this split exists solely to keep every file inside the
500-LOC code-health budget, mirroring ``base_schema`` / ``_steps_core`` —
``agentos_core`` remains the ONE owner, there is no second apply path).

Naming is taken verbatim from ``contracts/naming-map.json`` (``tables`` /
``columns`` are the highest authority for DDL) and the shapes from SDD ch.2.3.
Every statement is idempotent (``IF NOT EXISTS``), timestamps are ``TIMESTAMPTZ``
(UTC), soft config is ``JSONB``, deletion is soft (a ``status`` column), and every
CHECK is NAMED and rendered from ``_status_vocab`` (B-P0-2).

Carried columns
---------------
A column that exists in v2 and is NOT renamed by the map stays, with its v2 name,
alongside the new v3 columns: the v3 code base is a fork whose readers/writers were
renamed by codemod but not restructured, so dropping a column the running code
still selects would be a silent-wrong at the DB↔code boundary. ``columns_dropped``
in the map lists exactly ONE drop — ``agents.archetype`` — and it is honoured:
**there is no ``archetype`` column on ``workers``** (OQ-22 / ADR-0058 §6); a
worker's skill types are derived from ``job_roles.default_skill_types`` and from the
``skill_refs`` of the workflows it owns.
"""
from __future__ import annotations

from ._fk import Fk
from ._status_vocab import check_clause as _chk
from .worker_persona_per_tenant import CREATE_PER_TENANT_INDEX

# ── Real organisation tree (replaces v2's flat, global-PK ``departments``) ────
# fact-fix #7: v2 ``departments.slug`` is a GLOBAL primary key with no tenant, so a
# parent link could not be added to it without making the tree global too. v3 keys
# on an opaque id, scopes the slug per tenant and carries the parent link.
# Carried from v2 ``departments`` (``departments_store`` still selects them):
# domain / domain_filters / icon / display_order / enabled.
ORG: list[str] = [
    f"""
    CREATE TABLE IF NOT EXISTS org_units (
        id             TEXT PRIMARY KEY,                       -- 'ou_' + hex
        tenant_id      TEXT NOT NULL,
        slug           TEXT NOT NULL,                          -- kebab-case, unique WITHIN a tenant
        name           TEXT NOT NULL,
        parent_id      TEXT REFERENCES org_units(id),
        kind           TEXT NOT NULL DEFAULT 'unit'
                       {_chk('org_units', 'kind')},
        head_sub       TEXT,                                   -- Keycloak sub, never a username
        hrm_code       TEXT,
        domain         TEXT NOT NULL DEFAULT 'general',        -- governing vertical (carried)
        domain_filters JSONB NOT NULL DEFAULT '[]',            -- carried
        icon           TEXT NOT NULL DEFAULT '',               -- carried
        display_order  INTEGER NOT NULL DEFAULT 100,           -- carried
        enabled        BOOLEAN NOT NULL DEFAULT TRUE,          -- carried
        created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_org_units_tenant_slug UNIQUE (tenant_id, slug)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_org_units_parent ON org_units(tenant_id, parent_id)",
    "CREATE INDEX IF NOT EXISTS idx_org_units_domain ON org_units(domain)",
    # ── Job roles — the replacement for a worker-level ``archetype`` column ───
    """
    CREATE TABLE IF NOT EXISTS job_roles (
        id                  TEXT PRIMARY KEY,
        tenant_id           TEXT NOT NULL,
        org_unit_id         TEXT REFERENCES org_units(id),
        name                TEXT NOT NULL,
        description         TEXT NOT NULL DEFAULT '',
        default_skill_types JSONB NOT NULL DEFAULT '[]',
        default_delegation_level INTEGER NOT NULL DEFAULT 1
                            CONSTRAINT chk_job_roles_level
                            CHECK (default_delegation_level BETWEEN 0 AND 5),
        persona_voice       JSONB NOT NULL DEFAULT '{}',
        created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_job_roles_tenant_name UNIQUE (tenant_id, name)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_job_roles_tenant_unit ON job_roles(tenant_id, org_unit_id)",
]


# ── Digital workers (v2 ``agents``) ──────────────────────────────────────────
# ``tenant_id``/``owner_sub``-style columns that the carried writers do not supply
# are created NOT NULL DEFAULT '' (the carried pattern). For ``workers`` /
# ``worker_capabilities`` (and ``org_units``, run/workflow children, ``audit_events``)
# that default is DROPPED and ``CHECK (tenant_id <> '')`` added by migration
# ``tenant_id_not_blank`` (TD-1207): '' is never a tenant; writers stamp one.
#
# ``visibility`` defaults to 'personal', NOT the 'shared' written in SDD ch.2.3:
# 'shared' is not a member of that column's own CHECK set, so every INSERT that
# omitted visibility would violate the constraint (caught by the blank-DB migrate
# run — the governance sentinel row failed on it). 'personal' is the least-
# privilege choice, matches ``skills``/``workflows``, and matches the SDD's own
# ``POST /workers`` contract ("personal: owner = caller").
WORKERS: list[str] = [
    f"""
    CREATE TABLE IF NOT EXISTS workers (
        worker_id     TEXT PRIMARY KEY,                        -- new ids: 'wk_' + hex
        tenant_id     TEXT NOT NULL DEFAULT '',
        display_name  VARCHAR(128) NOT NULL DEFAULT '',        -- persona "An X"; a SKILL never carries a person's name
        job_role_id   TEXT REFERENCES job_roles(id),
        org_unit_id   TEXT REFERENCES org_units(id),
        owner_sub     TEXT,                                    -- Keycloak sub, never a username
        manager_sub   TEXT,
        visibility    TEXT NOT NULL DEFAULT 'personal'
                      {_chk('workers', 'visibility')},
        workplace     TEXT NOT NULL DEFAULT 'cluster'
                      {_chk('workers', 'workplace')},
        delegation_level INTEGER NOT NULL DEFAULT 1
                      CONSTRAINT chk_workers_level CHECK (delegation_level BETWEEN 0 AND 5),
        status        TEXT NOT NULL DEFAULT 'active'
                      {_chk('workers', 'status')},
        owner_role    TEXT NOT NULL DEFAULT '',                -- carried
        version       VARCHAR(16) NOT NULL DEFAULT '0.1.0',    -- carried
        risk_level    VARCHAR(16) NOT NULL DEFAULT 'normal',   -- carried
        config_json   JSONB DEFAULT '{{}}',                    -- carried
        description   TEXT DEFAULT '',                         -- carried
        retry_policy  JSONB DEFAULT NULL,                      -- carried
        created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # NOTE: deliberately NO ``archetype`` column and therefore no
    # ``idx_workers_archetype`` (the v2 index on it is not recreated).
    "CREATE INDEX IF NOT EXISTS idx_workers_tenant_unit_status "
    "ON workers(tenant_id, org_unit_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_workers_status ON workers(status)",
    "CREATE INDEX IF NOT EXISTS idx_workers_job_role ON workers(job_role_id)",
    # Case-insensitive persona uniqueness PER TENANT; '' (unnamed/sentinel) may repeat.
    # Single owner of the text: migrations/worker_persona_per_tenant (OQ-1b), which
    # also drops the old GLOBAL ``uq_workers_display_name_ci`` on existing databases.
    CREATE_PER_TENANT_INDEX,
    # ── Capability catalog + grants ──────────────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS capabilities (
        name              TEXT PRIMARY KEY,
        description       TEXT NOT NULL DEFAULT '',
        schema_input_ref  TEXT,
        schema_output_ref TEXT,
        risk_level        VARCHAR(16) NOT NULL DEFAULT 'normal'
    )
    """,
    # map: agent_capabilities → worker_capabilities, .capability_name → .capability.
    # ``granted_by``/``tenant_id`` default to '' so the carried registry writer
    # (worker_id, capability, priority) still succeeds; ``priority`` is carried.
    """
    CREATE TABLE IF NOT EXISTS worker_capabilities (
        worker_id  TEXT NOT NULL REFERENCES workers(worker_id),
        capability TEXT NOT NULL REFERENCES capabilities(name),
        tenant_id  TEXT NOT NULL DEFAULT '',
        priority   INTEGER NOT NULL DEFAULT 0,
        granted_by TEXT NOT NULL DEFAULT '',
        granted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (worker_id, capability)
    )
    """,
    # FK-lookup index: the PK covers worker_id-prefixed lookups, but ``capability``
    # (the 2nd FK) would otherwise seq-scan on "which workers have capability X".
    "CREATE INDEX IF NOT EXISTS idx_worker_capabilities_capability "
    "ON worker_capabilities(capability)",
]


# ``run_id`` → runs is an AUDIT reference: ON DELETE SET NULL, so the invocation row
# outlives the run it belonged to (TD-0386 — declared here, by the owner, instead of
# the deleted conditional ``audit_core_fk`` step).
WI_RUN_FK = Fk("worker_invocations_run_id_fkey", "worker_invocations", "run_id",
               "runs(run_id)", "SET NULL")

# Applied AFTER ``RUNS`` (see ``agentos_core``) because ``run_id`` references it.
INVOCATIONS: list[str] = [
    # ── Skill-call audit (v2 ``agent_invocations``) ───────────────────────────
    # fact-fix #6: ``tenant_id`` exists from the first CREATE, not bolted on later.
    # PK stays the carried TEXT ``invocation_id``: every writer upserts with
    # ``ON CONFLICT (invocation_id)`` and ``policy_decisions``/``handoff_events``
    # reference it, so SDD's ``id BIGSERIAL`` sketch is not applicable here.
    # ``worker_id`` is NOT NULL + FK per SDD/ADR-0058 — every invocation belongs to
    # a worker that exists in the roster (v2's nullable TD-0154 escape hatch is NOT
    # ported; see the handoff boundary note).
    f"""
    CREATE TABLE IF NOT EXISTS worker_invocations (
        invocation_id TEXT PRIMARY KEY,
        tenant_id     TEXT NOT NULL DEFAULT '',
        worker_id     TEXT NOT NULL REFERENCES workers(worker_id),
        skill_id      TEXT,                                    -- worker+skill pair (ADR-0058 §7d)
        run_id        TEXT {WI_RUN_FK.inline()},
        step_id       TEXT,
        task_id       TEXT,                                    -- carried
        attempt       INTEGER NOT NULL DEFAULT 1,              -- carried
        status        TEXT NOT NULL DEFAULT 'running'
                      {_chk('worker_invocations', 'status')},
        latency_ms    INTEGER,
        input_hash    TEXT,                                    -- carried
        output_hash   TEXT,                                    -- carried
        output_json   TEXT,                                    -- carried (real output, not a {{_cached}} sentinel)
        correlation_id TEXT,                                   -- carried
        display_name_at_decision TEXT NOT NULL DEFAULT '',     -- carried
        domain        TEXT,                                    -- carried (cross-domain swimlane)
        error_code    TEXT,                                    -- carried
        started_at    TIMESTAMPTZ,
        finished_at   TIMESTAMPTZ,
        created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_worker_invocations_tenant_time "
    "ON worker_invocations(tenant_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_worker_invocations_run ON worker_invocations(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_worker_invocations_worker ON worker_invocations(worker_id)",
    "CREATE INDEX IF NOT EXISTS idx_worker_invocations_correlation "
    "ON worker_invocations(correlation_id)",
    "CREATE INDEX IF NOT EXISTS idx_worker_invocations_domain "
    "ON worker_invocations(run_id, domain)",
    "CREATE INDEX IF NOT EXISTS idx_worker_invocations_tenant ON worker_invocations(tenant_id)",
    WI_RUN_FK.ensure(),
]


# ── Skills: independent, versioned entities (v2 had only in-definition nodes) ──
SKILLS: list[str] = [
    # Approved skill TYPES are persisted (v2 kept approved proposals in RAM only,
    # so a restart lost them). ``tenant_id`` NULL = platform-wide (the 14 built-ins).
    # Carried from v2 ``agent_archetypes``: label/label_en/delegation_level/
    # default_tools/enabled/updated_by (``skill_type_store`` overlays them as SoT).
    f"""
    CREATE TABLE IF NOT EXISTS skill_types (
        type_id          TEXT PRIMARY KEY,
        tenant_id        TEXT,
        spec_json        JSONB NOT NULL DEFAULT '{{}}',
        origin           TEXT NOT NULL DEFAULT 'builtin'
                         {_chk('skill_types', 'origin')},
        approved_by      TEXT,
        approved_at      TIMESTAMPTZ,
        label            TEXT NOT NULL DEFAULT '',             -- carried
        label_en         TEXT NOT NULL DEFAULT '',             -- carried
        delegation_level INTEGER NOT NULL DEFAULT 0,           -- carried
        default_tools    JSONB NOT NULL DEFAULT '[]',          -- carried
        enabled          BOOLEAN NOT NULL DEFAULT TRUE,        -- carried
        updated_by       TEXT NOT NULL DEFAULT 'seed',         -- carried
        created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_skill_types_tenant ON skill_types(tenant_id)",
    f"""
    CREATE TABLE IF NOT EXISTS skills (
        id          TEXT PRIMARY KEY,
        tenant_id   TEXT NOT NULL,
        skill_type  TEXT NOT NULL REFERENCES skill_types(type_id),
        name        TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        owner_sub   TEXT NOT NULL DEFAULT '',
        org_unit_id TEXT REFERENCES org_units(id),
        visibility  TEXT NOT NULL DEFAULT 'personal'
                    {_chk('skills', 'visibility')},
        status      TEXT NOT NULL DEFAULT 'draft'
                    {_chk('skills', 'status')},
        current_version_id  TEXT,
        replaced_by         TEXT REFERENCES skills(id),
        based_on            TEXT,
        forked_from_version TEXT,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_skills_tenant_status ON skills(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_skills_type ON skills(skill_type)",
    "CREATE INDEX IF NOT EXISTS idx_skills_org_unit ON skills(tenant_id, org_unit_id)",
    """
    CREATE TABLE IF NOT EXISTS skill_versions (
        id              TEXT PRIMARY KEY,
        skill_id        TEXT NOT NULL REFERENCES skills(id),
        tenant_id       TEXT NOT NULL,
        version         TEXT NOT NULL,
        spec_json       JSONB NOT NULL,
        definition_hash TEXT NOT NULL,
        gate_signature  TEXT,
        changelog       TEXT NOT NULL DEFAULT '',
        published_by    TEXT NOT NULL DEFAULT '',
        published_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_skill_versions UNIQUE (skill_id, version)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_skill_versions_skill ON skill_versions(skill_id)",
]


# ── Taught browser steps: they belong to a SKILL, never to a worker ──────────
# v2 ``agent_recordings`` → ``skill_recordings`` (map ``tables``), ``agent_id`` →
# ``skill_id`` (map ``columns``). The PK stays the carried ``id`` because the map
# does NOT rename it and every carried reader/writer selects by ``id``.
# ``skill_id`` is nullable: Portal-v2 teaches a recording against a SOURCE before
# the owning skill exists, reconciled later (the owner CHECK below encodes that).
RECORDINGS: list[str] = [
    f"""
    CREATE TABLE IF NOT EXISTS skill_recordings (
        id                   TEXT PRIMARY KEY,
        skill_id             TEXT REFERENCES skills(id) ON DELETE CASCADE,
        tenant_id            TEXT NOT NULL,
        name                 TEXT NOT NULL DEFAULT '',
        version              INTEGER NOT NULL,
        current_version      INTEGER NOT NULL DEFAULT 1,
        recorded_steps       JSONB NOT NULL,
        recorded_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        recorded_by          TEXT NOT NULL,
        created_by           TEXT NOT NULL DEFAULT '',
        status               TEXT NOT NULL DEFAULT 'draft'
                             {_chk('skill_recordings', 'status')},
        test_result          JSONB,
        parent_recording_id  TEXT REFERENCES skill_recordings(id),
        session_phase_end    INTEGER,
        session_ref          TEXT,
        team_session_id      TEXT,
        source_key           TEXT,
        target_url           TEXT,
        dynamic_param_config JSONB NOT NULL DEFAULT '[]'::jsonb,
        effect               TEXT {_chk('skill_recordings', 'effect')},
        created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_skill_recordings_skill_version UNIQUE (skill_id, version),
        CONSTRAINT chk_skill_recordings_owner
            CHECK (skill_id IS NOT NULL
                   OR (team_session_id IS NOT NULL AND source_key IS NOT NULL))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_skill_recordings_skill "
    "ON skill_recordings(skill_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_skill_recordings_tenant ON skill_recordings(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_skill_recordings_session "
    "ON skill_recordings(skill_id, session_ref)",
    "CREATE INDEX IF NOT EXISTS idx_skill_recordings_draft_source "
    "ON skill_recordings(tenant_id, team_session_id, source_key)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_skill_recordings_draft_source_version "
    "ON skill_recordings(tenant_id, team_session_id, source_key, version) "
    "WHERE skill_id IS NULL",
    # Copy-on-write history: an ACTIVE recording is never edited in place (T-31).
    """
    CREATE TABLE IF NOT EXISTS skill_recording_versions (
        id           TEXT PRIMARY KEY,
        recording_id TEXT NOT NULL REFERENCES skill_recordings(id),
        tenant_id    TEXT NOT NULL,
        version      INTEGER NOT NULL,
        steps_json   JSONB NOT NULL,
        steps_hash   TEXT NOT NULL,
        created_by   TEXT NOT NULL DEFAULT '',
        created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_skill_recording_versions UNIQUE (recording_id, version)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_skill_recording_versions_rec "
    "ON skill_recording_versions(recording_id, version DESC)",
]

__all__ = ["INVOCATIONS", "ORG", "RECORDINGS", "SKILLS", "WI_RUN_FK", "WORKERS"]
