"""ONE source of the AgentOS **v3 core** status/enum vocabulary — closes **B-P0-2**.

Scope (TD-0433): this module owns the CHECKs of the v3 core tables
(``agentos_core.OWNED_TABLES``) plus the few shared tables listed at the bottom of
``VOCAB``. It is NOT yet the single source for every CHECK in the schema: some
carried platform tables still declare their CHECK inline in their own module
(e.g. ``base_schema``, ``flow_diagnosis_goals``, ``session_remediations`` and the
``phase4b``/``phase4c`` SQL). Pull such a CHECK in here when its table is next
touched — do not assume a status column absent from ``VOCAB`` is unconstrained.

Why this module exists
======================
AgentOps v2 spread lifecycle vocabularies across four places: an inline
``CREATE TABLE`` CHECK, a later ``migrations/status_checks.py`` that *widened* it
NOT VALID, a Python enum, and application-level validation. They drifted — the
documented symptom being a ``chk_agents_status`` that allowed only
``active/disabled/deprecated`` while ``DELETE /agents/{id}`` wrote ``archived``
(a latent write failure), and a ``DROP CONSTRAINT IF EXISTS workflows_status_check``
guessing a constraint name that never existed.

AgentOS v3 therefore derives **both** the DDL and the application-layer validation
from the tables below, so DDL ≡ vocabulary *by construction* (there is no second
list to forget). ``agentos_core`` renders every ``CONSTRAINT … CHECK`` from
:func:`check_clause`; application code reads :func:`values`.

Rules encoded here (SDD ch.2.3, callout B-P0-2)
-----------------------------------------------
1. **Explicit constraint name**, declared inline in ``CREATE TABLE`` — never a
   ``DROP CONSTRAINT`` that guesses a server-generated name. Default pattern is
   ``chk_<table>_<column>``; where SDD ch.2.3 writes a shorter name verbatim
   (e.g. ``chk_schedules_pin``) that exact name is pinned via ``name=``.
2. **The set must cover every value v3 code writes** — including ``degraded`` for
   a step that ran on a user's machine (ch.5) and ``deprecated`` for a worker.
3. One vocabulary, one owner. A test that compares ``pg_get_constraintdef`` against
   these tuples goes red the moment the two sides diverge.

Not a status: pure range checks (``delegation_level BETWEEN 0 AND 5``) stay inline
in the DDL — they have no value list to share.
"""
from __future__ import annotations

from typing import NamedTuple


class Enum(NamedTuple):
    """One CHECK-constrained column: its allowed values + its constraint name."""

    values: tuple[str, ...]
    name: str = ""  # "" → derive as chk_<table>_<column>


def _n(table: str, column: str, override: str = "") -> str:
    return override or f"chk_{table}_{column}"


