"""Postgres schema for the AgentOS runtime store.

Layout:

  * ``agentos_core`` — **the one owner of the digital-workforce DDL** (organisation
    tree, job roles, workers, skills + versions + recordings, workflows + immutable
    versions + schedules, the typed shift record, issues/upgrade proposals, linked
    machines). ``_apply_all`` runs it FIRST, so every later statement can reference
    ``workers`` / ``runs`` / ``workflows`` as foreign keys.
  * ``base_schema.POSTGRES_SCHEMA`` — the remaining platform tables (approvals,
    audit, artifacts, sessions, portal catalog, audit core, drafts, notifications),
    applied next.
  * ``_steps_core`` / ``_steps_platform`` — the idempotent per-migration step
    wrappers (and the ``phase4/postgres.sql`` loader ``apply_postgres``).
  * this module — the REGISTRY: the advisory-locked runner ``apply``, the deploy
    ledger ``record_version``, and ``_apply_all``, the single source of truth for
    the applied ORDER of every step.

v3 rule (R-2b): a database is created with the FINAL names. There is no
in-place column/table rename, no compatibility view and no alias anywhere in this
package — the stage gate greps this tree for the SQL rename keyword and requires 0
hits, so it must not appear even in a comment.
Old data arrives through the one-way ETL (SDD 2.5), never through rename DDL.

Every pre-MR394-split name (``POSTGRES_SCHEMA``, ``apply``, ``apply_postgres``,
``record_version``, ``_apply_<step>_postgres``, ``_MIGRATION_ADVISORY_LOCK``) is still
re-exported here. ``apply`` and ``_apply_all`` stay in this module: ``apply`` resolves
``_apply_all`` through this namespace (tests substitute it), and ``_apply_all``'s
source text is the structural guard for step ordering.
"""
from __future__ import annotations

