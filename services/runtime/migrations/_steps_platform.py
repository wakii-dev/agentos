"""Migration step wrappers — Phase-4A SQL loader + platform/SoT/knowledge steps.

Invoked ONLY from ``migrations._apply_all``, which owns the applied ORDER. Each
function stays re-exported from ``services.runtime.migrations``.

The per-migration modules are imported as PACKAGE members (``from .x import …``).
Six of these wrappers used to load their module by FILE PATH
(``importlib.util.spec_from_file_location``), which creates a module with no parent
package — so the moment such a module used a relative import (e.g. the shared
``_status_vocab``) it raised ``ImportError: attempted relative import with no known
parent package`` at migration time. Converting all six removes that failure mode as
a class rather than per module.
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
    from .multi_tenant import apply_postgres as _apply
    _apply(conn)


# ── Agent recordings table (Browser Recording Phase A) ───────────────────────

def _apply_human_tasks_postgres(conn) -> None:
    """Apply human_tasks table to PostgreSQL. Idempotent."""
    from .human_tasks import apply_postgres as _apply
    _apply(conn)


def _apply_persistence_migration_postgres(conn) -> None:
    """Apply team_sessions + onboarding_sessions tables. Idempotent."""
    from .persistence_migration import apply_postgres as _apply
    _apply(conn)


# ── Value-tracking / ROI layer (T-01) ────────────────────────────────────────

def _apply_value_metrics_postgres(conn) -> None:
    """Apply value-metrics schema (runs.tenant_id, indexes, business_outcomes,
    rollup snapshot indexes). Idempotent."""
    from .value_metrics import apply_postgres as _apply
    _apply(conn)


# ── Cross-domain enterprise orchestration (T-02/T-04/T-06/T-07) ──────────────

def _apply_cross_domain_orchestration_postgres(conn) -> None:
    """Apply cross-domain orchestration schema (agent_invocations.domain,
    handoff_events cross-domain markers + run scope). Idempotent."""
    from .cross_domain_orchestration import apply_postgres as _apply
    _apply(conn)


# ── Flow bottleneck-diagnosis + goals (T-05/T-07) ────────────────────────────

def _apply_flow_diagnosis_goals_postgres(conn) -> None:
    """Apply bottleneck_snapshots + objectives + objective_points. Idempotent."""
    from .flow_diagnosis_goals import apply_postgres as _apply
    _apply(conn)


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


# ── Worker memory (WS 2.5 + Wave B2: episodic/semantic/procedural + policy) ───

def _apply_worker_memory_postgres(conn) -> None:
    """Apply the worker_memory KV table + the 3 typed-memory tables (episodic,
    semantic, procedural). Idempotent."""
    from .worker_memory import apply_postgres as apply_mem_pg
    apply_mem_pg(conn)


# ── Skill-type proposal queue (authoring-loop R-B3, Phase-2) ──────────────────

def _apply_skill_type_proposals_postgres(conn) -> None:
    """Apply the skill_type_proposals table (off the JSON file). Idempotent."""
    from .skill_type_proposals import apply_postgres as apply_stp_pg
    apply_stp_pg(conn)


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
    who acts in which domain at which skill-type rank). No seed — rows come from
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
    """Apply the SoT-closeout DDL (``tool_catalog``) + the seed-from-code for
    ``tool_catalog`` and ``skill_types``. Makes the built-in tool and skill-type
    METADATA admin-editable in the DB (handlers + skill-type validation semantics
    stay in code). Seed-then-load with an in-code fallback (fail-safe).
    ``skill_types`` DDL belongs to ``agentos_core``; ``org_units`` is tenant data
    seeded by T-1. Idempotent."""
    from .sot_closeout import apply_postgres as apply_sot_closeout_pg
    apply_sot_closeout_pg(conn)


def _apply_user_notification_prefs_postgres(conn) -> None:
    """Apply the user_notification_prefs table (per-user channel toggles backing
    the personal /settings page) and the portal notification read state
    (``user_notification_reads`` / ``_cursor``, spec portal-notifications) — the
    per-user notification tables share one step (the registry is at its LOC budget).
    Idempotent."""
    from .user_notification_prefs import apply_postgres as apply_unp_pg
    from .user_notification_reads import apply_postgres as apply_unr_pg
    apply_unp_pg(conn)
    apply_unr_pg(conn)


# ── D4: Workflow-scoped session + recording bindings ──────────────────────────

def _apply_workflow_session_bindings_postgres(conn) -> None:
    """Apply workflow_session_bindings table (D4 cross-workflow leak fix). Idempotent."""
    from .workflow_session_bindings import apply_postgres as apply_wsb_pg
    apply_wsb_pg(conn)


# ── Device-execution layer ───────────────────────────────────────────────────

def _apply_device_layer_postgres(conn) -> None:
    """Device-execution additive DDL, in order. Idempotent.

    1. ``edge_pairings.display_name`` (spec v3-device-execution O-1) — the machine
       name survives on the pairing row.
    2. ``teach_step_recordings`` (spec tax-reconciliation-onboarding R-4) — which
       recording a Dạy việc step replays; FK → ``skill_recordings`` (agentos_core).
    3. ``edge_write_confirmations`` + ``edge_standing_approvals`` (spec mcp-enablement
       R-13) — a form submit on a machine and its standing approvals; FK → ``edge_*``.
    4. The teach-recorded-workflow tables (spec teach-recorded-workflow-e2e D-14) —
       see :func:`_apply_teach_recorded_workflow_postgres`.
    5. The sheet-row page-read tables (spec cowork-sheet-row-enrich H8/H9) — see
       :func:`_apply_cowork_sheet_row_enrich_postgres`.
    6. ``workflow_stored_templates`` (spec hr-12-bhxh-decrease-resigned R-11/R-12) — a
       workflow file input kept once by its owner; FK → ``workflows`` (core DDL).
    7. ``file_transfers`` + ``edge_devices.features`` (spec cowork-folder-transfer) — files
       sent from a folder on a machine; no FK, the column needs ``edge_devices``.
    """
    from .edge_pairing_display import apply_postgres as _apply_pairing_display
    from .edge_write_approvals import apply_postgres as _apply_edge_write_approvals
    from .teach_step_recordings import apply_postgres as _apply_teach_step_recordings

    _apply_pairing_display(conn)
    _apply_teach_step_recordings(conn)
    _apply_edge_write_approvals(conn)
    _apply_teach_recorded_workflow_postgres(conn)
    _apply_cowork_sheet_row_enrich_postgres(conn)
    _apply_cowork_chat_sessions_postgres(conn)
    from .workflow_stored_templates import apply_postgres as _apply_stored_templates

    _apply_stored_templates(conn)
    _apply_file_transfers_postgres(conn)


def _apply_cowork_chat_sessions_postgres(conn) -> None:
    """Spec cowork-chat-sessions H1 §1: Cowork conversations, turns, links. Idempotent."""
    from .cowork_conversations import apply_postgres as _apply_cowork_conversations

    _apply_cowork_conversations(conn)


def _apply_teach_recorded_workflow_postgres(conn) -> None:
    """Spec teach-recorded-workflow-e2e D-14, in dependency order. Idempotent.

    Registered ONCE here (orchestrator AD-3) so later stages only edit their own
    table module. Runs inside the device layer because it FKs ``edge_*`` /
    ``workflows`` / ``runs`` (core DDL, applied first).

    1. ``edge_test_replays`` + ``device_session_probes`` — FK targets of step 2.
    2. ``edge_jobs`` ⊕ kinds ``replay_test`` / ``session_probe`` / ``open_login``,
       nullable ``run_id`` with a named per-kind linkage CHECK, ``profile`` JSONB.
    3. ``workflow_param_sets``, ``notify_recipients``, ``notify_once``, ``run_summaries``,
       ``teach_session_events``, ``run_stream_events`` — standalone tenant tables.
    """
    from .device_session_probes import apply_postgres as _apply_probes
    from .edge_jobs_teach_kinds import apply_postgres as _apply_edge_jobs_kinds
    from .edge_test_replays import apply_postgres as _apply_test_replays
    from .notify_once import apply_postgres as _apply_notify_once
    from .notify_recipients import apply_postgres as _apply_notify_recipients
    from .run_stream_events import apply_postgres as _apply_run_stream_events
    from .run_summaries import apply_postgres as _apply_run_summaries
    from .teach_session_events import apply_postgres as _apply_teach_session_events
    from .workflow_param_sets import apply_postgres as _apply_workflow_param_sets

    _apply_test_replays(conn)
    _apply_probes(conn)
    _apply_edge_jobs_kinds(conn)
    _apply_workflow_param_sets(conn)
    _apply_notify_recipients(conn)
    _apply_notify_once(conn)
    _apply_run_summaries(conn)
    _apply_teach_session_events(conn)
    _apply_run_stream_events(conn)


def _apply_cowork_sheet_row_enrich_postgres(conn) -> None:
    """Spec cowork-sheet-row-enrich H8/H9. Idempotent; registered ONCE here so later
    stages only edit their own store module. Both are standalone tenant tables (no FK).

    1. ``chat_attachments`` — a file dropped into a Cowork conversation (H8).
    2. ``device_site_grants`` — a person's "read this origin" consent (H9).

    The ``runs.status`` ⊕ ``partially_failed`` widening needs no step here: the
    ``run_awaiting_login`` DROP/ADD re-renders ``chk_runs_status`` from the vocabulary.
    """
    from .chat_attachments import apply_postgres as _apply_chat_attachments
    from .device_site_grants import apply_postgres as _apply_device_site_grants

    _apply_chat_attachments(conn)
    _apply_device_site_grants(conn)


def _apply_file_transfers_postgres(conn) -> None:
    """``file_transfers`` + ``edge_devices.features`` (spec cowork-folder-transfer). Idempotent."""
    from .file_transfers import apply_postgres as _apply_file_transfers

    _apply_file_transfers(conn)


def _apply_extract_memo_postgres(conn) -> None:
    """``extract_memo`` (spec ams-w1-stable-rule-detect D-1, #3082) and
    ``insights_jira_status`` (spec insights-ticket-dashboard §Design 10, #3387) — two standalone
    tenant tables share one step (the registry ``__init__`` is at its 500-LOC budget).
    Idempotent."""
    from .extract_memo import apply_postgres as _apply_extract_memo
    from .insights_jira_status import apply_postgres as _apply_insights_jira_status

    _apply_extract_memo(conn)
    _apply_insights_jira_status(conn)
