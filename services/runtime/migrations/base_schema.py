"""Base Postgres DDL statement list for the AgentOS runtime store.

What is here: the platform tables that are NOT part of the digital workforce —
``approvals``, ``audit_events``, ``artifacts``, ``sessions`` (+ the session↔worker
binding), ``portal_catalog``, ``policy_decisions``, ``idempotency_keys``,
``handoff_events``, ``evidence_refs``, ``contributions``, ``workflow_drafts`` and the
notification tables.

What is NOT here any more: ``workers`` / ``capabilities`` / ``worker_capabilities`` /
``worker_invocations`` / ``runs`` / ``run_steps``. In v3 those belong to the single
DDL owner ``migrations/agentos_core.py`` (SDD ch.2.3, B-P1-06), which
``_apply_all`` runs FIRST — before this list. Statements here may therefore
reference ``runs(run_id)`` / ``workers(worker_id)`` as foreign keys, but must never
create or alter a table ``agentos_core`` owns (see ``agentos_core.OWNED_TABLES``).

``_apply_all`` executes this list in order, so the list IS the applied order: do
not reorder or merge statements. ``POSTGRES_SCHEMA`` stays re-exported from
``services.runtime.migrations`` for existing callers.
"""
from __future__ import annotations

from ._fk import Fk
from ._status_vocab import check_clause as _chk
from .mail_flows import DDL as MAIL_FLOW_DDL

# Audit-core FKs (TD-0386), declared by the table owner. All are AUDIT/LOG
# references → ON DELETE SET NULL, so the audit row outlives what it referenced.
# Each is rendered inline in its CREATE TABLE and re-asserted for pre-existing
# tables by ``Fk.ensure`` (see ``_fk``). ``handoff_events.run_id`` is owned by
# ``cross_domain_orchestration`` (the module that adds that column).
PD_INVOCATION_FK = Fk("policy_decisions_invocation_id_fkey", "policy_decisions",
                      "invocation_id", "worker_invocations(invocation_id)", "SET NULL")
HE_INVOCATION_FK = Fk("handoff_events_invocation_id_fkey", "handoff_events",
                      "invocation_id", "worker_invocations(invocation_id)", "SET NULL")
