"""Migration step wrappers — core platform / tenant-isolation / integrity steps.

Split out of ``migrations/__init__.py`` (MR394 Stage 11); every function body below
is BYTE-IDENTICAL to the pre-split definition. These are thin, idempotent wrappers
that delegate to a per-migration module in this package. They are invoked ONLY from
``migrations._apply_all``, which owns the applied ORDER — adding a call here without
adding it to that pipeline does nothing, and the order in this file is irrelevant.
Each wrapper stays re-exported from ``services.runtime.migrations``.
"""
from __future__ import annotations

def _apply_workflows_tenant_postgres(conn) -> None:
    """Add ``tenant_id`` to ``workflows`` so workflow list/get reads can be
    tenant-scoped (hard multi-tenant isolation — one tenant's workflows must not
    appear on another tenant's /templates list or be readable by id). Idempotent."""
    from .workflows_tenant import apply_postgres as apply_wf_tenant_pg
    apply_wf_tenant_pg(conn)


def _apply_workflow_session_link_postgres(conn) -> None:
    """Add ``activated_by_session`` to ``workflows`` for push-on-delete session cleanup."""
    from .workflow_session_link import apply_postgres as apply_wsl_pg
    apply_wsl_pg(conn)


def _apply_tasks_tenant_postgres(conn) -> None:
    """Add ``tenant_id`` to ``tasks`` so the agent Work Inbox list/get reads can
    be tenant-scoped (hard multi-tenant isolation — before this, any user with
    ``inbox.read`` saw every tenant's tasks). Idempotent."""
    from .tasks_tenant import apply_postgres as apply_tasks_tenant_pg
    apply_tasks_tenant_pg(conn)


def _apply_runs_tenant_backfill_postgres(conn) -> None:
    """Backfill ``runs.tenant_id`` from ``inputs_json->>'chain'`` so the column
    (added by value_metrics, never written by store.create_run) becomes the SQL
    isolation key for ``list_runs``. Legacy chain-less runs stay '' (visible to
    all). Idempotent + self-healing. Phase-1."""
    from .runs_tenant_backfill import apply_postgres as apply_runs_bf_pg
    apply_runs_bf_pg(conn)


def _apply_teams_tenant_backfill_postgres(conn) -> None:
    """Repair legacy team_sessions (leaked-username→chain) + workflows
    (NULL→linked-session chain) tenant tags so old drafts/activated teams reappear
    under the strict multi-tenant filters. Idempotent + conservative.
    See teams_tenant_backfill."""
    from .teams_tenant_backfill import apply_postgres as apply_teams_bf_pg
    apply_teams_bf_pg(conn)


def _apply_teams_workflow_name_backfill_postgres(conn) -> None:
    """Restore real team names on legacy activated workflows that were named by the
    detected domain (name == domain) instead of the user's team name. Pulls the name
    from the originating session. Idempotent. See teams_workflow_name_backfill."""
    from .teams_workflow_name_backfill import apply_postgres as apply_wf_name_bf_pg
    apply_wf_name_bf_pg(conn)


def _apply_policy_decisions_tenant_postgres(conn) -> None:
    """Add + backfill ``policy_decisions.tenant_id`` (from the linked run via the
    invocation) so GET /policies/decisions can be tenant-scoped (closes the P1
    cross-tenant audit-read leak). Idempotent. Phase-1."""
    from .policy_decisions_tenant import apply_postgres as apply_pd_tenant_pg
    apply_pd_tenant_pg(conn)


def _apply_approvals_tenant_postgres(conn) -> None:
    """Add + backfill ``approvals.tenant_id`` (from the parent run) so GET /inbox
    can be tenant-scoped (closes the approvals-inbox cross-tenant leak). Stamped
    at create time by ``store.create_approval``. Idempotent. Gating-MR1."""
    from .approvals_tenant import apply_postgres as apply_appr_tenant_pg
    apply_appr_tenant_pg(conn)


def _apply_approvals_quorum_postgres(conn) -> None:
    from .approvals_quorum import apply_postgres as apply_appr_quorum_pg
    apply_appr_quorum_pg(conn)


def _apply_analytics_tenant_postgres(conn) -> None:
    """Add + backfill ``tenant_id`` on ``objectives`` + ``bottleneck_snapshots``
    (= their existing ``workspace`` tenant key) so tenant isolation is a uniform
    schema invariant. Reads stay scoped by ``workspace``. Idempotent. Phase-1."""
    from .analytics_tenant import apply_postgres as apply_analytics_tenant_pg
    apply_analytics_tenant_pg(conn)


