"""Base Postgres DDL statement list for the AgentOps runtime store.

9 normalized tables for multi-agent platform (MA-0):
agents, capabilities, agent_capabilities, agent_invocations,
policy_decisions, idempotency_keys, handoff_events, evidence_refs, contributions.

Plus the original 5 tables (runs, run_steps, approvals, audit_events, artifacts, sessions).

Split out of ``migrations/__init__.py`` (MR394 Stage 11) so no source file in this
package exceeds the 500-LOC budget. Every statement below is BYTE-IDENTICAL to the
pre-split list and appears in the SAME position — ``_apply_all`` still executes them
in list order as the first thing it does. Do not edit, reorder or merge statements:
the list IS the applied order. ``POSTGRES_SCHEMA`` stays re-exported from
``services.runtime.migrations`` for existing callers.
"""
from __future__ import annotations

POSTGRES_SCHEMA = [
    # ── Deploy ledger: one row per GATED migrate run (services/runtime/migrate.py).
    #    Lets every environment report which image/tag last brought its schema up to
    #    date → drift is queryable up front instead of surfacing as a runtime
    #    ``UndefinedColumn``. Not written by the per-pod boot migration. ───────────
    """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        id BIGSERIAL PRIMARY KEY,
        version TEXT NOT NULL,
        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        applied_by TEXT NOT NULL DEFAULT ''
    )
    """,
    # ── Original tables ─────────────────────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS runs (
        run_id TEXT PRIMARY KEY,
        workflow_id TEXT NOT NULL,
        workflow_version TEXT NOT NULL,
        status TEXT NOT NULL,
        started_at TIMESTAMPTZ NOT NULL,
        finished_at TIMESTAMPTZ,
        inputs_json JSONB NOT NULL,
        outputs_json JSONB,
        error TEXT,
        workspace TEXT NOT NULL,
        initiator TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS run_steps (
        id BIGSERIAL PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES runs(run_id),
        step_id TEXT NOT NULL,
        step_type TEXT NOT NULL,
        status TEXT NOT NULL,
        started_at TIMESTAMPTZ NOT NULL,
        finished_at TIMESTAMPTZ,
        outputs_json JSONB,
        inputs_json JSONB,
        log_json JSONB,
        error TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS approvals (
        approval_id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES runs(run_id),
        step_id TEXT NOT NULL,
        approver_role TEXT,
        status TEXT NOT NULL,
        payload_json JSONB NOT NULL,
        decided_by TEXT,
        decided_at TIMESTAMPTZ,
        comment TEXT,
        created_at TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_events (
        id BIGSERIAL PRIMARY KEY,
        run_id TEXT,
        actor TEXT,
        event_type TEXT NOT NULL,
        payload_json JSONB NOT NULL,
        created_at TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS artifacts (
        id BIGSERIAL PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES runs(run_id),
        name TEXT NOT NULL,
        path TEXT NOT NULL,
        content_type TEXT,
        size_bytes BIGINT,
        created_at TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_run_steps_run ON run_steps(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_approvals_run ON approvals(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status)",
    "CREATE INDEX IF NOT EXISTS idx_audit_run ON audit_events(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_artifacts_run ON artifacts(run_id)",
    """
    CREATE TABLE IF NOT EXISTS sessions (
        key TEXT PRIMARY KEY,
        encrypted BYTEA NOT NULL,
        actor TEXT,
        source_system TEXT,
        entity TEXT,
        name TEXT,
        target_url TEXT,
        success_pattern TEXT,
        status TEXT DEFAULT 'active',
        created_at TIMESTAMPTZ DEFAULT NOW(),
        expires_at TIMESTAMPTZ,
        revoked BOOLEAN DEFAULT FALSE,
        tenant_id TEXT NOT NULL DEFAULT '__legacy__'
    )
    """,
    """
    DO $$ BEGIN
        ALTER TABLE sessions ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT '__legacy__';
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_sessions_tenant ON sessions(tenant_id, source_system)",
    # Per-user ownership lookups (R-01): owner = sessions.actor
    "CREATE INDEX IF NOT EXISTS idx_sessions_actor ON sessions(actor)",
    # session-name-continuity spec R-01: provenance of sessions.name so re-login can
    # decide whether to CARRY the old name forward. Deterministic enum (never a
    # timestamp-format heuristic):
    #   'auto'      → auto-generated default name (_default_session_name)
    #   'user'      → user supplied at start OR renamed via PATCH
    #   'inherited' → carried from the prior session on re-login (inherit-from)
    # "custom" = name_source != 'auto'. Existing rows backfill to 'auto' (not carried).
    # Additive + idempotent; the CHECK is wrapped in a DO block because ADD CONSTRAINT
    # has no IF NOT EXISTS.
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS name_source TEXT NOT NULL DEFAULT 'auto'",
    """
    DO $$ BEGIN
        ALTER TABLE sessions ADD CONSTRAINT chk_sessions_name_source
            CHECK (name_source IN ('auto','user','inherited'));
    EXCEPTION WHEN duplicate_object THEN NULL;
    END $$
    """,
    # R-06 idempotency: mark the OLD session a successful NEW row superseded. The
    # lineage stays backend-internal and lets an exact HTTP retry distinguish the
    # existing winner from a distinct losing candidate (which must be retired).
    # The unique index is a data-layer backstop for "one successor per origin";
    # PostgreSQL permits multiple NULLs, so ordinary/new sessions are unaffected.
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS supersedes_session_key TEXT",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_one_successor_per_origin "
    "ON sessions(supersedes_session_key) WHERE supersedes_session_key IS NOT NULL",
    # session ↔ agent binding (R-02, many-to-many): one captured session can be
    # reused by multiple agents; the agent runtime reads a session only when a
    # binding row links it to the agent in the service token's claim.
    """
    CREATE TABLE IF NOT EXISTS session_agent_binding (
        session_key TEXT NOT NULL,
        agent_id TEXT NOT NULL,
        bound_by TEXT,
        bound_at TIMESTAMPTZ DEFAULT NOW(),
        PRIMARY KEY (session_key, agent_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_session_binding_agent ON session_agent_binding(agent_id)",
    # MR-O (board F-1): a TENANT-LEVEL SERVICE SESSION. A SCHEDULED/Autopilot run
    # with a fetch step has no human at run-start to bind a login session, so it
    # used to fail closed ("no bound login session"). These two additive columns let
    # a session's human OWNER pre-authorize ONE binding for UNATTENDED reuse:
    #   * service_eligible=TRUE → the owner explicitly delegated this session to that
    #     fetch-agent for scheduled reuse (default FALSE → never reused unattended).
    #   * authorized_by → WHO delegated it (audit/forensics; the owner or an admin).
    # Resolved at fire time by ``session_preflight.service_session_bindings`` (REUSING
    # the existing session_agent_binding → _session_agent_map seam; no read-path change).
    # Additive + idempotent (ADD COLUMN IF NOT EXISTS); bind a real BOOLEAN.
    "ALTER TABLE session_agent_binding ADD COLUMN IF NOT EXISTS service_eligible BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE session_agent_binding ADD COLUMN IF NOT EXISTS authorized_by TEXT",
    # Portal catalog (R-04): maps a portal/source_system mentioned in a job doc
    # or chat → concrete login info. Anyone may add (post-hoc audit via created_by).
    """
    CREATE TABLE IF NOT EXISTS portal_catalog (
        source_system TEXT PRIMARY KEY,
        display_name TEXT NOT NULL,
        login_url TEXT NOT NULL,
        success_pattern TEXT,
        created_by TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,
    # Seed the two portals in scope (idempotent).
    # Seeded with NOT EXISTS rather than ON CONFLICT (source_system): once
    # ``portal_catalog_tenant`` swaps the primary key to (tenant_id, source_system) there
    # is no longer a unique constraint on ``source_system`` alone, and an ON CONFLICT
    # naming it fails EVERY subsequent boot with "no unique or exclusion constraint
    # matching the ON CONFLICT specification". NOT EXISTS is shape-independent, so this
    # statement is correct both on a fresh database (before the swap) and on a migrated
    # one (after it), and stays idempotent either way.
    """
    INSERT INTO portal_catalog (source_system, display_name, login_url, success_pattern, created_by)
    SELECT v.source_system, v.display_name, v.login_url, v.success_pattern, 'seed'
      FROM (VALUES
        ('alepay', 'ALEPAY Merchant', 'https://portal.alepay.vn/login', 'dashboard|home|merchant'),
        ('report_frt', 'Report FRT', 'https://report.frt.vn', 'signin-oidc|/home|dashboard')
      ) AS v(source_system, display_name, login_url, success_pattern)
     WHERE NOT EXISTS (
       SELECT 1 FROM portal_catalog pc WHERE pc.source_system = v.source_system
     )
    """,
    # hardcode-cleanup #2: the catalog now carries the per-portal ENTITY list (e.g.
    # the CQT tax portal is split across the HNI/HCM/DAG regional tax offices). This
    # is the DB SoT the FE drives off — `needsEntity` is simply `entities` non-empty,
    # so the Sessions/RunNew pages no longer infer it from the slug/url.
    "ALTER TABLE portal_catalog ADD COLUMN IF NOT EXISTS entities JSONB NOT NULL DEFAULT '[]'::jsonb",
    # Seed the curated tax-reconciliation source systems + their entity sets so the
    # catalog is authoritative. ON CONFLICT touches ONLY `entities` (idempotent
    # backfill) — a user-customized display_name/login_url on an existing row is
    # preserved; only the entity expansion is asserted from here.
    # Same NOT EXISTS reasoning as the seed above. The entity assertion that used to ride
    # on ON CONFLICT DO UPDATE is now its own statement, so it reaches EVERY tenant's copy
    # of the portal rather than a single shared row.
    """
    INSERT INTO portal_catalog (source_system, display_name, login_url, success_pattern, created_by, entities)
    SELECT v.source_system, v.display_name, v.login_url, v.success_pattern, 'seed', v.entities::jsonb
      FROM (VALUES
        ('cqt_portal', 'Hoá đơn điện tử (CQT)', 'https://hoadondientu.gdt.gov.vn', 'trang-chu|dashboard', '["HNI","HCM","DAG"]'),
        ('bi_report', 'BI Report', 'https://bi.fptshop.com.vn', 'dashboard|home', '[]'),
        ('einvoice', 'E-Invoice', 'https://einvoice-app.frt.vn', 'dashboard|home', '[]')
      ) AS v(source_system, display_name, login_url, success_pattern, entities)
     WHERE NOT EXISTS (
       SELECT 1 FROM portal_catalog pc WHERE pc.source_system = v.source_system
     )
    """,
    """
    UPDATE portal_catalog SET entities = v.entities::jsonb
      FROM (VALUES
        ('cqt_portal', '["HNI","HCM","DAG"]'),
        ('bi_report', '[]'),
        ('einvoice', '[]')
      ) AS v(source_system, entities)
     WHERE portal_catalog.source_system = v.source_system
       AND portal_catalog.entities IS DISTINCT FROM v.entities::jsonb
    """,
    # ── MA-0: 9 normalized agent tables ─────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS agents (
        agent_id TEXT PRIMARY KEY,
        display_name VARCHAR(128) NOT NULL DEFAULT '',
        archetype TEXT NOT NULL,
        owner_role TEXT NOT NULL DEFAULT '',
        version VARCHAR(16) NOT NULL DEFAULT '0.1.0',
        status TEXT NOT NULL DEFAULT 'active',
        risk_level VARCHAR(16) NOT NULL DEFAULT 'normal',
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW(),
        CONSTRAINT chk_agents_status CHECK (status IN ('active', 'disabled', 'deprecated'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS capabilities (
        name TEXT PRIMARY KEY,
        description TEXT NOT NULL DEFAULT '',
        schema_input_ref TEXT,
        schema_output_ref TEXT,
        risk_level VARCHAR(16) NOT NULL DEFAULT 'normal'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS agent_capabilities (
        agent_id TEXT NOT NULL REFERENCES agents(agent_id),
        capability_name TEXT NOT NULL REFERENCES capabilities(name),
        priority INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (agent_id, capability_name)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS agent_invocations (
        invocation_id TEXT PRIMARY KEY,
        agent_id TEXT NOT NULL,
        run_id TEXT,
        task_id TEXT,
        attempt INTEGER NOT NULL DEFAULT 1,
        status TEXT NOT NULL DEFAULT 'running',
        input_hash TEXT,
        output_hash TEXT,
        correlation_id TEXT,
        display_name_at_decision TEXT NOT NULL DEFAULT '',
        started_at TIMESTAMPTZ,
        finished_at TIMESTAMPTZ,
        error_code TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS policy_decisions (
        id BIGSERIAL PRIMARY KEY,
        invocation_id TEXT NOT NULL,
        policy_name TEXT NOT NULL,
        version TEXT NOT NULL DEFAULT '1.0',
        effect TEXT NOT NULL DEFAULT 'allow',
        reason TEXT,
        accountable_role TEXT,
        decision_hash TEXT,
        input_hash TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS idempotency_keys (
        key TEXT PRIMARY KEY,
        invocation_id TEXT,
        entity_type TEXT,
        entity_id TEXT,
        status TEXT NOT NULL DEFAULT 'pending',
        result_hash TEXT,
        expires_at TIMESTAMPTZ
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS handoff_events (
        id BIGSERIAL PRIMARY KEY,
        invocation_id TEXT,
        from_agent_id TEXT,
        to_agent_id TEXT,
        to_capability TEXT,
        message TEXT,
        output_refs JSONB,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS evidence_refs (
        id BIGSERIAL PRIMARY KEY,
        invocation_id TEXT,
        uri TEXT NOT NULL,
        content_hash TEXT,
        mime_type TEXT,
        retention_class TEXT NOT NULL DEFAULT 'audit_7y'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS contributions (
        id BIGSERIAL PRIMARY KEY,
        run_id TEXT,
        step_id TEXT,
        invocation_id TEXT,
        agent_id TEXT,
        role TEXT NOT NULL DEFAULT 'contributor',
        action TEXT,
        evidence_uri TEXT,
        decided_at TIMESTAMPTZ
    )
    """,
    # Indexes for MA-0 tables
    "CREATE INDEX IF NOT EXISTS idx_agent_invocations_run ON agent_invocations(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_agent_invocations_correlation ON agent_invocations(correlation_id)",
    "CREATE INDEX IF NOT EXISTS idx_policy_decisions_invocation ON policy_decisions(invocation_id)",
    "CREATE INDEX IF NOT EXISTS idx_idempotency_keys_invocation ON idempotency_keys(invocation_id)",
    "CREATE INDEX IF NOT EXISTS idx_handoff_events_invocation ON handoff_events(invocation_id)",
    "CREATE INDEX IF NOT EXISTS idx_evidence_refs_invocation ON evidence_refs(invocation_id)",
    "CREATE INDEX IF NOT EXISTS idx_contributions_run ON contributions(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_contributions_invocation ON contributions(invocation_id)",
]

# Unique index for case-insensitive display_name (Postgres)
POSTGRES_SCHEMA.append(
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_agents_display_name_ci "
    "ON agents (LOWER(display_name)) WHERE display_name != ''"
)

# ── Workflow Drafts (Sprint 14) ──────────────────────────────────────────────

POSTGRES_SCHEMA += [
    """
    CREATE TABLE IF NOT EXISTS workflow_drafts (
        id TEXT PRIMARY KEY,
        owner TEXT NOT NULL,
        name TEXT NOT NULL DEFAULT '',
        definition_json JSONB NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'draft',
        owner_role TEXT NOT NULL DEFAULT '',
        created_by TEXT DEFAULT '',
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW(),
        published_at TIMESTAMPTZ,
        CONSTRAINT chk_workflow_drafts_status CHECK (status IN ('draft', 'published'))
    )
    """,
    # Backfill the extended columns on a pre-existing (drifted) workflow_drafts — the
    # CREATE above only applies on a fresh DB. owner_role/created_by/published_at were
    # historically added by the (orphan, never-wired) phase4/workflow_drafts_extend.sql;
    # the repo's draft store INSERTs all three, so a freshly-migrated PG DB lacking them
    # raised UndefinedColumn (the D2 finding — surfaced by the PG-only test harness, where
    # SQLite's hand-mirrored schema had the columns but the PG migration did not). Idempotent.
    """
    DO $$ BEGIN
        ALTER TABLE workflow_drafts ADD COLUMN IF NOT EXISTS owner_role TEXT NOT NULL DEFAULT '';
        ALTER TABLE workflow_drafts ADD COLUMN IF NOT EXISTS created_by TEXT DEFAULT '';
        ALTER TABLE workflow_drafts ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_workflow_drafts_owner ON workflow_drafts(owner)",
    "CREATE INDEX IF NOT EXISTS idx_workflow_drafts_status ON workflow_drafts(status)",
]

# ── Notification tables (B3.2) ──────────────────────────────────────────────

POSTGRES_SCHEMA += [
    """
    CREATE TABLE IF NOT EXISTS notification_templates (
        name VARCHAR(50) PRIMARY KEY,
        content TEXT NOT NULL,
        updated_by VARCHAR(100) DEFAULT '',
        updated_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notification_escalation_groups (
        chain_id VARCHAR(20) PRIMARY KEY,
        group_id VARCHAR(100) NOT NULL,
        updated_by VARCHAR(100) DEFAULT '',
        updated_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notification_role_overrides (
        id SERIAL PRIMARY KEY,
        chain_id VARCHAR(20) NOT NULL,
        role VARCHAR(50) NOT NULL,
        emails TEXT NOT NULL,
        updated_by VARCHAR(100) DEFAULT '',
        updated_at TIMESTAMPTZ DEFAULT NOW(),
        UNIQUE(chain_id, role)
    )
    """,
]
