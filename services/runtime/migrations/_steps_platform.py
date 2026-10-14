"""Migration step wrappers — Phase-4A SQL loader + platform/SoT/knowledge steps.

Split out of ``migrations/__init__.py`` (MR394 Stage 11); every function body below
is BYTE-IDENTICAL to the pre-split definition, including the ``importlib`` file-path
loads (``__file__.parent`` still resolves to this same package directory) and the
``phase4/postgres.sql`` read. Invoked ONLY from ``migrations._apply_all``, which owns
the applied ORDER. Each function stays re-exported from
``services.runtime.migrations``.
"""
from __future__ import annotations


def apply_postgres(conn) -> None:
    """Apply Phase 4A Postgres DDL from phase4/postgres.sql. Idempotent."""
    import pathlib
    sql_path = pathlib.Path(__file__).parent / "phase4" / "postgres.sql"
    # encoding="utf-8" is mandatory: the SQL carries em-dash/UTF-8 in comments, and a
    # cp1252 default (Windows dev) raises UnicodeDecodeError 0x90 on read (TD-0017).
    sql = sql_path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()

# ── Multi-tenant tables (WS 2.2) ────────────────────────────────────────────

def _apply_multi_tenant_postgres(conn) -> None:
    """Apply multi-tenant tables to PostgreSQL. Idempotent."""
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location(
        "multi_tenant",
        pathlib.Path(__file__).parent / "multi_tenant.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.apply_postgres(conn)


# ── Agent recordings table (Browser Recording Phase A) ───────────────────────

def _apply_agent_recordings_postgres(conn) -> None:
    """Apply agent_recordings table to PostgreSQL. Idempotent."""
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location(
        "agent_recordings",
        pathlib.Path(__file__).parent / "agent_recordings.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.apply_postgres(conn)


def _apply_human_tasks_postgres(conn) -> None:
    """Apply human_tasks table to PostgreSQL. Idempotent."""
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location(
        "human_tasks",
        pathlib.Path(__file__).parent / "human_tasks.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.apply_postgres(conn)


def _apply_persistence_migration_postgres(conn) -> None:
    """Apply team_sessions + onboarding_sessions tables. Idempotent."""
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location(
        "persistence_migration",
        pathlib.Path(__file__).parent / "persistence_migration.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.apply_postgres(conn)


# ── Value-tracking / ROI layer (T-01) ────────────────────────────────────────

def _apply_value_metrics_postgres(conn) -> None:
    """Apply value-metrics schema (runs.tenant_id, indexes, business_outcomes,
    rollup snapshot indexes). Idempotent."""
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location(
        "value_metrics",
        pathlib.Path(__file__).parent / "value_metrics.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.apply_postgres(conn)


# ── Cross-domain enterprise orchestration (T-02/T-04/T-06/T-07) ──────────────

def _apply_cross_domain_orchestration_postgres(conn) -> None:
    """Apply cross-domain orchestration schema (agent_invocations.domain,
    handoff_events cross-domain markers + run scope). Idempotent."""
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location(
        "cross_domain_orchestration",
        pathlib.Path(__file__).parent / "cross_domain_orchestration.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.apply_postgres(conn)


# ── Flow bottleneck-diagnosis + goals (T-05/T-07) ────────────────────────────

def _apply_flow_diagnosis_goals_postgres(conn) -> None:
    """Apply bottleneck_snapshots + objectives + objective_points. Idempotent."""
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location(
        "flow_diagnosis_goals",
        pathlib.Path(__file__).parent / "flow_diagnosis_goals.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.apply_postgres(conn)


# ── Knowledge layer (WS 2.4 + Wave B1: HNSW, config-driven dim, RLS) ──────────

def _apply_knowledge_layer_postgres(conn) -> None:
    """Apply kb_collection/kb_document/kb_chunk/kb_citation + HNSW index + RLS.
    Previously created ad-hoc; wired into the boot runner per Wave B1 R-07.
    Idempotent."""
    from .knowledge_layer import apply_postgres as apply_kb_pg
    from .knowledge_policy_kb import _schema_complete_safe
    from .knowledge_policy_kb import apply_postgres as apply_kb_policy_pg
    # Fast path (lock-free read): skip the whole KB DDL when already complete —
    # re-issued ALTERs take AccessExclusiveLock and stall live KB traffic.
    if _schema_complete_safe(conn):
        return
    apply_kb_pg(conn)
    # KB policy-chatbot extension (spec kb-policy-chatbot T-1): lifecycle, hybrid
    # FTS, scope/visibility, sources, derived knowledge, conversations.
    apply_kb_policy_pg(conn)


# ── Agent memory (WS 2.5 + Wave B2: episodic/semantic/procedural + policy) ────

def _apply_agent_memory_postgres(conn) -> None:
    """Apply agent_memory KV table + the 3 typed-memory tables (episodic,
    semantic, procedural) and the widened kind CHECK. Previously created ad-hoc
    by the test harness; wired into the boot runner per Wave B2 R-07. Idempotent."""
    from .agent_memory import apply_postgres as apply_mem_pg
    apply_mem_pg(conn)


# ── Agent-type proposal queue (authoring-loop R-B3, Phase-2) ──────────────────

def _apply_agent_type_proposals_postgres(conn) -> None:
    """Apply agent_type_proposals table (off the JSON file). Idempotent."""
    from .agent_type_proposals import apply_postgres as apply_atp_pg
    apply_atp_pg(conn)


# ── Domain-pack review queue (honest-gaps closeout R-D1) ──────────────────────

def _apply_domain_pack_review_postgres(conn) -> None:
    """Apply domain_pack_review table (backs the pack-CLI submit-for-review queue).
    Idempotent."""
    from .domain_pack_review import apply_postgres as apply_dpr_pg
    apply_dpr_pg(conn)


# ── Tenant registry (tenant-management-db-sot R-1) ────────────────────────────

def _apply_tenants_postgres(conn) -> None:
    """Apply the tenants registry table + seed (source of truth for which tenants
    exist + their admin metadata; NOT the security boundary). Idempotent."""
    from .tenants import apply_postgres as apply_tenants_pg
    apply_tenants_pg(conn)


# ── Domain / governance SoT (config-sot P1, §3A) ──────────────────────────────

def _apply_domains_postgres(conn) -> None:
    """Apply the domain SoT tables (domains, nist_profiles[+history],
    tenant_domains, domain_redaction_policies[+history]) + seed. Source of truth
    for the domain catalog + governance config that was hardcoded/in-memory.
    Governance reads fall back to the in-code seed when a row is missing
    (fail-safe). Idempotent."""
    from .domains import apply_postgres as apply_domains_pg
    apply_domains_pg(conn)


# ── User↔domain archetype assignments (role-parameterization P0) ──────────────

def _apply_user_domain_assignments_postgres(conn) -> None:
    """Apply the user_domain_assignments table (parameterized-RBAC data half:
    who acts in which domain at which archetype rank). No seed — rows come from
    the admin UI / migration script; the dual-read evaluator treats missing rows
    as virtual legacy-JWT scope until cutover. Idempotent."""
    from .user_domain_assignments import apply_postgres as apply_uda_pg
    apply_uda_pg(conn)


# ── RBAC permission matrix (config-sot P4, §3D) ───────────────────────────────

def _apply_rbac_permissions_postgres(conn) -> None:
    """Apply the RBAC permission→roles matrix (rbac_permissions[+history]) + seed.
    Backs the DB-overridable per-permission role set; role IDENTITIES stay in code
    (auth.VALID_ROLES). Reads fall back to the in-code default when a row is
    missing (fail-safe DENY). Idempotent."""
    from .rbac_permissions import apply_postgres as apply_rbac_pg
    apply_rbac_pg(conn)


# ── Marketplace tables (WS 4.2 — SoT-migration B3) ────────────────────────────

def _apply_marketplace_postgres(conn) -> None:
    """Apply marketplace_listing/install/review/revenue_ledger tables. Backs the
    Pg-mode ``services.api.marketplace_store`` so listings/installs/reviews
    survive pod restart (previously the migration existed but was never wired,
    leaving the store in-memory-only). Idempotent."""
    from .marketplace import apply_postgres as apply_marketplace_pg
    apply_marketplace_pg(conn)


# ── SoT-closeout aggressive-migrate (sot-closeout A1, §3 Part A) ──────────────

def _apply_sot_closeout_postgres(conn) -> None:
    """Apply the SoT-closeout tables (departments, tool_catalog, agent_archetypes)
    + seed-from-code. Backs the FE department dropdown / dept→domain link and makes
    the built-in tool + base archetype METADATA admin-editable in the DB (handlers
    + archetype validation semantics stay code). Seed-then-load with an in-code
    fallback (fail-safe). Idempotent."""
    from .sot_closeout import apply_postgres as apply_sot_closeout_pg
    apply_sot_closeout_pg(conn)


# ── Corrective: remove mis-modeled ``longchau`` DEPARTMENT row ────────────────

def _apply_departments_longchau_cleanup_postgres(conn) -> None:
    """Delete the stray ``longchau`` department row (a TENANT brand mis-modeled as a
    global department, surfacing a confusing empty tab to every tenant). The seed
    uses ON CONFLICT DO NOTHING, so editing the seed tuple alone never removes an
    already-seeded row — this DELETE does. Busts the departments cache after commit
    so the tab disappears without a restart. Idempotent (re-run deletes nothing)."""
    from .departments_longchau_cleanup import apply_postgres as apply_dept_cleanup_pg
    apply_dept_cleanup_pg(conn)


# ── Per-user notification channel prefs ───────────────────────────────────────

def _apply_user_notification_prefs_postgres(conn) -> None:
    """Apply the user_notification_prefs table (per-user channel toggles backing
    the personal /settings page). Idempotent."""
    from .user_notification_prefs import apply_postgres as apply_unp_pg
    apply_unp_pg(conn)


# ── D4: Workflow-scoped session + recording bindings ──────────────────────────

def _apply_workflow_session_bindings_postgres(conn) -> None:
    """Apply workflow_session_bindings table (D4 cross-workflow leak fix). Idempotent."""
    from .workflow_session_bindings import apply_postgres as apply_wsb_pg
    apply_wsb_pg(conn)