# table → column → Enum.  Grouped in the order ``agentos_core`` creates the tables.
VOCAB: dict[str, dict[str, Enum]] = {
    # ── Organisation ────────────────────────────────────────────────────────
    "org_units": {
        "kind": Enum(("division", "department", "unit")),
    },
    # ── Digital workforce ───────────────────────────────────────────────────
    "workers": {
        # 4 values kept deliberately (SDD 2.2 fact-fix #5): v2's chk_agents_status
        # vocabulary is NOT narrowed to ('active','suspended','archived').
        "status": Enum(("active", "disabled", "deprecated", "archived")),
        "visibility": Enum(("personal", "department", "tenant", "ho")),
        "workplace": Enum(("cluster", "workstation", "any")),
    },
    "worker_invocations": {
        # SDD 2.3 proposes ('success','failure','denied'). The carried v3 writers
        # (verified 2026-10-15) also write 'queued' (_run_lifecycle_service rerun),
        # 'running' (worker runtime / replay start), 'succeeded' (governance gate,
        # routes_internal finish) and ReplayResult.status ∈ {'success','failed'}.
        # Per rule 2 the CHECK is the UNION — a narrower set would reject a write
        # the running code performs. TD: normalise the writers onto
        # succeeded/failed/denied, then narrow this tuple (see handoff ledger).
        "status": Enum(("queued", "running", "succeeded", "success",
                        "failed", "failure", "denied")),
    },
    "worker_memory": {
        "kind": Enum(("short_term", "long_term", "episodic", "semantic", "procedural")),
    },
    # ── Skills ──────────────────────────────────────────────────────────────
    "skill_types": {
        "origin": Enum(("builtin", "proposal")),
    },
    "skill_type_proposals": {
        "status": Enum(("pending", "approved", "rejected", "withdrawn")),
    },
    "skills": {
        "status": Enum(("draft", "tested", "published", "deprecated", "archived")),
        "visibility": Enum(("personal", "department", "tenant", "ho")),
    },
    "skill_recordings": {
        # SDD 2.3 lists draft/tested/active/deprecated/archived; the carried
        # recording lifecycle also writes 'needs_rerecord' (v2 widened its CHECK
        # for exactly that) ⇒ included per rule 2.
        "status": Enum(("draft", "tested", "active", "deprecated", "archived",
                        "needs_rerecord")),
        # B 2026-10-21 (TD-0674): what replaying the recording does to the portal.
        # Nullable — NULL is "never classified" and is treated as 'write'
        # (``devices/recording_effect.effect_of``); a CHECK lets NULL through.
        "effect": Enum(("read", "write")),
    },
    # ── Workflows + immutable versions ──────────────────────────────────────
    "workflows": {
        # v3 lifecycle vocabulary from CREATE TABLE onwards — v2's
        # ('draft','active','archived') is a *source* value set for the ETL, which
        # maps 'active' → 'published' with a count (SDD 2.5, fact-fix #1).
        "status": Enum(("draft", "tested", "published", "deprecated", "archived")),
        "visibility": Enum(("personal", "department", "tenant", "ho")),
    },
    "workflow_schedules": {
        "pin_policy": Enum(("latest_published", "pinned"), name="chk_schedules_pin"),
        "status": Enum(("active", "paused", "archived"), name="chk_schedules_status"),
        # Carried v2 column (routes_workflows_schedule writes it).
        "schedule_mode": Enum(("auto", "manual", "paused"),
                              name="chk_workflow_schedules_mode"),
    },
    # ── Shift record (typed — B-P1-06) ──────────────────────────────────────
    "runs": {
        # 'degraded' = a step fell back off the user's machine (ch.5) and the run
        # continues in a resolvable state; 'awaiting_approval' = HITL gate;
        # 'awaiting_login' = BYOT gate (v3-teach-byot O-5): the person this run acts
        # for has no live login session, so the shift PARKS — non-terminal on purpose,
        # so it keeps awaiting_login → running → succeeded (unlike 'degraded', which
        # Store.set_run_status treats as terminal and would wedge the row).
        # 'partially_failed' = a map step whose items were collected
        # (``on_item_error="collect"``) ended with ≥1 item ok AND ≥1 failed (spec
        # cowork-sheet-row-enrich H6/H10): TERMINAL, like 'succeeded', but the person
        # is told which rows failed and why.
        # Widened on existing databases by migrations/run_awaiting_login, whose
        # DROP/ADD re-renders this tuple — so a value added here converges every DB.
        "status": Enum(("pending", "running", "awaiting_approval", "awaiting_login",
                        "degraded", "succeeded", "partially_failed", "failed",
                        "cancelled")),
    },
    "run_steps": {
        "status": Enum(("running", "succeeded", "failed", "skipped", "degraded")),
    },
    # ── Report-an-error + upgrade proposals ─────────────────────────────────
    "issues": {
        "kind": Enum(("wrong_output", "wrong_skill", "outdated", "other")),
        "status": Enum(("open", "triaged", "fixing", "fixed", "rejected", "closed")),
    },
    "upgrade_proposals": {
        "target_kind": Enum(("workflow", "skill"), name="chk_upgrade_target"),
        "status": Enum(("open", "accepted", "deferred", "rejected"),
                       name="chk_upgrade_status"),
    },
    # ── Linked machines / edge execution (ch.5) ─────────────────────────────
    "edge_devices": {
        "status": Enum(("pending", "active", "revoked", "expired")),
    },
    "edge_pairings": {
        "status": Enum(("issued", "consumed", "expired", "cancelled")),
    },
    "edge_jobs": {
        # 'op' is REMOVED on purpose (B 2026-10-14 §3): there is no interpreter on
        # the user's machine; deterministic ops run in the cluster.
        # spec teach-recorded-workflow-e2e D-14: 'replay_test' (a trial replay of a
        # taught step — linked to edge_test_replays, no run), 'session_probe' (is the
        # login still alive on that machine? — linked to device_session_probes) and
        # 'open_login' (open the sign-in page for the owner). Widened on existing
        # databases by migrations/edge_jobs_teach_kinds.
        "kind": Enum(("replay_web", "record_web", "file_read", "file_write",
                      "desktop_action", "replay_test", "session_probe", "open_login",
                      # spec cowork-folder-transfer: a granted folder on the machine.
                      "file_list", "file_upload", "file_move")),
        "status": Enum(("queued", "leased", "running", "succeeded", "failed",
                        "degraded", "resolved", "cancelled")),
    },
    "edge_policy_packs": {
        "scope_kind": Enum(("tenant", "user", "device"), name="chk_edge_packs_scope"),
        "status": Enum(("draft", "active", "retired"), name="chk_edge_packs_status"),
    },
    # ── Tables owned by other migration modules, vocabulary shared here ─────
    # spec mcp-enablement R-13 (migrations/edge_write_approvals.py): one row per form
    # submit on a machine (kept, never deleted) + the standing "Tự duyệt" approvals.
    "edge_write_confirmations": {
        "status": Enum(("pending", "confirmed", "cancelled", "expired",
                        "auto_approved", "refused"), name="chk_edge_write_conf_status"),
        "mode": Enum(("manual", "standing"), name="chk_edge_write_conf_mode"),
    },
    "edge_standing_approvals": {
        "status": Enum(("active", "revoked", "invalidated"),
                       name="chk_edge_standing_status"),
    },
    # spec teach-recorded-workflow-e2e D-14 — one module per table under migrations/.
    "workflow_param_sets": {
        "status": Enum(("active", "archived"), name="chk_workflow_param_sets_status"),
        "login_policy": Enum(("fresh", "shared"), name="chk_workflow_param_sets_login"),
    },
    "edge_test_replays": {
        "verdict": Enum(("pending", "pass", "fail", "error"),
                        name="chk_edge_test_replays_verdict"),
    },
    "device_session_probes": {
        "result": Enum(("pending", "ok", "login_required", "offline", "error"),
                       name="chk_device_session_probes_result"),
        "profile_mode": Enum(("default", "isolated"),
                             name="chk_device_session_probes_profile"),
    },
    "notify_recipients": {
        "role": Enum(("owner", "extra"), name="chk_notify_recipients_role"),
        "status": Enum(("active", "removed"), name="chk_notify_recipients_status"),
    },
    "run_summaries": {
        "narrative_status": Enum(("verified", "held", "none"),
                                 name="chk_run_summaries_narrative"),
    },
    # spec cowork-sheet-row-enrich H8/H9 — one module per table under migrations/.
    "chat_attachments": {
        # Soft-delete: a removed attachment keeps its row (audit) and its object key.
        "status": Enum(("active", "removed"), name="chk_chat_attachments_status"),
    },
    # spec platform-feedback T-2 — "Báo lỗi & góp ý" (mirrored by runtime/feedback).
    "platform_feedback": {
        "category": Enum(("bug", "how_to", "suggestion")),
        "severity": Enum(("blocker", "major", "minor")),
        "status": Enum(("received", "triaging", "need_info", "in_progress", "resolved",
                        "not_a_bug", "duplicate", "closed")),
    },
    "platform_feedback_events": {
        "actor_kind": Enum(("reporter", "team", "system", "lead")),
        "kind": Enum(("created", "status_changed", "reply")),
    },
    "platform_feedback_attachments": {
        "kind": Enum(("screenshot", "recording", "file")),
        # Soft-delete: a removed attachment keeps its row (audit) and its object key;
        # an expired one (R-16 retention sweep) keeps its row, its object is deleted.
        "status": Enum(("active", "removed", "expired")),
    },
    # spec work-intake T-2 — "Đăng ký Oshin số" (mirrored by runtime/work_intake).
    "work_intake": {
        # vaccine = Tiêm chủng LC, lab = Lab (tenant long_chau); which tenant sees
        # which mode is ``work_intake.TENANT_WORKPLACE_OPTIONS``.
        "workplace_mode": Enum(("office", "fptshop", "longchau", "vaccine", "lab")),
        "status": Enum(("draft", "asking", "submitted", "triaging", "need_info", "approved",
                        "in_build", "live", "rejected", "duplicate", "withdrawn")),
        # NULL until the team approves (teach|factory|kb) or rejects (not_fit).
        "lane": Enum(("teach", "factory", "kb", "not_fit")),
    },
    "work_intake_events": {
        "actor_kind": Enum(("submitter", "team", "system")),
        "kind": Enum(("created", "status_changed", "reply", "duplicate_checked",
                      "duplicate_ack", "lane_set", "teach_linked", "live_linked",
                      "updated")),  # updated = a team PATCH of accounts / duplicate_of (D22)
    },
    "work_intake_attachments": {
        "role": Enum(("input", "result", "other")),
        # removed = taken off by the submitter (object kept until the sweep);
        # expired = the retention sweep deleted the object (the row stays).
        "status": Enum(("active", "removed", "expired")),
    },
    # spec cowork-chat-sessions H1 §1 — Cowork conversations stored server-side.
    "cowork_conversations": {
        "title_source": Enum(("auto", "user"), name="chk_cowork_conversations_title_source"),
        # Soft-delete: a hidden thread keeps its rows (OQ-2).
        "status": Enum(("active", "hidden"), name="chk_cowork_conversations_status"),
    },
    "cowork_turns": {
        "role": Enum(("user", "assistant", "notice"), name="chk_cowork_turns_role"),
    },
    "cowork_conversation_links": {
        "kind": Enum(("run", "teach", "confirm"), name="chk_cowork_conversation_links_kind"),
    },
    # spec cowork-folder-transfer — migrations/file_transfers.py.
    "file_transfers": {
        "state": Enum(("pending", "sending", "uploaded", "confirmed", "moved", "failed",
                       "uncertain"),
                      name="chk_file_transfers_state"),
    },
    "device_site_grants": {
        # What the grant lets a machine job do on the origin. Only 'read' today
        # (OQ-11: reading a page needs the person's consent per person × origin).
        # Revocation is ``revoked_at`` (soft-delete), not a scope value.
        "scope": Enum(("read",), name="chk_device_site_grants_scope"),
    },
    "approvals": {
        # 'cancelled' = the run ended before anyone decided (#2111, ``runtime.run_waits``);
        # existing DBs get it through ``migrations/approvals_run_ended.py``.
        "status": Enum(("pending", "approved", "rejected", "cancelled")),
    },
    # spec approvals-rejected-block-failed-runs — migrations/approvals_ticket_guard.py.
    "ticket_scan_blocks": {
        # 'released' = "Cho quét lại": the row stays as history, a new rejection opens a new row.
        "status": Enum(("active", "released")),
    },
    "auto_run_failures": {
        # 'open' is the only visible state; every other value is hidden history (R-5).
        "status": Enum(("open", "superseded", "rerun_requested", "resolved_rerun",
                        "resolved_manual")),
        # What a person must do for a "waiting for a person" fault (OQ-2); NULL = none.
        "hint_code": Enum(("pat", "sso")),
        # GitLab #2489: a system fault, or a stop the AI was not sure about (needs a person).
        "kind": Enum(("system", "needs_review")),
    },
    "run_held_writes": {
        # Which door held the write (= ``run_faults.DOORS``): an MCP write or a handoff.
        "kind": Enum(("mcp_write", "handoff")),
    },
    "ai_invocations": {
        "status": Enum(("success", "failure", "circuit_open")),
    },
    "contributions": {
        "role": Enum(("contributor", "reviewer", "accountable", "delegator")),
    },
    "human_tasks": {
        "status": Enum(("pending", "completed", "expired", "cancelled")),
    },
    # ── Skill marketplace / domain packs (publish → install → upgrade) ──────
    "marketplace_listing": {
        "status": Enum(("draft", "pending_review", "published", "suspended", "archived")),
        "pricing_model": Enum(("free", "one_time", "subscription", "usage", "revenue_share")),
    },
    "marketplace_install": {
        # OQ-20 closes the loop: an install is MATERIALIZED, can be upgraded to a
        # newer listing version, and can be uninstalled — so the row is a lifecycle,
        # not a one-shot fact. 'failed' keeps a partial materialisation visible
        # instead of silently leaving half-created entities behind.
        "status": Enum(("installed", "upgraded", "uninstalled", "failed")),
    },
    "marketplace_install_entities": {
        "entity_kind": Enum(("workflow", "skill", "skill_type", "worker", "knowledge")),
        "state": Enum(("materialized", "replaced", "removed")),
    },
}


