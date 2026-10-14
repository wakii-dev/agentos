"""Phase 3 migration — workflows + agents extension.

Idempotent: safe to re-run. Uses DO $$ blocks for ADD COLUMN IF NOT EXISTS.
PostgreSQL only (no SQLite path).
"""
from __future__ import annotations

from typing import Any

PHASE3_DDL = [
    # ── Extend agents table ─────────────────────────────────────────────
    """
    DO $$ BEGIN
        ALTER TABLE agents ADD COLUMN IF NOT EXISTS config_json JSONB DEFAULT '{}';
        -- agents.type_id retired (vestigial; always shadowed agents.kind which holds
        -- the archetype). Dropped idempotently in migrations/agents_drop_type_id.py.
        ALTER TABLE agents ADD COLUMN IF NOT EXISTS description TEXT DEFAULT '';
        ALTER TABLE agents ADD COLUMN IF NOT EXISTS retry_policy JSONB DEFAULT NULL;
    END $$
    """,
    # ── Workflows table ─────────────────────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS workflows (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT DEFAULT '',
        version TEXT NOT NULL DEFAULT '1.0.0',
        domain TEXT NOT NULL DEFAULT '',
        owner_role TEXT NOT NULL DEFAULT '',
        definition_json JSONB NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'draft',
        based_on TEXT,
        created_by TEXT DEFAULT '',
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW(),
        published_at TIMESTAMPTZ,
        CONSTRAINT chk_workflows_status CHECK (status IN ('draft', 'active', 'archived'))
    )
    """,
    # tenant_id — per-tenant ownership (hard multi-tenant isolation boundary).
    # Added for fix/workflows-tenant-scope-and-invalidate: workflows are now
    # tenant-scoped DATA so /templates + GET /workflows/:id only serve the
    # caller's tenant. NULL = legacy/untagged (strict filter → not served).
    """
    DO $$ BEGIN
        ALTER TABLE workflows ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_workflows_domain ON workflows(domain)",
    "CREATE INDEX IF NOT EXISTS idx_workflows_status ON workflows(status)",
    "CREATE INDEX IF NOT EXISTS idx_workflows_tenant ON workflows(tenant_id)",
    # ── Workflow versions ────────────────────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS workflow_versions (
        id TEXT PRIMARY KEY,
        workflow_id TEXT NOT NULL REFERENCES workflows(id),
        version TEXT NOT NULL,
        definition_json JSONB NOT NULL DEFAULT '{}',
        published_by TEXT DEFAULT '',
        published_at TIMESTAMPTZ DEFAULT NOW(),
        changelog TEXT DEFAULT ''
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_workflow_versions_wf ON workflow_versions(workflow_id)",
    # ── Workflow schedules ──────────────────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS workflow_schedules (
        id TEXT PRIMARY KEY,
        workflow_id TEXT NOT NULL REFERENCES workflows(id),
        cron_expression TEXT NOT NULL,
        timezone TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
        enabled BOOLEAN NOT NULL DEFAULT TRUE,
        schedule_mode TEXT NOT NULL DEFAULT 'auto'
            CHECK (schedule_mode IN ('auto', 'manual', 'paused')),
        default_inputs JSONB DEFAULT '{}',
        temporal_schedule_id TEXT,
        created_by TEXT DEFAULT '',
        created_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,
    # schedule_mode — R-3/R-4 (Issue 3+4): 'auto' = runs on its cron via a Temporal
    # Schedule (existing behaviour); 'manual' = run-on-demand only (no cron, no
    # Temporal schedule, enabled=FALSE); 'paused' reserved. Added idempotently for
    # DBs created before this column existed. Stored as TEXT (never bind an int).
    # cron_expression stays NOT NULL — manual rows store the empty string ''.
    """
    DO $$ BEGIN
        ALTER TABLE workflow_schedules ADD COLUMN IF NOT EXISTS schedule_mode TEXT
            NOT NULL DEFAULT 'auto';
        BEGIN
            ALTER TABLE workflow_schedules ADD CONSTRAINT chk_workflow_schedules_mode
                CHECK (schedule_mode IN ('auto', 'manual', 'paused'));
        EXCEPTION WHEN duplicate_object THEN NULL;
        END;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_workflow_schedules_wf ON workflow_schedules(workflow_id)",
    # ── Workflow count generated columns ────────────────────────────────────
    """
    DO $$ BEGIN
        -- Guard jsonb_array_length with a type check: it raises if the value is a
        -- non-array (object/string/number). A generated-column expression that can
        -- raise would fail the INSERT/UPDATE of any workflow whose definition_json
        -- has a malformed `inputs`/`steps`. CASE → 0 keeps writes safe even if the
        -- validator is ever bypassed. Current data is clean (867/867 arrays).
        ALTER TABLE workflows ADD COLUMN IF NOT EXISTS input_count INT
            GENERATED ALWAYS AS (
                CASE WHEN jsonb_typeof(definition_json->'inputs') = 'array'
                     THEN jsonb_array_length(definition_json->'inputs') ELSE 0 END
            ) STORED;
        ALTER TABLE workflows ADD COLUMN IF NOT EXISTS step_count INT
            GENERATED ALWAYS AS (
                CASE WHEN jsonb_typeof(definition_json->'steps') = 'array'
                     THEN jsonb_array_length(definition_json->'steps') ELSE 0 END
            ) STORED;
    END $$
    """,
]


def apply_phase3(conn: Any) -> None:
    """Apply Phase 3 DDL. Idempotent. PostgreSQL only."""
    with conn.cursor() as cur:
        for ddl in PHASE3_DDL:
            cur.execute(ddl)
    conn.commit()


def ensure_phase3(store: Any) -> None:
    """Lazy-apply Phase 3 migration from a Store instance."""
    if store.dialect != "postgres":
        return
    with store._conn() as conn:
        with conn.cursor() as cur:
            for ddl in PHASE3_DDL:
                cur.execute(ddl)
        conn.commit()


def _seed_tenant_for(wf_id: str, domain: str) -> str:
    """Map a baked template to its owning tenant (hard isolation boundary).

    The baked catalog is split by chain: Long Châu templates (domain ``longchau``
    or id prefix ``longchau.``) belong to the ``long_chau`` tenant; everything
    else (finance / hr / legal / support / operations + the FPTShop cross-domain
    overview) belongs to ``fptshop``. Stamping a concrete tenant — rather than
    leaving NULL — is REQUIRED: the user-facing /workflows list + GET
    /workflows/:id now filter strictly by ``tenant_id``, so a NULL-tenant seed row
    would be invisible to EVERY tenant (the /templates catalog would be empty).
    Returned value is bound as TEXT (psycopg does not implicitly cast types)."""
    if (domain or "").lower() == "longchau" or (wf_id or "").startswith("longchau."):
        return "long_chau"
    return "fptshop"


def seed_workflow_templates(store: Any) -> None:
    """Seed static workflow templates from disk into DB (idempotent).

    Runs at API startup after ensure_phase3(). Uses INSERT ... ON CONFLICT
    DO UPDATE to keep definition_json in sync with the baked templates
    (templates are the authoritative source for static workflows). Each row is
    stamped with its owning tenant (see ``_seed_tenant_for``) so the baked
    catalog stays visible under the strict per-tenant /workflows filter; the
    ON CONFLICT branch re-stamps so rows seeded before the ``tenant_id`` column
    existed (left NULL) are repaired on the next startup.
    """
    import json
    from pathlib import Path

    if store.dialect != "postgres":
        return

    tpl_dir = Path(__file__).resolve().parents[1] / "templates"
    if not tpl_dir.exists():
        tpl_dir = Path("/app/templates")
    if not tpl_dir.exists():
        return

    with store._conn() as conn:
        with conn.cursor() as cur:
            for path in sorted(tpl_dir.glob("*.json")):
                if path.name.startswith("_"):
                    continue
                data = json.loads(path.read_text(encoding="utf-8"))
                wf_id = data.get("id", path.stem)
                tenant_id = _seed_tenant_for(wf_id, data.get("domain", ""))
                cur.execute(
                    """INSERT INTO workflows (id, name, description, version, domain,
                        owner_role, definition_json, status, created_by, tenant_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'active', 'seed', %s)
                    ON CONFLICT (id) DO UPDATE SET
                        definition_json = EXCLUDED.definition_json,
                        tenant_id = EXCLUDED.tenant_id,
                        updated_at = NOW()
                    """,
                    (wf_id, data.get("name", ""), data.get("description", ""),
                     data.get("version", "1.0.0"), data.get("domain", ""),
                     data.get("owner_role", ""), json.dumps(data), tenant_id),
                )
        conn.commit()
