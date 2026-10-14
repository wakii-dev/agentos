"""Postgres schema for the AgentOps runtime store.

9 normalized tables for multi-agent platform (MA-0):
agents, capabilities, agent_capabilities, agent_invocations,
policy_decisions, idempotency_keys, handoff_events, evidence_refs, contributions.

Plus the original 5 tables (runs, run_steps, approvals, audit_events, artifacts, sessions).

Layout (MR394 Stage 11 — behavior-preserving split, no DDL/order change):

  * ``base_schema.POSTGRES_SCHEMA`` — the ordered base DDL statement list, applied
    first by ``_apply_all``.
  * ``_steps_core`` / ``_steps_platform`` — the idempotent per-migration step
    wrappers (and the ``phase4/postgres.sql`` loader ``apply_postgres``).
  * this module — the REGISTRY: the advisory-locked runner ``apply``, the deploy
    ledger ``record_version``, and ``_apply_all``, which is the single source of
    truth for the applied ORDER of every step.

Every name that existed before the split is re-exported here, so the historical
import surface (``migrations.POSTGRES_SCHEMA``, ``migrations.apply``,
``migrations.apply_postgres``, ``migrations.record_version``,
``migrations._apply_<step>_postgres``, ``migrations._MIGRATION_ADVISORY_LOCK``) is
unchanged for the runtime bootstrap, ``services/runtime/migrate.py``, tests and
scripts. ``apply`` and ``_apply_all`` deliberately stay in this module: ``apply``
resolves ``_apply_all`` through this module's namespace (tests substitute it), and
``_apply_all``'s source text is the structural guard for step ordering.
"""
from __future__ import annotations

