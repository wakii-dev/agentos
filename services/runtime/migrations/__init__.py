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

Every name that existed before the MR394 split is still re-exported here, so the
historical import surface (``migrations.POSTGRES_SCHEMA``, ``migrations.apply``,
``migrations.apply_postgres``, ``migrations.record_version``,
``migrations._apply_<step>_postgres``, ``migrations._MIGRATION_ADVISORY_LOCK``) is
unchanged for the runtime bootstrap, ``services/runtime/migrate.py``, tests and
scripts. ``apply`` and ``_apply_all`` deliberately stay in this module: ``apply``
resolves ``_apply_all`` through this module's namespace (tests substitute it), and
``_apply_all``'s source text is the structural guard for step ordering.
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
    _apply_approvals_tenant_postgres,
    _apply_approvals_quorum_postgres,
    _apply_analytics_tenant_postgres,
    _apply_audit_core_tenant_postgres,
    _apply_audit_core_fk_postgres,
    _apply_approvals_pending_unique_postgres,
    _apply_team_chat_messages_postgres,
    _apply_recording_sessions_live_postgres,
    _apply_recording_sessions_live_owner_pod_postgres,
    _apply_approvals_signal_state_postgres,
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
from .portal_catalog_tenant import apply_postgres as _apply_portal_catalog_tenant
from .portal_catalog_source_system_lowercase import (
    apply_postgres as _apply_portal_catalog_source_system_lowercase,
)
from .sessions_policy_backfill import apply_postgres as _apply_sessions_policy_backfill
from .reconciliation_projections import apply_postgres as _apply_reconciliation_projections
from .unverified_resolutions import apply_postgres as _apply_unverified_resolutions
from .workflow_presentation import apply_postgres as _apply_workflow_presentation
from .v2_upload_objects import apply_postgres as _apply_v2_upload_objects
from .domain_period_dataset import apply_postgres as _apply_domain_period_dataset
from .dataset_completeness import apply_postgres as _apply_dataset_completeness
from .guard_tables import apply_postgres as _apply_guard_tables_postgres
from .kb_entity_layer import apply_postgres as _apply_kb_entity_layer_postgres
# v3 chặng 1 wave 1 — intent gateway (T-15), head-office read policy (T-23),
# ETL v2→v3 bookkeeping (T-33).
from .intent_gateway import apply_postgres as _apply_intent_gateway_postgres
from .mcp_hub import apply_postgres as _apply_mcp_hub_postgres
from .cross_tenant_policies import apply_postgres as _apply_cross_tenant_policies_postgres
from .etl_bookkeeping import apply_postgres as _apply_etl_bookkeeping_postgres
from .worker_members import apply_postgres as _apply_worker_members_postgres
from .worker_service_grants import apply_postgres as _apply_worker_service_grants_postgres
from .unattributed_worker import apply_postgres as _apply_unattributed_worker_postgres
from .run_awaiting_login import apply_postgres as _apply_run_awaiting_login_postgres
from .workflow_owner_backfill import apply_postgres as _apply_workflow_owner_backfill_postgres
from ._steps_platform import _apply_device_layer_postgres

# Fixed key for the migration advisory lock ("AGOP"). Serializes DDL across
# replicas so concurrent pod boots don't deadlock.
_MIGRATION_ADVISORY_LOCK = 0x41474F50