from .agentos_core import apply_postgres as _apply_agentos_core_postgres
from .base_schema import POSTGRES_SCHEMA
from ._apply_guard import (  # noqa: F401  (package surface — see _apply_guard docstring)
    apply_once,
    ensure_schema,
    mark_applied,
    reset_applied_cache,
    schema_applied,
)
from ._steps_core import (
    _apply_workflow_session_link_postgres,
    _apply_tasks_tenant_postgres,
    _apply_teams_tenant_backfill_postgres,
    _apply_teams_workflow_name_backfill_postgres,
    _apply_policy_decisions_tenant_postgres,
    _apply_approvals_tenant_postgres, _apply_approvals_assignee_postgres,
    _apply_approvals_quorum_postgres,
    _apply_analytics_tenant_postgres,
    _apply_audit_core_tenant_postgres,
    _apply_approvals_pending_unique_postgres,
    _apply_team_chat_messages_postgres,
    _apply_recording_sessions_live_postgres,
    _apply_recording_sessions_live_owner_pod_postgres,
    _apply_approvals_signal_state_postgres, _apply_approvals_run_ended_postgres,
    _apply_domain_schema_postgres,
    _apply_domain_tax_reconciliation_postgres,
    _apply_domain_fx_reconciliation_postgres,
    _apply_domain_fx_reconciliation_results_postgres,
    _apply_qa_scores_postgres,
    _apply_domain_role_sandbox_postgres,
    _apply_index_hygiene_postgres,
    _apply_audit_tenant_postgres,
    _apply_sessions_target_source_postgres,
    _apply_sessions_observed_auth_gate_postgres,
    _apply_sessions_last_probe_alive_postgres,
    _apply_session_remediations_postgres,
    _apply_session_remediations_legacy_reconcile_postgres,
)
from ._steps_platform import (
    apply_postgres,
    _apply_multi_tenant_postgres,
    _apply_human_tasks_postgres,
    _apply_persistence_migration_postgres,
    _apply_value_metrics_postgres,
    _apply_cross_domain_orchestration_postgres,
    _apply_flow_diagnosis_goals_postgres,
    _apply_knowledge_layer_postgres,
    _apply_worker_memory_postgres,
    _apply_skill_type_proposals_postgres,
    _apply_domain_pack_review_postgres,
    _apply_tenants_postgres,
    _apply_domains_postgres,
    _apply_user_domain_assignments_postgres,
    _apply_rbac_permissions_postgres,
    _apply_marketplace_postgres,
    _apply_sot_closeout_postgres,
    _apply_user_notification_prefs_postgres,
    _apply_workflow_session_bindings_postgres,
)
from .users_local_auth import apply_postgres as _apply_users_local_auth_postgres
from .teams_admin import apply_postgres as _apply_teams_admin_postgres
from .repos_admin import apply_postgres as _apply_repos_admin_postgres
from .org_registry import apply_postgres as _apply_org_registry_postgres
from .portal_catalog_tenant import apply_postgres as _apply_portal_catalog_tenant
from .portal_catalog_source_system_lowercase import apply_postgres as _apply_portal_catalog_source_system_lowercase
from .sessions_policy_backfill import apply_postgres as _apply_sessions_policy_backfill
from .reconciliation_projections import apply_postgres as _apply_reconciliation_projections
from .unverified_resolutions import apply_postgres as _apply_unverified_resolutions
from .workflow_presentation import apply_postgres as _apply_workflow_presentation
from .v2_upload_objects import apply_postgres as _apply_v2_upload_objects
from .domain_period_dataset import apply_postgres as _apply_domain_period_dataset
from .dataset_completeness import apply_postgres as _apply_dataset_completeness
from .guard_tables import apply_postgres as _apply_guard_tables_postgres
from .platform_feedback import apply_postgres as _apply_platform_feedback_postgres
from .work_intake import apply_postgres as _apply_work_intake_postgres
from .kb_entity_layer import apply_postgres as _apply_kb_entity_layer_postgres
# v3 chặng 1 wave 1 — intent gateway (T-15), HO read policy (T-23), ETL (T-33).
from .intent_gateway import apply_postgres as _apply_intent_gateway_postgres
from .mcp_hub import apply_postgres as _apply_mcp_hub_postgres
from .cross_tenant_policies import apply_postgres as _apply_cross_tenant_policies_postgres
from .cross_tenant_staff import apply_postgres as _apply_cross_tenant_staff_postgres
from .etl_bookkeeping import apply_postgres as _apply_etl_bookkeeping_postgres
from .worker_members import apply_postgres as _apply_worker_members_postgres
from .worker_service_grants import apply_postgres as _apply_worker_service_grants_postgres
from .mcp_credentials import apply_postgres as _apply_mcp_credentials_postgres
from .mcp_endpoints import apply_postgres as _apply_mcp_endpoints_postgres
from .vendor_profiles import apply_postgres as _apply_vendor_profiles_postgres
from .vendor_oauth import apply_postgres as _apply_vendor_oauth_postgres
from .trigger_cursor import apply_postgres as _apply_trigger_cursor_postgres
from .approvals_ticket_guard import apply_postgres as _apply_approvals_ticket_guard_postgres
from .capability_cards import apply_postgres as _apply_capability_cards_postgres
from .pack_tables import apply_postgres as _apply_pack_tables_postgres
from .pack_sync_state import apply_postgres as _apply_pack_sync_state_postgres
from ._steps_core import _apply_approval_side_tables_postgres
from .workflow_data_classes import apply_postgres as _apply_workflow_data_classes
from .run_outcome import apply_postgres as _apply_run_outcome
from .worker_persona_per_tenant import apply_postgres as _apply_worker_persona_per_tenant_postgres
from .unattributed_worker import apply_postgres as _apply_unattributed_worker_postgres
from .run_awaiting_login import apply_postgres as _apply_run_awaiting_login_postgres
from .workflow_owner_backfill import apply_postgres as _apply_workflow_owner_backfill_postgres
from .tenant_id_not_blank import apply_postgres as _apply_tenant_id_not_blank_postgres
from .worker_persona_name_repair import apply_postgres as _apply_worker_persona_name_repair
from ._steps_platform import _apply_device_layer_postgres, _apply_extract_memo_postgres
from .rbac_implicit_converge import apply_postgres as _apply_rbac_implicit_converge_postgres
# kb-v2-port T-2 (R-19, R-26): the v2 KB schema waves, in v2 order (see _apply_all).
from .kb_shorthand import apply_postgres as _apply_kb_shorthand_postgres
from .kb_feedback_wave import apply_postgres as _apply_kb_feedback_wave_postgres
from .kb_quality_wave2 import apply_postgres as _apply_kb_quality_wave2_postgres
from .kb_harness_hardening import apply_postgres as _apply_kb_harness_hardening_postgres
from .kb_table import apply_postgres as _apply_kb_table_postgres
from .kb_intent_folded import apply_postgres as _apply_kb_intent_folded_postgres
from .kb_governance_wave3 import apply_postgres as _apply_kb_governance_wave3_postgres
from .kb_governance_wave4 import apply_postgres as _apply_kb_governance_wave4_postgres
from .kb_faq_delete_wave4 import apply_postgres as _apply_kb_faq_delete_wave4_postgres
from .kb_shorthand_group import apply_postgres as _apply_kb_shorthand_group_postgres
from .kb_category_wave4 import apply_postgres as _apply_kb_category_wave4_postgres
from .kb_chunk_status import apply_postgres as _apply_kb_chunk_status_postgres
from .kb_chunk_title import apply_postgres as _apply_kb_chunk_title_postgres
from .kb_retire_status import apply_postgres as _apply_kb_retire_status_postgres
from .kb_sod_self_edit import apply_postgres as _apply_kb_sod_self_edit_postgres
from .kb_doc_faq_lifecycle import apply_postgres as _apply_kb_doc_faq_lifecycle_postgres
from .kb_lifecycle_v2 import apply_postgres as _apply_kb_lifecycle_v2_postgres
from .kb_tenant_vocabulary import apply_postgres as _apply_kb_tenant_vocabulary_postgres
from .kb_unanswered_diagnosis import apply_postgres as _apply_kb_unanswered_diagnosis_postgres
from .kb_regression import apply_postgres as _apply_kb_regression_postgres
from ._advisory_lock import release_session_lock
from ._lock_retry import run_with_lock_retry  # short lock_timeout + whole-sweep retry (#2666)
# Post-migrate schema canary (500-LOC split; re-exported here so tests can monkeypatch it).
from ._schema_assert import (  # noqa: F401  (package surface)
    FORBIDDEN_COLUMNS,
    REQUIRED_COLUMNS,
    REQUIRED_TABLES,
    assert_required_schema,
)

