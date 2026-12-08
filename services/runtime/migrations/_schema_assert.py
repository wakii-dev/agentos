"""Post-migrate schema canary (split out of ``migrations/__init__.py`` for the 500-LOC
budget, spec ``kb-v2-port`` T-2; the v2 file had the same split). Re-exported from
``services.runtime.migrations``; ``apply`` resolves ``assert_required_schema`` through
the package namespace so tests can monkeypatch it.

kb-v2-port T-2 adds the v2 KB objects: the four standalone KB tables + their columns
and ``tenants.parent_slug`` are required on every database; the KB-layer objects and
the FINAL CHECK vocabularies (``_kb_vocab.FINAL_CHECKS``) are required whenever the KB
layer exists — so removing any of the eleven KB steps from ``_apply_all`` turns
``migrations.apply`` red instead of shipping a silently incomplete schema.
"""
from __future__ import annotations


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
    # kb-v2-port T-2 — needs no KB table, so required on EVERY database:
    #   * the FRT read-side parent (R-19 / OQ-6, ADR-0074);
    #   * the standalone KB dictionary/catalogue/chain columns.
    ("tenants", "parent_slug"),
    ("kb_shorthand", "kind"), ("kb_shorthand", "source_document_id"),
    ("kb_shorthand", "group_id"),
    ("kb_category", "owner_contact"), ("kb_category", "owner_department_slug"),
    ("kb_approval_stage", "category_id"), ("kb_approval_stage", "sod_mode"),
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
    # spec mcp-enabler T-4 — owner PAT per skill usage.
    "mcp_credentials", "skill_credential_bindings",
    # kb-v2-port T-2 — the four v2 KB tables that need no KB layer (no pgvector).
    "kb_shorthand", "kb_category", "kb_approval_stage", "kb_category_suggestion",
    # spec platform-feedback T-2 — "Báo lỗi & góp ý" intake.
    "platform_feedback", "platform_feedback_events", "platform_feedback_attachments",
)

# kb-v2-port T-2 (R-26) — objects that hang off the KB layer. That layer self-skips
# where pgvector is absent (``knowledge_policy_kb``), and so does every wave below, so
# these are required exactly when ``kb_document`` exists: present KB layer + a missing
# wave object = a step that silently did not run, the class this guard exists for.
KB_LAYER_PROBE = "kb_document"
KB_LAYER_TABLES = ("kb_faq_variant", "kb_table", "kb_table_row")
KB_LAYER_COLUMNS = (
    ("kb_document", "provenance"), ("kb_document", "allow_download"),
    ("kb_document", "external_url"), ("kb_document", "category_id"),
    ("kb_document", "quality_flags"), ("kb_document", "broken_space_ratio"),
    ("kb_faq", "review_note"), ("kb_faq", "approval_stage_id"),
    ("kb_faq", "section_ord"), ("kb_faq", "source_unanswered_id"),
    ("kb_faq", "near_dup_of"), ("kb_faq", "near_dup_score"),
    ("kb_faq", "needs_dup_review"),
    ("kb_intent_example", "text_folded"), ("kb_intent_example", "embedding_folded"),
    ("kb_message", "feedback_reason"), ("kb_message", "outcome"),
    ("kb_message", "outcome_reason"), ("kb_message", "next_step"),
    ("kb_message", "category_id"), ("kb_message", "department_codes"),
    ("kb_message", "turn_state"),
    ("kb_unanswered", "category_id"),
    ("kb_gate_log", "approval_stage_id"), ("kb_gate_log", "actor_role"),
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
    missing += _kb_layer_missing(conn)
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


def _column_exists(cur, table: str, column: str) -> bool:
    cur.execute(
        "SELECT 1 FROM pg_attribute "
        "WHERE attrelid = to_regclass(%s) AND attname = %s "
        "AND attnum > 0 AND NOT attisdropped",
        (table, column),
    )
    return cur.fetchone() is not None


def _kb_layer_missing(conn) -> list[str]:
    """KB-layer objects + FINAL CHECK vocabularies missing on a DB that HAS the KB layer.

    Empty when ``kb_document`` is absent (no pgvector ⇒ the KB layer and every wave
    self-skipped by design). Otherwise every wave table/column must exist and every
    constraint in ``_kb_vocab.FINAL_CHECKS`` must admit its whole vocabulary — a
    narrower definition means a write path will raise on a legitimate value.
    """
    from ._kb_vocab import FINAL_CHECKS, constraint_admits

    missing: list[str] = []
    with conn.cursor() as cur:
        cur.execute("SELECT 1 WHERE to_regclass(%s) IS NOT NULL", (KB_LAYER_PROBE,))
        if cur.fetchone() is None:
            return missing
        for table in KB_LAYER_TABLES:
            cur.execute("SELECT 1 WHERE to_regclass(%s) IS NOT NULL", (table,))
            if cur.fetchone() is None:
                missing.append(table)
        for table, column in KB_LAYER_COLUMNS:
            if not _column_exists(cur, table, column):
                missing.append(f"{table}.{column}")
    for name, (_table, _column, _writer, vocabulary) in FINAL_CHECKS.items():
        not_admitted = constraint_admits(conn, name, vocabulary)
        if not_admitted:
            missing.append(f"{name} admits {','.join(not_admitted)}")
    return missing