def apply(conn, *, lock_wait_seconds: int = 120) -> None:
    """Apply schema (Postgres), SERIALIZED across replicas via a Postgres session
    advisory lock.

    Root cause of the worker CrashLoopBackOff: every pod (api + N workers) runs
    this on boot via ``PgStore.__init__``; concurrent idempotent DDL still takes
    ``AccessExclusiveLock`` on the same relation, so two pods deadlock
    (``psycopg.errors.DeadlockDetected`` at boot). The advisory lock makes only
    one pod run DDL at a time; the rest wait, then execute idempotent no-ops.

    Hardening (db-migration-on-deploy): the lock is acquired with a BOUNDED wait
    (``pg_try_advisory_lock`` polled until a deadline, default 120s) instead of
    blocking forever. A session advisory lock is normally freed when the holder's
    connection closes, but a SIGKILLed/wedged backend can keep it until its TCP
    session reaps — long enough to stall every other boot. With the bound, an
    orphaned lock now FAILS LOUD (RuntimeError pointing at ``pg_locks``) after the
    deadline rather than hanging indefinitely. DDL lock waits are bounded too via
    a session ``lock_timeout`` so a blocked ``ALTER`` errors fast instead of
    holding the migration open."""
    import time

    acquired = False
    deadline = time.monotonic() + max(1, lock_wait_seconds)
    while True:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s) AS acquired", (_MIGRATION_ADVISORY_LOCK,))
            row = cur.fetchone()
            # The boot store opens its connection with row_factory=dict_row, so
            # fetchone() returns a MAPPING, not a tuple — index by the column alias
            # when it's a dict, else positionally (a plain psycopg connection).
            acquired = bool(row["acquired"] if isinstance(row, dict) else row[0])
        conn.commit()  # don't sit in an open transaction while polling
        if acquired or time.monotonic() >= deadline:
            break
        time.sleep(2)
    if not acquired:
        raise RuntimeError(
            f"migration advisory lock {_MIGRATION_ADVISORY_LOCK:#x} not acquired within "
            f"{lock_wait_seconds}s — another migration is in progress, or an orphaned lock "
            f"is held by a wedged/dead backend. Inspect: SELECT pid, granted FROM pg_locks "
            f"WHERE locktype='advisory'; then pg_terminate_backend(<pid>) if it is stale."
        )
    try:
        with conn.cursor() as cur:
            cur.execute("SET lock_timeout = '60s'")
        conn.commit()
        _apply_all(conn)
        # Defense in depth: TD-0122 narrowed each DDL guard to its specific expected
        # exception (duplicate_column / duplicate_object / undefined_* /
        # invalid_text_representation), so a lock-timeout now PROPAGATES instead of being
        # swallowed into a green-but-empty migrate. This assertion still proves the objects
        # the running code depends on actually exist before this returns — so a green
        # migrate cannot ship an incomplete schema, and a future guard regression is caught.
        # Raises inside the try, so the advisory lock is released.
        assert_required_schema(conn)
    finally:
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_ADVISORY_LOCK,))
            conn.commit()
        except Exception:  # noqa: BLE001 - unlock best-effort; session close also frees it
            pass


REQUIRED_COLUMNS = (
    ("sessions", "target_source"),
    ("sessions", "success_pattern"),
    ("sessions", "source_system"),
    ("session_remediations", "legacy_reconciled_at"),
    # v3 core invariants worth asserting by column, because their ABSENCE is the
    # exact class of bug this guard exists for:
    #   * a run that is not pinned to a workflow version (SDD ch.1.9), and
    #   * a worker that still carries a skill type on the roster row — the column
    #     OQ-22 / ADR-0058 §6 removed. A stray ``workers.archetype`` would mean a
    #     v2-shaped CREATE won the race, so it is asserted ABSENT below.
    ("runs", "workflow_version_id"),
    ("run_steps", "edge_job_id"),
    ("worker_invocations", "tenant_id"),
)
# Columns that must NOT exist. ``workers.archetype`` is the canary for "a v2-shaped
# table was created instead of the v3 one".
FORBIDDEN_COLUMNS = (
    ("workers", "archetype"),
)
REQUIRED_TABLES = (
    "session_remediations", "portal_catalog", "reconciliation_projections",
    "reconciliation_projection_revisions", "unverified_questions",
    "unverified_resolutions", "unverified_answers", "resolution_dispatch_outbox",
    "resolution_step_attempts",
    # ── agentos_core (the digital workforce) ──────────────────────────────────
    "org_units", "job_roles", "workers", "worker_capabilities",
    "worker_invocations", "skill_types", "skills", "skill_versions",
    "skill_recordings", "skill_recording_versions", "workflows",
    "workflow_versions", "workflow_schedules", "runs", "run_steps", "issues",
    "upgrade_proposals", "edge_devices", "edge_pairings", "edge_jobs",
    "edge_device_denylist", "edge_policy_packs",
    # spec v3-teach-byot O-3/O-4 — the worker roster.
    "worker_members", "worker_service_grants",
)