# Fixed key ("AGOP") of the lock serializing boot DDL across replicas (no deadlock), and
# the query naming its holder(s): an int8 key is stored as classid=0, objid=key, objsubid=1.
_MIGRATION_ADVISORY_LOCK = 0x41474F50
_ADVISORY_HOLDERS_SQL = ("SELECT l.pid, a.application_name, a.client_addr::text AS addr, "
                         "a.state FROM pg_locks l LEFT JOIN pg_stat_activity a USING (pid) "
                         "WHERE l.locktype = 'advisory' AND l.granted AND l.classid = 0 "
                         "AND l.objid = %s AND l.objsubid = 1")


def apply(conn, *, lock_wait_seconds: int = 120) -> None:
    """Apply schema (Postgres), SERIALIZED across replicas via a session advisory lock.

    Every pod (api + N workers) runs this on boot via ``PgStore.__init__``; concurrent
    idempotent DDL takes ``AccessExclusiveLock`` and deadlocked; one pod runs DDL at a time.
    The wait is BOUNDED (``pg_try_advisory_lock`` polled to a deadline, default 120s):
    a SIGKILLed/wedged backend can keep the lock until its TCP session reaps, so an
    orphaned lock FAILS LOUD (RuntimeError pointing at ``pg_locks``) instead of hanging.
    The poll blocks no backend (``pg_stat_activity`` shows no waiter), so a busy lock logs
    ONE warning naming its holder (#2230). DDL waits use a SHORT ``lock_timeout`` and the whole
    sweep is retried with backoff within the same ``lock_wait_seconds`` (``_lock_retry``)."""
    import logging
    import time

    acquired = waited = False
    deadline = time.monotonic() + max(1, lock_wait_seconds)
    while True:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s) AS acquired", (_MIGRATION_ADVISORY_LOCK,))
            row = cur.fetchone()
            # A dict_row connection (the boot store) returns a MAPPING, a plain one a tuple.
            acquired = bool(row["acquired"] if isinstance(row, dict) else row[0])
        conn.commit()  # don't sit in an open transaction while polling
        if acquired or time.monotonic() >= deadline:
            break
        if not waited:  # once per apply: a wait here is otherwise invisible
            waited = True
            with conn.cursor() as cur:
                cur.execute(_ADVISORY_HOLDERS_SQL, (_MIGRATION_ADVISORY_LOCK,))
                holders = cur.fetchall()
            conn.commit()
            logging.getLogger(__name__).warning(
                "migration advisory lock %#x busy, held by %s — polling up to %ss",
                _MIGRATION_ADVISORY_LOCK, holders or "unknown", lock_wait_seconds)
        time.sleep(2)
    if not acquired:
        raise RuntimeError(
            f"migration advisory lock {_MIGRATION_ADVISORY_LOCK:#x} not acquired within "
            f"{lock_wait_seconds}s — another migration is in progress, or an orphaned lock "
            f"is held by a wedged/dead backend. Inspect: SELECT pid, granted FROM pg_locks "
            f"WHERE locktype='advisory'; then pg_terminate_backend(<pid>) if it is stale."
        )
    failed = True  # cleared only once the apply fully succeeded (decides rollback in release)
    try:
        run_with_lock_retry(conn, lambda: _apply_all(conn), budget_seconds=lock_wait_seconds)
        # Defense in depth: TD-0122 narrowed each DDL guard to its specific expected
        # exception (duplicate_column / duplicate_object / undefined_* /
        # invalid_text_representation), so a lock-timeout now PROPAGATES instead of being
        # swallowed into a green-but-empty migrate. This assertion still proves the objects
        # the running code depends on actually exist before this returns — so a green
        # migrate cannot ship an incomplete schema, and a future guard regression is caught.
        # Raises inside the try, so the advisory lock is released.
        assert_required_schema(conn)
        failed = False
    finally:  # checked unlock (+ rollback only on failure), else close the session (#2625)
        release_session_lock(conn, _MIGRATION_ADVISORY_LOCK, failed=failed)