CONTRIB_RUN_FK = Fk("contributions_run_id_fkey", "contributions", "run_id",
                    "runs(run_id)", "SET NULL")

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
    # ``runs`` + ``run_steps`` are created by ``agentos_core`` (typed shift record,
    # B-P1-06) which runs BEFORE this list; the FKs below resolve against it.
    # ``chk_approvals_status`` is declared HERE, inline and named (B-P0-2). In v2 it
    # was added later as a NOT VALID constraint with a guarded VALIDATE, because the
    # live table already held rows of unknown status; a v3 database starts empty, so
    # the constraint is simply part of the table.
    f"""
    CREATE TABLE IF NOT EXISTS approvals (
        approval_id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES runs(run_id),
        step_id TEXT NOT NULL,
        approver_role TEXT,
        status TEXT NOT NULL {_chk('approvals', 'status')},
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
    # session ↔ worker binding (R-02, many-to-many): one captured session can be
    # reused by several digital workers; the worker runtime reads a session only
    # when a binding row links it to the worker in the service token's claim.
    # v3 names (map ``tables`` / ``columns``): ``session_agent_binding`` →
    # ``session_worker_binding``, ``agent_id`` → ``worker_id``.
    """
    CREATE TABLE IF NOT EXISTS session_worker_binding (
        session_key TEXT NOT NULL,
        worker_id TEXT NOT NULL,
        bound_by TEXT,
        bound_at TIMESTAMPTZ DEFAULT NOW(),
        PRIMARY KEY (session_key, worker_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_session_binding_worker "
    "ON session_worker_binding(worker_id)",
    # MR-O (board F-1): a TENANT-LEVEL SERVICE SESSION. A SCHEDULED/Autopilot run
    # with a fetch step has no human at run-start to bind a login session, so it
    # used to fail closed ("no bound login session"). These two additive columns let
    # a session's human OWNER pre-authorize ONE binding for UNATTENDED reuse:
    #   * service_eligible=TRUE → the owner explicitly delegated this session to that
    #     fetch skill for scheduled reuse (default FALSE → never reused unattended).
    #   * authorized_by → WHO delegated it (audit/forensics; the owner or an admin).
    # Bind a real BOOLEAN. Additive + idempotent (ADD COLUMN IF NOT EXISTS).
    "ALTER TABLE session_worker_binding ADD COLUMN IF NOT EXISTS "
    "service_eligible BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE session_worker_binding ADD COLUMN IF NOT EXISTS authorized_by TEXT",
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
    # ── Audit / integrity core ──────────────────────────────────────────
    # ``workers``, ``capabilities``, ``worker_capabilities`` and
    # ``worker_invocations`` are created by ``agentos_core`` (which runs first) —
    # the tables below only REFERENCE them.
    # ``invocation_id`` is NULLABLE: ON DELETE SET NULL needs it to be.
    f"""
    CREATE TABLE IF NOT EXISTS policy_decisions (
        id BIGSERIAL PRIMARY KEY,
        invocation_id TEXT {PD_INVOCATION_FK.inline()},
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
    f"""
    CREATE TABLE IF NOT EXISTS handoff_events (
        id BIGSERIAL PRIMARY KEY,
        invocation_id TEXT {HE_INVOCATION_FK.inline()},
        from_worker_id TEXT,
        to_worker_id TEXT,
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
    # ``agent_id`` → ``worker_id`` (map ``columns``: a contribution records WHICH
    # digital worker acted; the step itself is identified by ``step_id``).
    # ``chk_contributions_role`` is declared here, named, with the full value set:
    # in v2 the CHECK only existed in the phase4 copy of this table, which never
    # applied because this CREATE ran first — so no role constraint ever landed.
    f"""
    CREATE TABLE IF NOT EXISTS contributions (
        id BIGSERIAL PRIMARY KEY,
        run_id TEXT {CONTRIB_RUN_FK.inline()},
        step_id TEXT,
        invocation_id TEXT,
        worker_id TEXT,
        role TEXT NOT NULL DEFAULT 'contributor' {_chk('contributions', 'role')},
        action TEXT,
        evidence_uri TEXT,
        decided_at TIMESTAMPTZ
    )
    """,
    # Indexes for the audit core
    "CREATE INDEX IF NOT EXISTS idx_policy_decisions_invocation ON policy_decisions(invocation_id)",
    "CREATE INDEX IF NOT EXISTS idx_idempotency_keys_invocation ON idempotency_keys(invocation_id)",
    "CREATE INDEX IF NOT EXISTS idx_handoff_events_invocation ON handoff_events(invocation_id)",
    "CREATE INDEX IF NOT EXISTS idx_evidence_refs_invocation ON evidence_refs(invocation_id)",
    "CREATE INDEX IF NOT EXISTS idx_contributions_run ON contributions(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_contributions_worker ON contributions(worker_id)",
    "CREATE INDEX IF NOT EXISTS idx_contributions_invocation ON contributions(invocation_id)",
    # Pre-existing tables: the CREATEs above were no-ops there.
    """
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'policy_decisions' AND column_name = 'invocation_id'
                     AND is_nullable = 'NO') THEN
            ALTER TABLE policy_decisions ALTER COLUMN invocation_id DROP NOT NULL;
        END IF;
    END $$
    """,
    PD_INVOCATION_FK.ensure(),
    HE_INVOCATION_FK.ensure(),
    CONTRIB_RUN_FK.ensure(),
    # Mail worker dispatch + reply tracking (spec mail-send-and-reply-flows).
    *MAIL_FLOW_DDL,
]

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