def assert_required_schema(conn) -> None:
    """Fail loud if a step reported success while leaving the schema incomplete.

    Historically ~twenty migration steps wrapped their DDL in ``EXCEPTION WHEN others THEN
    NULL``. A 2026-07-27 audit proved what that enabled: under a lock timeout the ALTER
    failed, the exception was swallowed, the migration exited 0 — and the application then
    blocked every run and raised on every session write, behind a green deploy. TD-0122 has
    since narrowed every guard to its specific expected exception (duplicate_column /
    duplicate_object / undefined_table / undefined_column / invalid_text_representation), so
    a lock-timeout or any other unexpected error now PROPAGATES instead of being swallowed.
    This assertion remains as defense-in-depth: it makes the CLASS of failure impossible for
    the objects the running code actually depends on, whichever step was supposed to create
    them — and catches a future guard regression.

    Resolution is SEARCH-PATH EXACT (``to_regclass`` + ``pg_attribute``), deliberately not
    ``information_schema`` filtered by name alone: an unqualified ``information_schema``
    lookup matches a same-named leftover in ANY schema, so a stray ``legacy.sessions``
    would have satisfied the guard while ``public.sessions`` was still missing the column
    the application reads — the guard passing while the app breaks (verified on real
    PostgreSQL, senior review 2026-07-27). ``to_regclass`` resolves exactly the relation
    the application's own unqualified SQL will hit, and returns NULL instead of raising
    when nothing matches.
    """
    missing: list[str] = []
    unexpected: list[str] = []
    with conn.cursor() as cur:
        for table, column in REQUIRED_COLUMNS:
            cur.execute(
                "SELECT 1 FROM pg_attribute "
                "WHERE attrelid = to_regclass(%s) AND attname = %s "
                "AND attnum > 0 AND NOT attisdropped",
                (table, column),
            )
            if cur.fetchone() is None:
                missing.append(f"{table}.{column}")
        for table in REQUIRED_TABLES:
            cur.execute("SELECT 1 WHERE to_regclass(%s) IS NOT NULL", (table,))
            if cur.fetchone() is None:
                missing.append(table)
        for table, column in FORBIDDEN_COLUMNS:
            cur.execute(
                "SELECT 1 FROM pg_attribute "
                "WHERE attrelid = to_regclass(%s) AND attname = %s "
                "AND attnum > 0 AND NOT attisdropped",
                (table, column),
            )
            if cur.fetchone() is not None:
                unexpected.append(f"{table}.{column}")
    if missing or unexpected:
        detail = []
        if missing:
            detail.append("missing: " + ", ".join(sorted(missing)))
        if unexpected:
            detail.append(
                "present but removed in v3 (a v2-shaped CREATE won): "
                + ", ".join(sorted(unexpected))
            )
        raise RuntimeError(
            "migrations reported success but the schema is wrong — "
            + "; ".join(detail)
            + " — refusing to let a swallowed DDL failure pass as a green deploy"
        )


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
    # Quorum + escalation columns on approvals (governance-policy enforcement).
    # Additive ADD COLUMN IF NOT EXISTS; safe after the tenant column lands.
    _apply_approvals_quorum_postgres(conn)
    _apply_analytics_tenant_postgres(conn)
    # ── Referential integrity + tenant denormalisation on the audit core.
    # Tenant denorm first (additive), then the conditional FKs (each skips on
    # orphans, never breaks boot).
    _apply_audit_core_tenant_postgres(conn)
    _apply_audit_core_fk_postgres(conn)
    # Approvals idempotency: partial UNIQUE(run_id, step_id) WHERE status='pending'
    # so a CONCURRENT duplicate pending insert (the find_open_approval→
    # create_approval TOCTOU) is rejected at the data layer. Runs after the
    # approvals quorum columns exist.
    _apply_approvals_pending_unique_postgres(conn)
    # Approvals signal-delivery state: signal_delivered_at + signal_pending (+
    # partial index) so a terminal approval whose durable approve-signal delivery
    # FAILED is queued + re-delivered by the background reconciler instead of
    # wedging the run forever. Additive; after the quorum/pending columns.
    _apply_approvals_signal_state_postgres(conn)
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
    # Platform guardrail tables (spec llm-guardrails T-1): guard_policy +
    # guard_event (RLS, soft-delete) + seed the default content-safety policy from
    # the tracked fixture. Standalone tenant tables, so applied last.
    _apply_guard_tables_postgres(conn)
    # ── v3 chặng 1 wave 1 ────────────────────────────────────────────────────
    # Intent gateway (T-15): intent_example (pgvector kNN corpus) + intent_event
    # (every decision, also read by the product-funnel exporter). AFTER the
    # knowledge layer, which owns the pgvector baseline both share.
    _apply_intent_gateway_postgres(conn)
    # MCP tool hub (T-16): mcp_servers + mcp_server_tools (schema snapshot +
    # per-tool policy) + tool_invocations (the idempotency ledger that makes a
    # Temporal retry unable to double-file a company ticket) +
    # user_manager_override (the manager directory's third source). No pgvector
    # dependency; placed next to the intent gateway so the "v3 wave 1" group
    # stays together.
    _apply_mcp_hub_postgres(conn)
    # Head-office cross-tenant read policy as DATA (T-23). No row is seeded —
    # absent row = the reviewed code default in runtime/workers/ho_access.
    _apply_cross_tenant_policies_postgres(conn)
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
    _apply_unattributed_worker_postgres(conn)  # TD-0373: owner-less invocations' FK target
    # Device layer (v3-device-execution O-1, tax-reconciliation-onboarding R-4).
    _apply_device_layer_postgres(conn)
    # v3-teach-byot O-7: every published workflow has an owning digital worker
    # (registered, not one-shot: seeds can land ownerless rows; idempotent no-op).
    _apply_workflow_owner_backfill_postgres(conn)