#: ``runs.status`` values where a shift is PARKED waiting for a PERSON (approval / login):
#: non-terminal, resumed by signal, legitimately waiting for days — so the stale-run reaper
#: never fails it (#2111) and the chat relay ends the turn on it. ONE source for
#: ``Store.reap_stale_runs`` and ``chat_card_schema.PARKED_RUN_PHASES``.
RUN_PARKED_STATUSES: tuple[str, ...] = ("awaiting_approval", "awaiting_login")


def values(table: str, column: str) -> tuple[str, ...]:
    """Allowed values for ``table.column``. Raises KeyError when unknown — a typo
    must fail loud at import/DDL-render time, never silently widen a constraint."""
    return VOCAB[table][column].values


def constraint_name(table: str, column: str) -> str:
    """Explicit constraint name for ``table.column`` (rule 1)."""
    return _n(table, column, VOCAB[table][column].name)


def in_list(table: str, column: str) -> str:
    """SQL value list, e.g. ``'draft', 'published'``. Values are code-controlled
    identifiers from this module — never user input — so literal interpolation is
    safe here (and unavoidable: DDL cannot be parameterised)."""
    return ", ".join("'" + v + "'" for v in values(table, column))


def check_clause(table: str, column: str) -> str:
    """Inline ``CREATE TABLE`` fragment: a NAMED CHECK over the full value set."""
    return (
        f"CONSTRAINT {constraint_name(table, column)} "
        f"CHECK ({column} IN ({in_list(table, column)}))"
    )


def tables() -> tuple[str, ...]:
    """Every table with a shared vocabulary (test seam for the DDL↔vocab guard)."""
    return tuple(VOCAB)


__all__ = [
    "Enum",
    "RUN_PARKED_STATUSES",
    "VOCAB",
    "check_clause",
    "constraint_name",
    "in_list",
    "tables",
    "values",
]