def _apply_runs_workflow_fk_postgres(conn) -> None:
    """Conditionally add the ``runs.workflow_id → workflows(id)`` FK — ONLY when
    zero orphan runs exist (else log + skip). Never breaks boot on a dirty DB.
    Idempotent. Phase-1."""
    from .runs_workflow_fk import apply_postgres as apply_runs_fk_pg
    apply_runs_fk_pg(conn)


def _apply_audit_core_tenant_postgres(conn) -> None:
    """Denormalize ``tenant_id`` onto the audit core (``agent_invocations``,
    ``contributions``, ``handoff_events``) + index + backfill from the owning
    run's tenant. Additive defense-in-depth; does NOT change Phase-1 read gates.
    Idempotent. Phase-2a."""
    from .audit_core_tenant import apply_postgres as apply_audit_tenant_pg
    apply_audit_tenant_pg(conn)


def _apply_audit_core_fk_postgres(conn) -> None:
    """Conditionally add the audit-core FKs (agent_invocations.run_id/agent_id,
    contributions.run_id, policy_decisions.invocation_id) with a documented ON
    DELETE policy. Each FK skips (logged) if its column has orphans. Never breaks
    boot on a dirty DB. Idempotent. Phase-2a."""
    from .audit_core_fk import apply_postgres as apply_audit_fk_pg
    apply_audit_fk_pg(conn)


def _apply_agent_invocations_output_postgres(conn) -> None:
    """Add ``agent_invocations.output_json`` (TEXT, nullable) so the at-least-once
    idempotency cache hit returns the REAL persisted output instead of a
    ``{_cached:True}`` sentinel that drops the fetch/agent result (MR-D / P0-5).
    Idempotent ADD COLUMN IF NOT EXISTS."""
    from .agent_invocations_output import apply_postgres as apply_ai_output_pg
    apply_ai_output_pg(conn)


def _apply_run_steps_unique_postgres(conn) -> None:
    """Add UNIQUE(run_id, step_id) to ``run_steps`` so a Temporal at-least-once
    retry of ``step_started`` UPSERTs (reuses the existing row) instead of
    inserting a PHANTOM DUPLICATE — which for an approval step dragged a duplicate
    pending approval with it (MR-F / P1-8). Dedup-safe (collapses any pre-existing
    phantom duplicates, keeping the oldest) + idempotent. Never breaks boot."""
    from .run_steps_unique import apply_postgres as apply_run_steps_unique_pg
    apply_run_steps_unique_pg(conn)


def _apply_run_steps_io_log_postgres(conn) -> None:
    """Add ``run_steps.inputs_json`` + ``log_json`` (JSONB, nullable) so
    ``step_finished`` records a step's RESOLVED inputs + per-op trace alongside
    ``outputs_json`` — one cohesive per-step record (resolve inputs ← upstream →
    run → write {inputs, outputs, log}). Idempotent ADD COLUMN IF NOT EXISTS;
    legacy rows stay NULL (API surfaces the existing no-input/empty-log state)."""
    from .run_steps_io_log import apply_postgres as apply_run_steps_io_log_pg
    apply_run_steps_io_log_pg(conn)


def _apply_agents_drop_type_id_postgres(conn) -> None:
    """Drop the vestigial ``agents.type_id`` column. It always shadowed the
    archetype column (both default to ``'action'``, both held the archetype) and no
    code branch read it to select anything — the archetype is the schema key.
    Idempotent DROP COLUMN IF EXISTS; runs in the Phase-3a hygiene block AFTER the
    ``agents`` table is fully built."""
    from .agents_drop_type_id import apply_postgres as apply_agents_drop_type_id_pg
    apply_agents_drop_type_id_pg(conn)


def _apply_agents_rename_kind_to_archetype_postgres(conn) -> None:
    """Rename ``agents.kind`` → ``agents.archetype`` (the column always held an
    archetype; finishes the one-concept-=-archetype standardization). Idempotent +
    data-preserving: renames only when the legacy ``kind`` column still exists and
    ``archetype`` does not. Invoked near the TOP of _apply_all (right after
    POSTGRES_SCHEMA, before apply_postgres) because phase4/postgres.sql indexes
    ``agents.archetype`` — see the call-site comment for the crash-loop it prevents."""
    from .agents_rename_kind_to_archetype import apply_postgres as apply_rename_pg
    apply_rename_pg(conn)