from .base_schema import POSTGRES_SCHEMA
from ._apply_guard import (  # noqa: F401  (package surface — see _apply_guard docstring)
    apply_once,
    ensure_schema,
    reset_applied_cache,
    schema_applied,
)
from ._steps_core import (
    _apply_workflows_tenant_postgres,
    _apply_workflow_session_link_postgres,
    _apply_tasks_tenant_postgres,
    _apply_runs_tenant_backfill_postgres,
    _apply_teams_tenant_backfill_postgres,
    _apply_teams_workflow_name_backfill_postgres,
    _apply_policy_decisions_tenant_postgres,
    _apply_approvals_tenant_postgres,
    _apply_approvals_quorum_postgres,
    _apply_analytics_tenant_postgres,
    _apply_runs_workflow_fk_postgres,
    _apply_audit_core_tenant_postgres,
    _apply_audit_core_fk_postgres,
    _apply_agent_invocations_output_postgres,
    _apply_run_steps_unique_postgres,
    _apply_run_steps_io_log_postgres,
    _apply_agents_drop_type_id_postgres,
    _apply_agents_rename_kind_to_archetype_postgres,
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
    _apply_status_checks_postgres,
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
    _apply_agent_recordings_postgres,
    _apply_human_tasks_postgres,
    _apply_persistence_migration_postgres,
    _apply_value_metrics_postgres,
    _apply_cross_domain_orchestration_postgres,
    _apply_flow_diagnosis_goals_postgres,
    _apply_knowledge_layer_postgres,
    _apply_agent_memory_postgres,
    _apply_agent_type_proposals_postgres,
    _apply_domain_pack_review_postgres,
    _apply_tenants_postgres,
    _apply_domains_postgres,
    _apply_user_domain_assignments_postgres,
    _apply_rbac_permissions_postgres,
    _apply_marketplace_postgres,
    _apply_sot_closeout_postgres,
    _apply_departments_longchau_cleanup_postgres,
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
)
REQUIRED_TABLES = (
    "session_remediations", "portal_catalog", "reconciliation_projections",
    "reconciliation_projection_revisions", "unverified_questions",
    "unverified_resolutions", "unverified_answers", "resolution_dispatch_outbox",
    "resolution_step_attempts",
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
    if missing:
        raise RuntimeError(
            "migrations reported success but the schema is incomplete: "
            + ", ".join(sorted(missing))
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
    """Apply schema to a psycopg connection (Postgres). Includes Phase 4A + AI + Multi-tenant."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_SCHEMA:
            cur.execute(ddl)
    conn.commit()
    # Taxonomy rename MUST run here — BEFORE apply_postgres. ``apply_postgres`` loads
    # phase4/postgres.sql which references ``agents.archetype`` (``CREATE INDEX
    # idx_agents_archetype ON agents(archetype)``). On a legacy DB whose ``agents``
    # still has the old ``kind`` column, that index DDL raises
    # ``UndefinedColumn: column "archetype" does not exist`` and crashes boot — which
    # pre-empts the rename if it is ordered later, leaving the DB permanently stuck on
    # ``kind`` (every redeploy crash-loops at the same line). Running the rename first
    # (idempotent: no-op on a fresh/renamed DB; data-preserving) lets every downstream
    # ``archetype`` reference resolve. Same connection ⇒ the renamed column is visible
    # to apply_postgres without an intervening commit. (Root-cause fix 2026-06-16;
    # previously this call sat dead-last in _apply_all and never executed on legacy DBs.)
    _apply_agents_rename_kind_to_archetype_postgres(conn)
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
    _apply_agent_recordings_postgres(conn)
    _apply_human_tasks_postgres(conn)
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
    _apply_agent_memory_postgres(conn)
    _apply_agent_type_proposals_postgres(conn)
    _apply_domain_pack_review_postgres(conn)
    _apply_tenants_postgres(conn)
    _apply_domains_postgres(conn)
    # AFTER domains (FK → domains.slug), BEFORE anything that may read it.
    _apply_user_domain_assignments_postgres(conn)
    _apply_rbac_permissions_postgres(conn)
    _apply_marketplace_postgres(conn)
    _apply_sot_closeout_postgres(conn)
    # Corrective: remove the mis-modeled ``longchau`` DEPARTMENT row (a tenant brand
    # placed in a global department slot). Runs AFTER the sot_closeout seed (which
    # created + seeded ``departments``) so the DELETE targets an existing table.
    _apply_departments_longchau_cleanup_postgres(conn)
    _apply_audit_tenant_postgres(conn)
    _apply_workflows_tenant_postgres(conn)
    _apply_workflow_session_link_postgres(conn)
    _apply_workflow_presentation(conn)
    _apply_v2_upload_objects(conn)
    _apply_tasks_tenant_postgres(conn)
    # ── Phase-1: tenant isolation as a schema invariant ──────────────────
    # Order matters: runs backfill first (it populates runs.tenant_id), then
    # policy_decisions (backfills from runs.tenant_id via the invocation), then
    # analytics (objectives/bottleneck = workspace), then the workflow FK
    # (conditional on zero orphans, never breaks boot).
    _apply_runs_tenant_backfill_postgres(conn)
    _apply_teams_tenant_backfill_postgres(conn)
    _apply_teams_workflow_name_backfill_postgres(conn)
    _apply_policy_decisions_tenant_postgres(conn)
    _apply_approvals_tenant_postgres(conn)
    # Quorum + escalation columns on approvals (governance-policy enforcement).
    # Additive ADD COLUMN IF NOT EXISTS; safe after the tenant column lands.
    _apply_approvals_quorum_postgres(conn)
    _apply_analytics_tenant_postgres(conn)
    _apply_runs_workflow_fk_postgres(conn)
    # ── Phase-2a: referential integrity + tenant denormalization on the audit
    # core. Runs AFTER the runs backfill (so runs.tenant_id is populated before
    # the audit-core backfill reads it) and after the base schema (runs/agents
    # exist for the FKs). Tenant denorm first (additive), then the conditional
    # FKs (skip on orphans, never break boot).
    _apply_audit_core_tenant_postgres(conn)
    _apply_audit_core_fk_postgres(conn)
    # MR-D / P0-5: persist the real invocation output so the at-least-once
    # idempotency cache returns the prior output (not a {_cached:True} sentinel
    # that silently drops the fetch/agent result). Additive ADD COLUMN IF NOT
    # EXISTS — safe after the audit core exists.
    _apply_agent_invocations_output_postgres(conn)
    # TD-0154: allow agent_invocations.agent_id to be NULL so a dynamic-team step
    # (whose persona is NOT in the agents registry) still records an invocation,
    # decoupled from the agent_id FK — instead of the FK rejecting the write and the
    # invocation being swallowed to a WARNING (a successful run wrote ZERO
    # agent_invocations → empty AgentOps audit/telemetry). Additive ALTER; idempotent;
    # runs right after the output-column add (both touch agent_invocations, after the
    # audit-core FK above so the RESTRICT FK — NULL-exempt — is already in place).
    from .agent_invocations_agent_id_nullable import (
        apply_postgres as apply_ai_agent_nullable_pg,
    )
    apply_ai_agent_nullable_pg(conn)
    # MR-F / P1-8: run_steps idempotency. UNIQUE(run_id, step_id) so a Temporal
    # at-least-once retry of step creation UPSERTs the existing row instead of
    # inserting a phantom duplicate (which dragged a duplicate pending approval
    # with it). Dedup-safe + idempotent; runs after the base schema exists.
    _apply_run_steps_unique_postgres(conn)
    _apply_run_steps_io_log_postgres(conn)
    # MR-F / P1-8 (P2): approvals idempotency. Partial UNIQUE(run_id, step_id)
    # WHERE status='pending' so a CONCURRENT duplicate pending insert (the
    # find_open_approval→create_approval TOCTOU) is rejected at the data layer.
    # Dedup-safe + idempotent; runs after the approvals quorum columns exist.
    _apply_approvals_pending_unique_postgres(conn)
    # MR-L / P1-7: approvals signal-delivery state. signal_delivered_at +
    # signal_pending (+ partial index WHERE signal_pending) so a terminal approval
    # whose durable approve-signal delivery FAILED is queued + re-delivered by the
    # background reconciler instead of wedging the run forever. Additive ADD COLUMN
    # IF NOT EXISTS; runs after the approvals quorum/pending columns exist.
    _apply_approvals_signal_state_postgres(conn)
    from .ai_team_audit import apply_postgres as apply_ai_team_audit_pg
    apply_ai_team_audit_pg(conn)
    # Persistent chat transcript for the teams/new AI-native chat (R-02/AC-2.1).
    # Runs alongside the other team-session tables; additive + idempotent.
    _apply_team_chat_messages_postgres(conn)
    # Live record/replay session registry (multi-user isolation, R-6/R-8).
    _apply_recording_sessions_live_postgres(conn)
    # Owner api-pod address for owner-pod WS routing (recording-owner-pod-ws-routing).
    _apply_recording_sessions_live_owner_pod_postgres(conn)
    # ── Phase-3a: schema hygiene. Runs LAST so every table it touches
    # (contributions, marketplace_revenue_ledger, tenant_domains, runs, run_steps,
    # approvals, agents, ai_invocations) already exists. Index cleanup first, then
    # the guarded status CHECK constraints (NOT VALID → guarded VALIDATE, never
    # breaks boot on a dirty/live DB).
    _apply_index_hygiene_postgres(conn)
    _apply_status_checks_postgres(conn)
    # Schema hygiene: drop the vestigial ``agents.type_id`` column (always shadowed
    # the archetype; never a behaviour selector). Idempotent DROP COLUMN IF EXISTS.
    _apply_agents_drop_type_id_postgres(conn)
    # NOTE: the agents.kind → archetype rename now runs near the TOP of _apply_all
    # (before apply_postgres), because phase4/postgres.sql references agents.archetype.
    # See the comment at that call site. Do NOT re-add the rename here.
    # Per-user notification channel prefs (backs GET/PUT /me/notifications/channels).
    _apply_user_notification_prefs_postgres(conn)
    # D4: workflow-scoped session + recording bindings (cross-workflow leak fix).
    _apply_workflow_session_bindings_postgres(conn)
    # MR394 package 2B: sessions.target_source — the server-resolved provenance of the
    # probe target, persisted at creation so the typed ProbeOutcome never guesses it.
    # Additive + idempotent; runs last because it only touches the existing table.
    _apply_sessions_target_source_postgres(conn)
    # R-10 / D-5: sessions.observed_auth_gate (+ _at) — the cached differential auth-gate,
    # so a pattern-null re-probe can skip opening a second anonymous context. Additive +
    # idempotent; placed immediately after target_source and before portal catalog/remediation
    # schema work (the legacy reconciliation is intentionally after that schema).
    _apply_sessions_observed_auth_gate_postgres(conn)
    # R-11 / D-6: sessions.last_probe_alive_at — probe-alive evidence so the badge can
    # show "ready" for a pattern-null session that a live probe proved alive. Additive +
    # idempotent; placed immediately after observed_auth_gate (same session-probe block).
    _apply_sessions_last_probe_alive_postgres(conn)
    # TD-0140: portal_catalog was the last shared-by-accident table on the session path.
    # Self-service registration makes it user-writable, so a shared row would let one
    # tenant set the probe target + ALIVE oracle for another's sessions. Fan it out to
    # one copy per tenant. Ordered HERE — before the remediation schema and its
    # post-schema reconciliation — and necessarily before the policy backfill, which
    # joins the catalog and now matches on tenant too.
    _apply_portal_catalog_tenant(conn)
    # TD-0078: converge any legacy non-lowercase ``source_system`` slug to the canonical
    # lowercase the write door + every lookup now use (a mixed-case slug otherwise missed
    # the case-sensitive catalog lookup → session unknown/UNPROBEABLE). Idempotent +
    # collision-safe; runs right after the per-tenant fan-out (needs the (tenant_id,
    # source_system) PK) and BEFORE the policy backfill, which joins the catalog.
    _apply_portal_catalog_source_system_lowercase(conn)
    # MR394 package 2B (operation 4): session_remediations — the durable pre-revoke
    # snapshot behind an opaque remediation id. It must exist before the compatibility
    # reconciliation below can inspect historical rows.
    _apply_session_remediations_postgres(conn)
    # MR406 follow-up: old request paths durably swept overdue pending rows to expired.
    # Restore the oldest ORIGINAL immutable snapshot once when no current pending/applied
    # competitor exists; mark duplicate/covered history so a later boot cannot revive it.
    _apply_session_remediations_legacy_reconcile_postgres(conn)
    # 2026-07-27 regression audit: every legacy session carried a blank probe policy,
    # which the typed producer types as unknown and which now REFUSES runs. Converge the
    # stored rows from the portal catalog once the target_source column exists.
    # Idempotent: a rerun updates zero rows.
    _apply_sessions_policy_backfill(conn)
    # ER-2 generic reconciliation read model. Kept outside runtime/store.py and
    # installed last because it has no dependency on later migration steps.
    _apply_reconciliation_projections(conn)
    # ER-3 questions/answers/resolutions depend on runs and the ER-2 revision store.
    _apply_unverified_resolutions(conn)
    # Period dataset store + catalog (spec: dataset-persist-activity, implements parent
    # T-2). MUST run AFTER portal_catalog_tenant (above) — dataset_catalog's composite FK
    # (tenant, portal) references portal_catalog's per-tenant PK (tenant_id, source_system)
    # which that migration installs. Creates domain.dataset_catalog + the partitioned
    # domain.period_dataset_records. Idempotent.
    _apply_domain_period_dataset(conn)
    # Completeness evidence depends on dataset_catalog and is intentionally applied
    # immediately after the period data plane it guards.
    _apply_dataset_completeness(conn)
    # Platform guardrail tables (spec llm-guardrails T-1): guard_policy + guard_event
    # (RLS, soft-delete) + seed the default content-safety policy from the tracked
    # fixture. Standalone tenant tables (no FK to other steps), so applied last.
    _apply_guard_tables_postgres(conn)