def record_version(conn, version: str, applied_by: str = "") -> None:
    """Record a successful GATED migration in ``schema_migrations`` (the deploy
    ledger). One row per ``services.runtime.migrate`` run, so every environment can
    answer "which image last migrated me?":

        SELECT version, applied_at, applied_by
        FROM schema_migrations ORDER BY id DESC LIMIT 1;

    Deliberately NOT called from the per-pod boot ``apply`` (that would append a row
    on every restart). Best-effort table-create so the very first migrate works on a
    DB that predates the ledger."""
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                id BIGSERIAL PRIMARY KEY,
                version TEXT NOT NULL,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                applied_by TEXT NOT NULL DEFAULT ''
            )
            """
        )
        cur.execute(
            "INSERT INTO schema_migrations (version, applied_by) VALUES (%s, %s)",
            (version or "unknown", applied_by or ""),
        )
    conn.commit()

def _apply_all(conn) -> None:
    """Apply the whole schema to a psycopg connection (Postgres).

    The ORDER below is the contract. Two rules govern it:

    1. **``agentos_core`` first.** It owns the digital-workforce DDL (workers,
       skills, workflows + immutable versions, the typed shift record, linked
       machines), so every later statement may reference ``workers(worker_id)`` /
       ``runs(run_id)`` / ``workflows(id)`` as a foreign key. In v2 the equivalent
       slot held a column rename that had to run before the phase-4 SQL could
       index it; v3 has nothing to sequence — the names are correct from the
       first CREATE (R-2b).
    2. **Parents before children.** Where a step adds a column or FK to a table
       another step creates, the comment at the call site says which.
    """
    _apply_agentos_core_postgres(conn)
    with conn.cursor() as cur:
        for ddl in POSTGRES_SCHEMA:
            cur.execute(ddl)
    conn.commit()
    apply_postgres(conn)
    _apply_domain_schema_postgres(conn)
    _apply_domain_tax_reconciliation_postgres(conn)
    _apply_domain_fx_reconciliation_postgres(conn)
    _apply_domain_fx_reconciliation_results_postgres(conn)
    _apply_qa_scores_postgres(conn)
    _apply_domain_role_sandbox_postgres(conn)
    from ..migrations_ai import apply_postgres as apply_ai_pg
    apply_ai_pg(conn)
    _apply_multi_tenant_postgres(conn)
    _apply_human_tasks_postgres(conn)
    # v3-teach-byot O-5: runs.status ⊕ awaiting_login + human_tasks login-wait columns.
    _apply_run_awaiting_login_postgres(conn)
    _apply_persistence_migration_postgres(conn)
    _apply_value_metrics_postgres(conn)
    _apply_cross_domain_orchestration_postgres(conn)
    _apply_flow_diagnosis_goals_postgres(conn)
    _apply_knowledge_layer_postgres(conn)
    # KB entity/relation layer (spec kb-entity-layer T-1/T-2/T-5): kb_entity_type,
    # kb_entity (folded-unique), kb_attribute_registry, kb_relation (closed predicate
    # CHECK + span gate), kb_fact.subject_entity_id/attribute_key, kb_scope.parent_id.
    # MUST run AFTER the knowledge layer: its FKs target kb_document/kb_section/kb_fact/
    # kb_scope and its name_folded generated column uses the kb_unaccent function that
    # knowledge_policy_kb creates. Idempotent; skips itself if the KB base is absent.
    _apply_kb_entity_layer_postgres(conn)
    _apply_worker_memory_postgres(conn)
    _apply_skill_type_proposals_postgres(conn)
    _apply_domain_pack_review_postgres(conn)
    _apply_tenants_postgres(conn)
    _apply_domains_postgres(conn)
    # AFTER domains (FK → domains.slug), BEFORE anything that may read it.
    _apply_user_domain_assignments_postgres(conn)
    _apply_rbac_permissions_postgres(conn)
    # v3-identity-access-layer R-1: never-edited seed rows gain the implicit baseline.
    _apply_rbac_implicit_converge_postgres(conn)
    _apply_marketplace_postgres(conn)
    # tool_catalog DDL + the tool/skill-type seed (skill_types itself belongs to
    # agentos_core, applied first).
    _apply_sot_closeout_postgres(conn)
    _apply_audit_tenant_postgres(conn)
    _apply_workflow_session_link_postgres(conn)
    _apply_workflow_presentation(conn)
    _apply_v2_upload_objects(conn)
    _apply_tasks_tenant_postgres(conn)
    # ── Tenant isolation as a schema invariant ───────────────────────────────
    # ``runs.tenant_id`` and ``workflows.tenant_id`` are declared by agentos_core
    # and stamped at write time, so the v2 "add the column then backfill it"
    # steps are gone. What remains are the repairs/denormalisations on tables
    # agentos_core does NOT own.
    _apply_teams_tenant_backfill_postgres(conn)
    _apply_teams_workflow_name_backfill_postgres(conn)
    _apply_policy_decisions_tenant_postgres(conn)
    _apply_approvals_tenant_postgres(conn)
    _apply_approvals_assignee_postgres(conn)  # ams-w1 R-9: approvals.assigned_sub
    # Quorum + escalation columns on approvals (additive, after the tenant column).
    _apply_approvals_quorum_postgres(conn)
    _apply_analytics_tenant_postgres(conn)
    # ── Tenant denormalisation on the audit core. (Its FKs are declared by the
    # owning DDL — agentos_core / base_schema / cross_domain_orchestration via
    # ``_fk.Fk``; the conditional skip-on-orphan step is gone, TD-0386.)
    _apply_audit_core_tenant_postgres(conn)
    # Approvals idempotency: partial UNIQUE(run_id, step_id) WHERE status='pending'
    # so a CONCURRENT duplicate pending insert (the find_open_approval→
    # create_approval TOCTOU) is rejected at the data layer. Runs after the
    # approvals quorum columns exist.
    _apply_approvals_pending_unique_postgres(conn)
    # Approvals signal-delivery state: signal_delivered_at + signal_pending (+ partial index)
    # so a terminal approval whose durable approve-signal delivery FAILED is queued +
    # re-delivered by the background reconciler instead of wedging the run forever.
    _apply_approvals_signal_state_postgres(conn)  # additive; after quorum/pending columns
    _apply_approvals_run_ended_postgres(conn)  # #2111: 'cancelled' + close orphaned rows
    from .ai_team_audit import apply_postgres as apply_ai_team_audit_pg
    apply_ai_team_audit_pg(conn)
    # Persistent chat transcript for the AI-native team chat (R-02/AC-2.1).
    _apply_team_chat_messages_postgres(conn)
    # Live record/replay session registry (multi-user isolation, R-6/R-8).
    _apply_recording_sessions_live_postgres(conn)
    # Owner api-pod address for owner-pod WS routing.
    _apply_recording_sessions_live_owner_pod_postgres(conn)
    # Schema hygiene: the two indexes whose owning tables never declared them.
    # Runs late so marketplace_revenue_ledger + tenant_domains already exist.
    _apply_index_hygiene_postgres(conn)
    # Per-user notification channel prefs (backs GET/PUT /me/notifications/channels).
    _apply_user_notification_prefs_postgres(conn)
    # Local-login users table (Phase 1 auth_local, plan task 1.3).
    _apply_users_local_auth_postgres(conn)
    # Teams + admin_audit (Phase 3 admin DB-first, slice team).
    _apply_teams_admin_postgres(conn)
    # Repos + binding bot (Phase 3 Lô 2 — repo là đơn vị thi công).
    _apply_repos_admin_postgres(conn)
    _apply_org_registry_postgres(conn)
    # D4: workflow-scoped session + recording bindings (cross-workflow leak fix).
    _apply_workflow_session_bindings_postgres(conn)
    # sessions.target_source — the server-resolved provenance of the probe target,
    # persisted at creation so the typed ProbeOutcome never guesses it.
    _apply_sessions_target_source_postgres(conn)
    # R-10 / D-5: sessions.observed_auth_gate (+ _at) — the cached differential
    # auth-gate, so a pattern-null re-probe can skip opening a second anonymous
    # context.
    _apply_sessions_observed_auth_gate_postgres(conn)
    # R-11 / D-6: sessions.last_probe_alive_at — probe-alive evidence so the badge
    # can show "ready" for a pattern-null session a live probe proved alive.
    _apply_sessions_last_probe_alive_postgres(conn)
    # TD-0140: portal_catalog was the last shared-by-accident table on the session
    # path. Self-service registration makes it user-writable, so a shared row would
    # let one tenant set the probe target + ALIVE oracle for another's sessions. Fan
    # it out to one copy per tenant — before the remediation schema and necessarily
    # before the policy backfill, which joins the catalog and matches on tenant too.
    _apply_portal_catalog_tenant(conn)
    # Converge any legacy non-lowercase ``source_system`` slug to the canonical
    # lowercase the write door + every lookup use. Runs right after the per-tenant
    # fan-out (needs the (tenant_id, source_system) PK).
    _apply_portal_catalog_source_system_lowercase(conn)
    # session_remediations — the durable pre-revoke snapshot behind an opaque
    # remediation id. Must exist before the reconciliation below inspects rows.
    _apply_session_remediations_postgres(conn)
    _apply_session_remediations_legacy_reconcile_postgres(conn)
    # Converge stored session probe policies from the portal catalog once
    # target_source exists. Idempotent: a rerun updates zero rows.
    _apply_sessions_policy_backfill(conn)
    # ER-2 generic reconciliation read model. Kept outside runtime/store.py and
    # installed late because it has no dependency on later migration steps.
    _apply_reconciliation_projections(conn)
    # ER-3 questions/answers/resolutions depend on runs and the ER-2 revision store.
    _apply_unverified_resolutions(conn)
    # Period dataset store + catalog. MUST run AFTER portal_catalog_tenant:
    # dataset_catalog's composite FK references portal_catalog's per-tenant PK
    # (tenant_id, source_system).
    _apply_domain_period_dataset(conn)
    # Completeness evidence depends on dataset_catalog and is applied immediately
    # after the period data plane it guards.
    _apply_dataset_completeness(conn)
    # Standalone tenant tables: guard_policy/guard_event (llm-guardrails) + platform_feedback*.
    _apply_guard_tables_postgres(conn)
    _apply_platform_feedback_postgres(conn)
    # ── v3 chặng 1 wave 1 ────────────────────────────────────────────────────
    # Intent gateway (T-15): kNN corpus + decisions; AFTER the KB layer's pgvector baseline.
    _apply_intent_gateway_postgres(conn)
    _apply_work_intake_postgres(conn)  # work-intake T-2: HNSW on the ticket embedding (pgvector)
    # MCP tool hub (T-16): mcp_servers + mcp_server_tools (schema snapshot +
    # per-tool policy) + tool_invocations (the idempotency ledger that makes a
    # Temporal retry unable to double-file a company ticket) +
    # user_manager_override (the manager directory's third source). No pgvector
    # dependency; placed next to the intent gateway so the "v3 wave 1" group
    # stays together.
    _apply_mcp_hub_postgres(conn)
    # HO cross-tenant read policy as DATA (T-23; no seed — default in workers/ho_access).
    _apply_cross_tenant_policies_postgres(conn)
    _apply_cross_tenant_staff_postgres(conn)  # cross-tenant-staff: lead-granted tenants
    # ETL v2→v3 bookkeeping (T-33): the id bridge + the per-entity watermark that
    # make a second pass idempotent and a failed window resumable.
    _apply_etl_bookkeeping_postgres(conn)
    # Worker roster (spec v3-teach-byot O-3/O-4): worker_members — who a digital
    # worker is assigned to (person / org unit) and who approves for it. FK →
    # workers(worker_id); reads org_units. Both are owned by agentos_core, which
    # runs first, so this is safe anywhere after it.
    _apply_worker_members_postgres(conn)
    # BYOT O-6: per-tool service-identity grants + identity audit columns.
    _apply_worker_service_grants_postgres(conn)
    # mcp-enabler T-4/T-5: owner PAT per skill usage + ledger audit columns.
    _apply_mcp_credentials_postgres(conn)
    # B 2026-10-25: endpoint registry per FRT environment (ci/uat/prod).
    _apply_mcp_endpoints_postgres(conn)
    _apply_vendor_profiles_postgres(conn)  # mcp-external-gateway T-4: vendors as data
    _apply_vendor_oauth_postgres(conn)  # mcp-external-gateway T-8: OAuth state rows
    _apply_trigger_cursor_postgres(conn)  # digital-worker-factory T-5: ticket_poll cursor
    _apply_approvals_ticket_guard_postgres(conn)  # #2352: scan blocks + failed runs + ledger cols
    _apply_capability_cards_postgres(conn)  # capability-registry T-4b (stub until R1)
    _apply_pack_tables_postgres(conn)  # digital-worker-factory S1c-data: pack tables
    _apply_pack_sync_state_postgres(conn)  # pack-sync-after-deploy T-2: per-pack state
    _apply_approval_side_tables_postgres(conn)  # amendments (R-10) + auto-approve rules
    _apply_workflow_data_classes(conn)  # factory GOV2: declared data classes
    _apply_run_outcome(conn)  # AD-S5-4: business outcome of a succeeded run
    _apply_worker_persona_per_tenant_postgres(conn)  # factory OQ-1b: persona unique/tenant
    _apply_unattributed_worker_postgres(conn)  # TD-0373: owner-less invocations' FK target
    _apply_extract_memo_postgres(conn)  # #3082: remembered extract answers
    # Device layer (v3-device-execution O-1, tax-reconciliation-onboarding R-4).
    _apply_device_layer_postgres(conn)
    # v3-teach-byot O-7: every published workflow has an owning worker (seeds may not).
    _apply_workflow_owner_backfill_postgres(conn)
    # TD-1207/TD-1208: no workforce/lifecycle row is tenant '' or 'ho' — backfill from
    # the parent row (else head office), DROP DEFAULT + CHECK. AFTER every seed above.
    _apply_tenant_id_not_blank_postgres(conn)
    # Persona-refused worker names → normalised, AFTER every worker seed/backfill above.
    _apply_worker_persona_name_repair(conn)
    # ── kb-v2-port T-2 (R-26): the v2 KB schema waves, in v2 order ───────────
    # Each module's docstring carries its object inventory; only ORDERING lives here.
    # All gate lock-free (``schema_complete``) and self-skip without the KB layer
    # (no pgvector), except the parts that need no KB table (kb_shorthand,
    # kb_category, kb_approval_stage, kb_category_suggestion), which always apply.
    # v3 creates the FINAL shape: every widened CHECK has ONE writer
    # (``_kb_vocab.FINAL_CHECKS``) and the per-chain approval keys are created final.
    # AFTER the KB layer (FKs to kb_document/kb_faq/kb_section/…), rbac_permissions
    # (wave 2 converges kb.* rows) and tenants.
    _apply_kb_shorthand_postgres(conn)  # chat-shorthand dictionary as DATA (+ seed)
    #   * kb_feedback_wave — kb_category (+ seed), Δ columns on kb_document/kb_faq/
    #     kb_message, kb_shorthand.kind; ONE writer of kb_faq(_revision)_status_chk and
    #     kb_gate_log_decision_chk (final vocabularies).
    _apply_kb_feedback_wave_postgres(conn)
    #   * kb_quality_wave2 — kb_approval_stage (final shape + seed chain), Δ columns,
    #     section FKs ON DELETE SET NULL, ONE writer of kb_message_outcome_chk.
    _apply_kb_quality_wave2_postgres(conn)
    #   * kb_harness_hardening — kb_faq_variant (+HNSW), near-dup flags, kb_message
    #     category/department_codes; ONE replacement of kb_message_verdict_check.
    _apply_kb_harness_hardening_postgres(conn)
    #   * kb_table — kb_table/kb_table_row; ONE replacement of the inline
    #     kb_applicability subject_kind CHECK (admits 'table').
    _apply_kb_table_postgres(conn)
    #   * kb_intent_folded — kb_intent_example.text_folded (GENERATED) +
    #     embedding_folded + partial HNSW.
    _apply_kb_intent_folded_postgres(conn)
    #   * kb_governance_wave3 — role-id + sod_mode CHECKs, kb_category owner columns.
    _apply_kb_governance_wave3_postgres(conn)
    #   * kb_governance_wave4 / kb_faq_delete_wave4 — VERIFY (no DDL) that the single
    #     writer admitted their verbs; fail loud otherwise.
    _apply_kb_governance_wave4_postgres(conn)
    _apply_kb_faq_delete_wave4_postgres(conn)
    _apply_kb_shorthand_group_postgres(conn)  # kb_shorthand.group_id + synonym components
    _apply_kb_category_wave4_postgres(conn)  # kb_category_suggestion (HITL verdict counter)
    _apply_kb_chunk_status_postgres(conn)  # kb_chunk.status soft-retire (AD-S4-3)
    _apply_kb_chunk_title_postgres(conn)  # kb_chunk.doc_title, embedded only (#2967 B10)
    _apply_kb_retire_status_postgres(conn)  # soft-retire section/audience/… (AD-S4-5)
    _apply_kb_sod_self_edit_postgres(conn)  # sod_mode admits no_self_edit (R-9)
    _apply_kb_tenant_vocabulary_postgres(conn)  # kb-learning-loop R-9: redaction vocab
    _apply_kb_unanswered_diagnosis_postgres(conn)  # kb-learning-loop R-1/R-2: diagnosis
    _apply_kb_regression_postgres(conn)  # kb-learning-loop R-3: regression cases + runs
    _apply_kb_doc_faq_lifecycle_postgres(conn)  # kb-doc-faq-lifecycle T-1 (reads all)
    _apply_kb_lifecycle_v2_postgres(conn)  # kb-doc-faq-lifecycle v2 T-13
    __import__("services.runtime.migrations.org_night_retention", fromlist=["apply_postgres"]).apply_postgres(conn)  # (tk_1c1c1de4ab) D2 sau tickets