def _apply_approvals_pending_unique_postgres(conn) -> None:
    """Add the partial UNIQUE(run_id, step_id) WHERE status='pending' idempotency
    key to ``approvals`` so a CONCURRENT duplicate pending insert (the
    find_open_approval→create_approval TOCTOU) is rejected at the data layer, with
    ``create_approval`` falling back to the existing pending row via ON CONFLICT DO
    NOTHING (MR-F / P1-8 P2 hardening). Dedup-safe (collapses pre-existing
    duplicate pending groups, keeping the oldest) + idempotent. Never breaks
    boot."""
    from .approvals_pending_unique import apply_postgres as apply_appr_pending_pg
    apply_appr_pending_pg(conn)


def _apply_team_chat_messages_postgres(conn) -> None:
    """team_chat_messages — persistent per-session chat transcript for the
    AI-native teams/new chat (spec teams-new-ai-native-redesign, R-02/AC-2.1).
    Append-only, tenant-scoped; ``analysis_snapshot`` rows back the per-turn
    undo. Additive CREATE TABLE IF NOT EXISTS — safe to re-run."""
    from .team_chat_messages import apply_postgres as apply_team_chat_pg
    apply_team_chat_pg(conn)


def _apply_recording_sessions_live_postgres(conn) -> None:
    """recording_sessions_live — live record/replay session registry (spec
    browser-record-multiuser-isolation, R-6/R-8). Externalizes the in-RAM
    _active_recordings dict so the live WS can be routed to the pool process
    holding the session, concurrency counts per-tenant, and a GC can reap idle
    sessions. Ephemeral operational state; additive CREATE TABLE IF NOT EXISTS."""
    from .recording_sessions_live import apply_postgres as apply_rec_live_pg
    apply_rec_live_pg(conn)


def _apply_recording_sessions_live_owner_pod_postgres(conn) -> None:
    """Add ``recording_sessions_live.owner_pod`` — the owning api-pod address for
    owner-pod WS routing (spec recording-owner-pod-ws-routing). With api replicas>1
    the live ``/stream`` WS / ``/stop`` / ``/discard`` can land on a non-owning pod;
    it reads this column and reverse-proxies to the pod holding the (non-re-attachable)
    pooled browser context. Additive ADD COLUMN IF NOT EXISTS; runs right after the
    base recording_sessions_live table."""
    from .recording_sessions_live_owner_pod import apply_postgres as apply_rec_owner_pg
    apply_rec_owner_pg(conn)


def _apply_approvals_signal_state_postgres(conn) -> None:
    """Add ``signal_delivered_at`` + ``signal_pending`` (+ partial index WHERE
    signal_pending) to ``approvals`` so a swallowed approve signal (terminal DB
    row, undelivered durable signal) can be found + re-delivered by a background
    reconciler instead of wedging the run forever (MR-L / P1-7). Idempotent."""
    from .approvals_signal_state import apply_postgres as apply_appr_signal_pg
    apply_appr_signal_pg(conn)


def _apply_domain_schema_postgres(conn) -> None:
    """Create the 'domain' Postgres schema for domain-specific output tables.
    db_insert activities write to domain.* tables only — platform tables
    (public.runs, public.approvals, etc.) are isolated and unreachable."""
    from .domain_schema import apply_postgres as apply_domain_schema_pg
    apply_domain_schema_pg(conn)


def _apply_domain_tax_reconciliation_postgres(conn) -> None:
    """Create domain.reconciliation_results for the tax domain's db_insert steps.
    One canonical result per (tenant_id, invoice_id) enforces re-run semantics."""
    from .domain_tax_reconciliation import apply_postgres as apply_tax_recon_pg
    apply_tax_recon_pg(conn)


def _apply_domain_fx_reconciliation_postgres(conn) -> None:
    """Create domain.fx_run_log for the FX reconciliation team's db_insert step.
    One log entry per workflow run (keyed by run_id) for audit trails."""
    from .domain_fx_reconciliation import apply_postgres as apply_fx_recon_pg
    apply_fx_recon_pg(conn)


def _apply_domain_fx_reconciliation_results_postgres(conn) -> None:
    """Create domain.fx_reconciliation_results for FX pair-level reconciliation outcomes.
    One row per FX pair per run, populated by db_bulk_insert activity."""
    from .domain_fx_reconciliation_results import apply_postgres as apply_fx_results_pg
    apply_fx_results_pg(conn)


