"""AgentOS core DDL — part 2/3: workflows, immutable versions, the shift record,
report-an-error and upgrade proposals.

Statement list only; order + entrypoint live in ``agentos_core.py``.

Closes two review findings:

* **B-P1-06 — one owner for the shift record.** In v2, four different chapters each
  ``ALTER TABLE runs`` / ``run_steps`` in their own way (tenant backfill, workflow
  FK, unique key, io/log columns), so the real shape of a run was spread over five
  modules and a fresh database needed two passes to converge. Here ``runs`` and
  ``run_steps`` are created ONCE, complete, with the machine-execution facts
  (``device_id`` / ``edge_job_id``) as TYPED COLUMNS — never stuffed into
  ``log_json``.
* **B-P0-2 / fact-fix #1, #3 — explicit constraint names, full value sets.** No
  ``DROP CONSTRAINT IF EXISTS workflows_status_check`` guessing a name that never
  existed; v2's real name was ``chk_workflows_status`` over
  ``draft · active · archived``. v3 declares ``chk_workflows_status`` inline over
  the v3 lifecycle vocabulary (``_status_vocab``), and the ETL maps the v2
  ``'active'`` to ``'published'`` with a count.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk

# ── Workflows ────────────────────────────────────────────────────────────────
# Carried from v2 (``store``/``routes_workflows``/``workflow.py`` still read them):
# version, owner_role, definition_json, based_on, created_by, input_count,
# step_count. v3 adds ownership (worker_id/owner_sub/org_unit_id/visibility),
# lineage (current_version_id/replaced_by/forked_from_version) and the ad-hoc
# ``run_skill`` escape hatch (ephemeral/expires_at, ch.3).
WORKFLOWS: list[str] = [
    f"""
    CREATE TABLE IF NOT EXISTS workflows (
        id          TEXT PRIMARY KEY,
        tenant_id   TEXT,
        name        TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        domain      TEXT NOT NULL DEFAULT '',
        owner_sub   TEXT NOT NULL DEFAULT '',
        worker_id   TEXT REFERENCES workers(worker_id),     -- the digital worker that owns it (ADR-0058)
        org_unit_id TEXT REFERENCES org_units(id),
        visibility  TEXT NOT NULL DEFAULT 'personal'
                    {_chk('workflows', 'visibility')},
        status      TEXT NOT NULL DEFAULT 'draft'
                    {_chk('workflows', 'status')},
        current_version_id  TEXT,
        replaced_by         TEXT,
        forked_from_version TEXT,
        ephemeral   BOOLEAN NOT NULL DEFAULT FALSE,         -- ad-hoc run_skill workflow (ch.3)
        expires_at  TIMESTAMPTZ,
        version         TEXT NOT NULL DEFAULT '1.0.0',      -- carried
        owner_role      TEXT NOT NULL DEFAULT '',           -- carried
        definition_json JSONB NOT NULL DEFAULT '{{}}',      -- carried
        based_on        TEXT,                               -- carried
        created_by      TEXT DEFAULT '',                    -- carried
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        published_at TIMESTAMPTZ,
        -- Carried generated counters. jsonb_array_length RAISES on a non-array, and
        -- an expression that can raise would fail the write of any workflow whose
        -- definition_json carries a malformed inputs/steps — hence the type guard.
        input_count INT GENERATED ALWAYS AS (
            CASE WHEN jsonb_typeof(definition_json->'inputs') = 'array'
                 THEN jsonb_array_length(definition_json->'inputs') ELSE 0 END) STORED,
        step_count INT GENERATED ALWAYS AS (
            CASE WHEN jsonb_typeof(definition_json->'steps') = 'array'
                 THEN jsonb_array_length(definition_json->'steps') ELSE 0 END) STORED
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_workflows_tenant_status ON workflows(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_workflows_tenant ON workflows(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_workflows_domain ON workflows(domain)",
    "CREATE INDEX IF NOT EXISTS idx_workflows_status ON workflows(status)",
    "CREATE INDEX IF NOT EXISTS idx_workflows_worker ON workflows(worker_id)",
    "CREATE INDEX IF NOT EXISTS idx_workflows_ephemeral "
    "ON workflows(ephemeral, expires_at) WHERE ephemeral",
]


# ── Immutable workflow versions ──────────────────────────────────────────────
# fact-fix #3: v2 had NO unique key on (workflow_id, version), so "publish" could
# silently write a second row for the same version and a run could not prove which
# definition it executed. v3 adds the UNIQUE key AND a trigger: a published
# definition is append-only — editing a process means publishing vN+1.
VERSIONS: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS workflow_versions (
        id              TEXT PRIMARY KEY,
        workflow_id     TEXT NOT NULL REFERENCES workflows(id),
        tenant_id       TEXT NOT NULL DEFAULT '',
        version         TEXT NOT NULL,
        definition_json JSONB NOT NULL DEFAULT '{}',
        definition_hash TEXT NOT NULL DEFAULT '',      -- sha256(canonical_json(definition))
        gate_signature  TEXT,
        changelog       TEXT NOT NULL DEFAULT '',
        skill_refs      JSONB NOT NULL DEFAULT '[]',   -- [{skill_id, version}]
        published_by    TEXT NOT NULL DEFAULT '',
        published_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_workflow_versions UNIQUE (workflow_id, version)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_workflow_versions_wf ON workflow_versions(workflow_id)",
    # Spec workflow-source-edit AD-4: the authoring source (skill_ref + params, ${table.*})
    # of a version published by POST /workflows/{id}/source-edits; NULL for every other one.
    "ALTER TABLE workflow_versions ADD COLUMN IF NOT EXISTS source_json JSONB",
    # TD-0455(6): "which versions pin skill X" (skills/dependents.py — archive block,
    # dependents list) is a containment probe on skill_refs; without this it is a
    # full scan + jsonb_array_elements of every version row in the tenant.
    # jsonb_path_ops: smaller index, supports exactly the ``@>`` the query uses.
    "CREATE INDEX IF NOT EXISTS idx_workflow_versions_skill_refs "
    "ON workflow_versions USING GIN (skill_refs jsonb_path_ops)",
    # Immutability guard. CREATE OR REPLACE + DROP/CREATE TRIGGER is the idempotent
    # shape (PostgreSQL has no CREATE TRIGGER IF NOT EXISTS); re-running replaces an
    # identical trigger, so a boot replay is a no-op in effect.
    """
    CREATE OR REPLACE FUNCTION trg_workflow_versions_immutable() RETURNS trigger AS $$
    BEGIN
        IF NEW.definition_json IS DISTINCT FROM OLD.definition_json
           OR NEW.definition_hash IS DISTINCT FROM OLD.definition_hash THEN
            RAISE EXCEPTION 'workflow_versions is immutable (id=%)', OLD.id;
        END IF;
        RETURN NEW;
    END $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS workflow_versions_immutable ON workflow_versions",
    """
    CREATE TRIGGER workflow_versions_immutable BEFORE UPDATE ON workflow_versions
        FOR EACH ROW EXECUTE FUNCTION trg_workflow_versions_immutable()
    """,
    # ── Schedules: a schedule PINS a version policy, it does not guess ─────────
    # Carried from v2: cron_expression / enabled / schedule_mode / default_inputs /
    # temporal_schedule_id / created_by. ``cron`` is the v3 name in SDD ch.2.3; both
    # exist so the carried scheduler keeps working while T-26 moves onto ``cron``.
    f"""
    CREATE TABLE IF NOT EXISTS workflow_schedules (
        id          TEXT PRIMARY KEY,
        tenant_id   TEXT NOT NULL DEFAULT '',
        workflow_id TEXT NOT NULL REFERENCES workflows(id),
        cron        TEXT NOT NULL DEFAULT '',
        timezone    TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
        pin_policy  TEXT NOT NULL DEFAULT 'latest_published'
                    {_chk('workflow_schedules', 'pin_policy')},
        pinned_version_id TEXT REFERENCES workflow_versions(id),
        status      TEXT NOT NULL DEFAULT 'active'
                    {_chk('workflow_schedules', 'status')},
        cron_expression TEXT NOT NULL DEFAULT '',         -- carried
        enabled     BOOLEAN NOT NULL DEFAULT TRUE,        -- carried
        schedule_mode TEXT NOT NULL DEFAULT 'auto'        -- carried
                    {_chk('workflow_schedules', 'schedule_mode')},
        default_inputs JSONB DEFAULT '{{}}',              -- carried
        temporal_schedule_id TEXT,                        -- carried
        created_by  TEXT DEFAULT '',                      -- carried
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_workflow_schedules_wf ON workflow_schedules(workflow_id)",
]


# ── The shift record (run) — typed, one owner ────────────────────────────────
RUNS: list[str] = [
    # ``workflow_version_id`` is a REAL foreign key. SDD ch.1.9 additionally requires
    # NOT NULL; it is created NULLABLE here on purpose and that is the ONE deliberate
    # deviation in this migration: the writer that resolves + pins the version is
    # T-26, which DEPENDS on this schema, so shipping NOT NULL now would break every
    # ``create_run`` before its writer exists (a boundary must change on both sides in
    # the same task). T-26 closes it by appending, in THIS file:
    #     ALTER TABLE runs ALTER COLUMN workflow_version_id SET NOT NULL;
    # Tracked in the stage handoff ledger — v3 must not reach users while a run can
    # exist without a pinned version.
    # Status 2026-10-20 (TD-0442): the writer exists (``store.create_run`` →
    # ``workflow_versions.pin_for_run``), but SET NOT NULL is still NOT safe: the v2
    # ETL (``etl_v2/plan_knowledge.py`` runs spec) deliberately loads historic runs
    # with ``workflow_version_id = NULL`` because v2 never had version rows. Closing
    # it needs a B decision on how a migrated run is pinned (OQ in the ledger).
    # Carried: workflow_version (text), workspace.
    f"""
    CREATE TABLE IF NOT EXISTS runs (
        run_id      TEXT PRIMARY KEY,
        tenant_id   TEXT NOT NULL DEFAULT '',
        workflow_id TEXT NOT NULL REFERENCES workflows(id),
        workflow_version_id TEXT REFERENCES workflow_versions(id),
        worker_id   TEXT REFERENCES workers(worker_id),
        parent_run_id TEXT REFERENCES runs(run_id),           -- A2A delegation (ch.8)
        status      TEXT NOT NULL {_chk('runs', 'status')},
        initiator   TEXT,                                     -- 'user:<sub>' | 'worker:<id>' | 'external-agent:<card>'
        trace_id    TEXT,
        inputs_json  JSONB NOT NULL DEFAULT '{{}}',
        outputs_json JSONB,
        error        TEXT,
        workflow_version TEXT NOT NULL DEFAULT '',            -- carried
        workspace        TEXT NOT NULL DEFAULT '',            -- carried
        started_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        finished_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_runs_tenant_started ON runs(tenant_id, started_at DESC)",
    # Usage aggregates read straight off this index — fact-fix #2 deliberately drops
    # the v2 ``workflow_usage`` materialized view (it keyed on a non-existent
    # ``created_at``, a non-existent ``'completed'`` status, and had NO tenant_id).
    "CREATE INDEX IF NOT EXISTS idx_runs_workflow_started ON runs(workflow_id, started_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_runs_version ON runs(workflow_version_id)",
    "CREATE INDEX IF NOT EXISTS idx_runs_parent ON runs(parent_run_id) WHERE parent_run_id IS NOT NULL",
    # ── Steps: the worker+skill pair and the machine facts are COLUMNS ─────────
    f"""
    CREATE TABLE IF NOT EXISTS run_steps (
        id        BIGSERIAL PRIMARY KEY,
        run_id    TEXT NOT NULL REFERENCES runs(run_id),
        tenant_id TEXT NOT NULL DEFAULT '',
        step_id   TEXT NOT NULL,
        step_type TEXT NOT NULL,
        worker_id TEXT REFERENCES workers(worker_id),
        skill_id  TEXT,
        device_id TEXT,                                       -- machine step (ch.5) — typed
        edge_job_id TEXT,                                     -- machine step (ch.5) — typed
        status    TEXT NOT NULL {_chk('run_steps', 'status')},
        inputs_json  JSONB,
        outputs_json JSONB,
        log_json     JSONB,
        error        TEXT,
        started_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        finished_at TIMESTAMPTZ,
        CONSTRAINT uq_run_steps UNIQUE (run_id, step_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_run_steps_run ON run_steps(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_run_steps_worker ON run_steps(worker_id)",
    "CREATE INDEX IF NOT EXISTS idx_run_steps_edge_job "
    "ON run_steps(edge_job_id) WHERE edge_job_id IS NOT NULL",
]


# ── Report-an-error → owner fixes → new version (ch.1 UC-03/04) ──────────────
ISSUES: list[str] = [
    f"""
    CREATE TABLE IF NOT EXISTS issues (
        id           TEXT PRIMARY KEY,
        tenant_id    TEXT NOT NULL,
        reporter_sub TEXT NOT NULL,
        kind         TEXT NOT NULL {_chk('issues', 'kind')},
        workflow_id  TEXT,
        workflow_version_id TEXT REFERENCES workflow_versions(id),
        skill_id     TEXT,
        skill_version_id TEXT,
        run_id       TEXT,
        step_id      TEXT,
        description  TEXT NOT NULL,
        expected     TEXT,
        evidence_refs JSONB NOT NULL DEFAULT '[]',
        status       TEXT NOT NULL DEFAULT 'open' {_chk('issues', 'status')},
        assignee_sub TEXT,
        human_task_id TEXT,
        fixed_in_version_id TEXT,
        created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_issues_tenant_status ON issues(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_issues_assignee ON issues(assignee_sub, status)",
    "CREATE INDEX IF NOT EXISTS idx_issues_target "
    "ON issues(tenant_id, workflow_id, skill_id)",
    # ── "a dependency moved on" proposals ─────────────────────────────────────
    f"""
    CREATE TABLE IF NOT EXISTS upgrade_proposals (
        id          TEXT PRIMARY KEY,
        tenant_id   TEXT NOT NULL,
        target_kind TEXT NOT NULL {_chk('upgrade_proposals', 'target_kind')},
        target_id   TEXT NOT NULL,
        dep_kind    TEXT NOT NULL,
        dep_id      TEXT NOT NULL,
        from_version TEXT NOT NULL,
        to_version   TEXT NOT NULL,
        status      TEXT NOT NULL DEFAULT 'open' {_chk('upgrade_proposals', 'status')},
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_upgrade_proposals_target "
    "ON upgrade_proposals(tenant_id, target_kind, target_id, status)",
]

__all__ = ["ISSUES", "RUNS", "VERSIONS", "WORKFLOWS"]