def _apply_qa_scores_postgres(conn) -> None:
    """Create the generic ``qa_scores`` table (Conversation/Document QA scoring results).
    One canonical row per (run_id, conversation_id); written by scoring.sink.PgScoreSink."""
    from .qa_scores import apply_postgres as apply_qa_scores_pg
    apply_qa_scores_pg(conn)


def _apply_domain_role_sandbox_postgres(conn) -> None:
    """Create least-privilege reader/writer roles for domain activities."""
    from .domain_role_sandbox import apply_postgres as apply_role_pg
    apply_role_pg(conn)


def _apply_index_hygiene_postgres(conn) -> None:
    """Drop the duplicate ``contributions`` indexes (verified single-column
    equivalents) and add the missing ``marketplace_revenue_ledger(tenant_id)`` +
    ``tenant_domains(domain_id)`` indexes. Idempotent. Phase-3a."""
    from .index_hygiene import apply_postgres as apply_index_hygiene_pg
    apply_index_hygiene_pg(conn)


def _apply_status_checks_postgres(conn) -> None:
    """Add status CHECK constraints on runs/run_steps/approvals/agents/ai_invocations
    (allowed set derived from the code that writes each column), added NOT VALID then
    guarded-VALIDATEd so legacy rows never break boot. Reconciles the too-narrow
    legacy ``chk_agents_status`` (was missing ``archived``). Idempotent. Phase-3a."""
    from .status_checks import apply_postgres as apply_status_checks_pg
    apply_status_checks_pg(conn)


def _apply_audit_tenant_postgres(conn) -> None:
    """Add ``tenant_id`` to ``audit_events`` so audit reads can be tenant-scoped
    (hard multi-tenant isolation — a test-run audit payload carrying one tenant's
    data must not be readable by another). Idempotent."""
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT ''")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_events_tenant ON audit_events(tenant_id, id DESC)")
    conn.commit()


def _apply_sessions_target_source_postgres(conn) -> None:
    """Add ``sessions.target_source`` so the typed probe reports where the probe target
    came from (catalog / explicit / captured) instead of guessing at probe time.
    Additive ``ADD COLUMN IF NOT EXISTS``; legacy rows stay NULL → closed ``none``
    sentinel. Idempotent."""
    from .sessions_target_source import apply_postgres as apply_sessions_target_source_pg
    apply_sessions_target_source_pg(conn)


def _apply_sessions_observed_auth_gate_postgres(conn) -> None:
    """Add ``sessions.observed_auth_gate`` (+ ``_at``) — the cached differential auth-gate
    that lets a pattern-null re-probe skip opening a second anonymous context (R-10 / D-5).
    Additive ``ADD COLUMN IF NOT EXISTS``; legacy rows stay NULL → a live differential
    runs and refreshes them. Idempotent."""
    from .sessions_observed_auth_gate import apply_postgres as apply_sessions_obs_gate_pg
    apply_sessions_obs_gate_pg(conn)


def _apply_sessions_last_probe_alive_postgres(conn) -> None:
    """Add ``sessions.last_probe_alive_at`` — the probe-alive evidence timestamp (R-11 / D-6).
    When a probe finds the session ALIVE, it stamps this column so the badge can show
    "ready" without a compiled success pattern. Additive ``ADD COLUMN IF NOT EXISTS``;
    legacy rows stay NULL (no probe evidence). Idempotent."""
    from .sessions_last_probe_alive import apply_postgres as apply_sessions_probe_alive_pg
    apply_sessions_probe_alive_pg(conn)


def _apply_session_remediations_postgres(conn) -> None:
    """Create ``session_remediations`` — the durable pre-revoke repair snapshot that
    carries its own immutable ``tenant_id``/``owner_subject`` authority, the closed
    four-variant target union, a 30-minute forensic marker and applied-state iff invariant.
    New table + named checks + a partial unique index; purely additive. Idempotent."""
    from .session_remediations import apply_postgres as apply_session_remediations_pg
    apply_session_remediations_pg(conn)


def _apply_session_remediations_legacy_reconcile_postgres(conn) -> None:
    """Restore one original legacy expired snapshot per source, losslessly and once.

    Runs only after ``session_remediations`` exists. Duplicate losers and groups already
    covered by pending/applied history are durably marked so later boots cannot revive
    them after the canonical winner is consumed.
    """
    from .session_remediations_legacy_reconcile import apply_postgres as apply_legacy_pg
    apply_legacy_pg(conn)
