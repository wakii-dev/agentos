"""Migration: ONE idempotent schema change set for ``docs/specs/kb-doc-faq-lifecycle.html``.

T-1 of the spec — the DATA layer of the document / FAQ lifecycle (UC1–UC13, BR-01..BR-19).
Every column / table / CHECK / seed row the later stages (rules, serving gate, daily job,
metrics, Portal) need lands HERE, so no later slice adds a second migration. The data
half (seeds + the one-shot 2-level chain convergence) lives in
:mod:`kb_doc_faq_lifecycle_data` (500-LOC split); this module owns the DDL, the lock-free
probe and the order. Existing ``kb_document`` / ``kb_faq`` rows are NOT rewritten (B
2026-10-27: HR KB data is wiped and re-uploaded); every new column is nullable or
defaulted and every CHECK admits an old-shape row. Requirement → object:

* **D-1 / R-1** ``kb_document.lifecycle_status`` (the 8 business states — vocabulary in
  ``_kb_vocab.DOC_LIFECYCLE_STATUSES``) next to the untouched processing axis
  ``kb_document.status``; a pairing CHECK keeps the two from contradicting on
  ``ocr_review``. ``serving`` / ``serving_since`` (D-2: ONE writer, ``serving_gate``,
  T-3), ``empty_faq_since`` (BR-06), ``ai_no_faq``, ``uploader_username``,
  ``file_revision``, ``replace_confirmed``.
* **D-6 / R-7 / R-8 / R-18 / D-14** the FAQ provenance, first-decision, cancel, removal
  and gate-override columns on ``kb_faq``.
* **D-12 / R-17** ``row_version`` on both tables (optimistic concurrency).
* **R-21** ``kb_document.display_code`` (``VB-YYYY-NNNNN``) + ``kb_faq.display_seq``
  (``<VB>-Fnnn``), numbers handed out by ``kb_display_seq`` and never reused.
* **D-7 / D-8** ``kb_cancel_reason``, ``kb_quality_threshold``, ``kb_lifecycle_setting``,
  ``kb_job_run``. **DEPRECATED (ADR-0097, T-12):** ``kb_department_member`` is still
  created (an existing DB keeps its rows; nothing is dropped in this change) but NOTHING
  reads or writes it — department + level come from the identity token
  (``knowledge.kb_claims``). Dropping it is a follow-up (TECHDEBT proposal in the T-12
  handoff); ``test_kb_lifecycle_admin`` asserts it stays unused.
* **T-12** ``kb_document.uploader_levels`` / ``kb_ingest_job.created_by_levels``.

Shape follows ``kb_quality_wave2``: two halves (the standalone tables always apply; the
``kb_document`` / ``kb_faq`` half is presence-probed and skipped without the KB layer),
:data:`_NEW_COLUMNS` feeds both the ``ALTER``\\ s and the probe so they cannot drift, and
:func:`schema_complete` is a LOCK-FREE catalog probe so a re-boot takes no
AccessExclusiveLock. Idempotent throughout; soft-delete only (``status`` columns), never a
hard DELETE; every timestamp ``TIMESTAMPTZ``.

The vocab CHECKs are written ONCE, here (``_kb_vocab.FINAL_CHECKS`` rows with writer
``kb_doc_faq_lifecycle``); the gate verdict ``overridden`` is admitted by the ONE writer of
``kb_gate_log_decision_chk`` (``kb_feedback_wave``) via ``_kb_vocab``.
"""
from __future__ import annotations

import logging
from typing import Any

from ._kb_rbac_converge import KB_LEVEL_ROLES
from ._kb_vocab import (
    APPROVAL_LEVELS,
    DOC_LIFECYCLE_STATUSES,
    FAQ_FIRST_DECISIONS,
    FAQ_ORIGIN_KINDS,
    FAQ_REMOVAL_CODES,
    FAQ_SOURCE_KINDS,
    LIFECYCLE_OCR_REVIEW,
)
from .kb_doc_faq_lifecycle_data import (
    MIGRATION_JOB,
    SEED_CANCEL_REASONS,
    SEED_LIFECYCLE_SETTINGS,
    SEED_QUALITY_THRESHOLDS,
    run_one_shot,
    seed_catalogs,
)
from .kb_governance_wave3 import DEPARTMENT_SLUG_PATTERN
from .knowledge_policy_kb import _check, _in

logger = logging.getLogger(__name__)

#: The two approval levels (D-5) — also the CHECK of the DEPRECATED membership table.
DEPARTMENT_MEMBER_ROLES = KB_LEVEL_ROLES
#: Soft-delete vocabulary shared by every catalogue table of this module (§5.3).
ROW_STATUSES = ("active", "archived")
#: ``kb_job_run.outcome`` (D-8): one row per run, ``running`` until it finishes.
JOB_OUTCOMES = ("running", "ok", "partial", "failed")
#: ``kb_display_seq.scope`` (R-21): ``document`` counters are keyed by year
#: (``VB-YYYY-NNNNN``), ``faq`` counters by the source document id (``<VB>-Fnnn``).
DISPLAY_SEQ_SCOPES = ("document", "faq")
#: ``kb_quality_threshold.period`` (requirement doc §11.3): per document or per week.
THRESHOLD_PERIODS = ("document", "week")
#: Upper bound of every free-text reason / note (requirement doc §6.3: 500 characters).
NOTE_MAX_CHARS = 500

#: ``(table, column-definition)`` — the ONE list of columns this module adds; the
#: ``ALTER TABLE`` statements and :func:`schema_complete` both derive from it.
_NEW_COLUMNS: tuple[tuple[str, str], ...] = (
    ("kb_document", "lifecycle_status TEXT"),
    ("kb_document", "serving BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kb_document", "serving_since TIMESTAMPTZ"),
    ("kb_document", "empty_faq_since TIMESTAMPTZ"),
    ("kb_document", "ai_no_faq BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kb_document", "uploader_username TEXT"),
    ("kb_document", "file_revision INTEGER NOT NULL DEFAULT 1"),
    ("kb_document", "replace_confirmed BOOLEAN"),
    ("kb_document", "row_version BIGINT NOT NULL DEFAULT 1"),
    ("kb_document", "display_code TEXT"),
    # T-12 / ADR-0097: the uploader's levels per department AT UPLOAD time (token claims,
    # ``kb_claims.level_snapshot``) — read by ``faq_provenance`` for ``origin_kind`` LEAD.
    ("kb_document", "uploader_levels JSONB"),
    ("kb_ingest_job", "created_by_levels JSONB"),
    ("kb_faq", "origin_kind TEXT"),
    ("kb_faq", "ai_model_version TEXT"),
    ("kb_faq", "prompt_version TEXT"),
    ("kb_faq", "source_kind TEXT"),
    ("kb_faq", "row_version BIGINT NOT NULL DEFAULT 1"),
    ("kb_faq", "display_seq INTEGER"),
    ("kb_faq", "first_decided_at TIMESTAMPTZ"),
    ("kb_faq", "first_decision TEXT"),
    ("kb_faq", "cancel_by_level SMALLINT"),
    ("kb_faq", "cancel_stage SMALLINT"),
    ("kb_faq", "cancel_reason_code TEXT"),
    ("kb_faq", "cancel_note TEXT"),
    ("kb_faq", "cancel_revision INTEGER"),
    ("kb_faq", "cancel_edited_before BOOLEAN"),
    ("kb_faq", "removal_code TEXT"),
    ("kb_faq", "removal_note TEXT"),
    ("kb_faq", "gate_override JSONB"),
)
_EXPECTED_COLUMNS = tuple((t, c.split()[0]) for t, c in _NEW_COLUMNS)

#: Tables this module creates (all need no KB-layer table).
_NEW_TABLES = ("kb_department_member", "kb_cancel_reason", "kb_quality_threshold",
               "kb_lifecycle_setting", "kb_job_run", "kb_display_seq")
#: Tables the KB half alters. Absent ⇒ pgvector unavailable ⇒ half skipped.
_KB_TABLES = ("kb_document", "kb_faq", "kb_collection", "kb_gate_log", "kb_ingest_job")

_LEVELS = ", ".join(str(v) for v in APPROVAL_LEVELS)


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is (``migrate.py`` uses
    psycopg's DEFAULT tuple factory, every app path ``dict_row``)."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _rls(table: str, *, shared: bool) -> list[str]:
    """``kb_approval_stage``'s RLS shape: ``shared`` rows (``tenant_id IS NULL``) are the
    platform default every tenant reads; writes are always own-tenant."""
    using = ("tenant_id IS NULL OR " if shared else "") + \
        "tenant_id = current_setting('app.tenant', true)"
    return [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = "
        f"'{table}' AND policyname = '{table}_tenant') THEN "
        f"CREATE POLICY {table}_tenant ON {table} USING ({using}) "
        f"WITH CHECK (tenant_id = current_setting('app.tenant', true)); END IF; END $$",
    ]


_AUDIT_COLS = ("created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), "
               "updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), "
               "updated_by TEXT NOT NULL DEFAULT 'seed'")


def _standalone_ddl() -> list[str]:
    """The six new tables (D-5 / D-7 / D-8 / R-21). ``updated_by = 'seed'`` marks a row
    no admin has touched (the ``rbac_permissions`` provenance convention); the Portal
    admin screens (T-9) write the actor and an ``audit_events`` row."""
    return [
        # DEPRECATED by ADR-0097 (T-12): unread / unwritten — kept only so an existing
        # DB is not dropped in this change. Authorization comes from the identity token.
        "CREATE TABLE IF NOT EXISTS kb_department_member ("
        " id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL,"
        " department_slug TEXT NOT NULL, username TEXT NOT NULL, kb_role TEXT NOT NULL,"
        f" status TEXT NOT NULL DEFAULT 'active', {_AUDIT_COLS},"
        " created_by TEXT NOT NULL DEFAULT '')",
        _check("kb_department_member", "kb_department_member_slug_chk",
               f"department_slug ~ '{DEPARTMENT_SLUG_PATTERN}'"),
        _check("kb_department_member", "kb_department_member_username_chk",
               "btrim(username) <> ''"),
        _check("kb_department_member", "kb_department_member_role_chk",
               f"kb_role IN ({_in(DEPARTMENT_MEMBER_ROLES)})"),
        _check("kb_department_member", "kb_department_member_status_chk",
               f"status IN ({_in(ROW_STATUSES)})"),
        # One ACTIVE membership per person per department; history stays archived.
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_department_member_active "
        "ON kb_department_member (tenant_id, department_slug, lower(username)) "
        "WHERE status = 'active'",
        "CREATE INDEX IF NOT EXISTS idx_kb_department_member_user "
        "ON kb_department_member (tenant_id, lower(username)) WHERE status = 'active'",
        *_rls("kb_department_member", shared=False),
        # D-7 / R-7: cancel reasons as DATA (tenant NULL = the shared default set).
        "CREATE TABLE IF NOT EXISTS kb_cancel_reason ("
        " id BIGSERIAL PRIMARY KEY, tenant_id TEXT, code TEXT NOT NULL,"
        " label TEXT NOT NULL, counts_for_ai BOOLEAN NOT NULL DEFAULT TRUE,"
        " ocr_only BOOLEAN NOT NULL DEFAULT FALSE, requires_note BOOLEAN NOT NULL "
        f"DEFAULT FALSE, ord INTEGER NOT NULL DEFAULT 0,"
        f" status TEXT NOT NULL DEFAULT 'active', {_AUDIT_COLS})",
        _check("kb_cancel_reason", "kb_cancel_reason_code_chk",
               "code ~ '^[A-Z][A-Z0-9_]*$'"),
        _check("kb_cancel_reason", "kb_cancel_reason_label_chk", "btrim(label) <> ''"),
        _check("kb_cancel_reason", "kb_cancel_reason_status_chk",
               f"status IN ({_in(ROW_STATUSES)})"),
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_cancel_reason_code "
        "ON kb_cancel_reason (coalesce(tenant_id, ''), code)",
        *_rls("kb_cancel_reason", shared=True),
        # D-7 / R-19: §11.3 thresholds per department (NULL slug = every department).
        "CREATE TABLE IF NOT EXISTS kb_quality_threshold ("
        " id BIGSERIAL PRIMARY KEY, tenant_id TEXT, department_slug TEXT,"
        " metric TEXT NOT NULL, period TEXT NOT NULL, max_ratio NUMERIC(6, 4) NOT NULL,"
        " min_count INTEGER NOT NULL DEFAULT 0,"
        f" status TEXT NOT NULL DEFAULT 'active', {_AUDIT_COLS})",
        _check("kb_quality_threshold", "kb_quality_threshold_metric_chk",
               "metric ~ '^(M[1-9]a?|REASON_SHARE)$'"),
        _check("kb_quality_threshold", "kb_quality_threshold_period_chk",
               f"period IN ({_in(THRESHOLD_PERIODS)})"),
        _check("kb_quality_threshold", "kb_quality_threshold_ratio_chk",
               "max_ratio >= 0 AND max_ratio <= 1 AND min_count >= 0"),
        _check("kb_quality_threshold", "kb_quality_threshold_slug_chk",
               f"department_slug IS NULL OR department_slug ~ '{DEPARTMENT_SLUG_PATTERN}'"),
        _check("kb_quality_threshold", "kb_quality_threshold_status_chk",
               f"status IN ({_in(ROW_STATUSES)})"),
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_quality_threshold "
        "ON kb_quality_threshold (coalesce(tenant_id, ''), coalesce(department_slug, ''), "
        "metric, period)",
        *_rls("kb_quality_threshold", shared=True),
        # D-7 / R-14: SLA, notice window, job schedule — a JSONB value per key.
        "CREATE TABLE IF NOT EXISTS kb_lifecycle_setting ("
        " id BIGSERIAL PRIMARY KEY, tenant_id TEXT, department_slug TEXT,"
        f" key TEXT NOT NULL, value JSONB NOT NULL, {_AUDIT_COLS})",
        _check("kb_lifecycle_setting", "kb_lifecycle_setting_key_chk",
               "key ~ '^[a-z][a-z0-9_]*$'"),
        _check("kb_lifecycle_setting", "kb_lifecycle_setting_slug_chk",
               f"department_slug IS NULL OR department_slug ~ '{DEPARTMENT_SLUG_PATTERN}'"),
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_lifecycle_setting "
        "ON kb_lifecycle_setting (coalesce(tenant_id, ''), coalesce(department_slug, ''), key)",
        *_rls("kb_lifecycle_setting", shared=True),
        # D-8 / R-14: one row per job run (and this migration's one-shot marker).
        "CREATE TABLE IF NOT EXISTS kb_job_run ("
        " id BIGSERIAL PRIMARY KEY, tenant_id TEXT, job TEXT NOT NULL,"
        " started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), finished_at TIMESTAMPTZ,"
        " outcome TEXT NOT NULL DEFAULT 'running', detail JSONB NOT NULL DEFAULT '{}')",
        _check("kb_job_run", "kb_job_run_job_chk", "job ~ '^[a-z0-9][a-z0-9_.-]*$'"),
        _check("kb_job_run", "kb_job_run_outcome_chk",
               f"outcome IN ({_in(JOB_OUTCOMES)})"),
        _check("kb_job_run", "kb_job_run_finished_chk",
               "(outcome = 'running') = (finished_at IS NULL)"),
        "CREATE INDEX IF NOT EXISTS idx_kb_job_run_recent "
        "ON kb_job_run (job, started_at DESC)",
        *_rls("kb_job_run", shared=True),
        # R-21: display-number counters. Allocate with
        # INSERT … ON CONFLICT DO UPDATE SET last_value = kb_display_seq.last_value + 1
        # RETURNING last_value — the row lock serialises concurrent allocators.
        "CREATE TABLE IF NOT EXISTS kb_display_seq ("
        " tenant_id TEXT NOT NULL, scope TEXT NOT NULL, scope_key TEXT NOT NULL,"
        " last_value BIGINT NOT NULL DEFAULT 0,"
        " updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),"
        " PRIMARY KEY (tenant_id, scope, scope_key))",
        _check("kb_display_seq", "kb_display_seq_scope_chk",
               f"scope IN ({_in(DISPLAY_SEQ_SCOPES)}) AND last_value >= 0"),
        *_rls("kb_display_seq", shared=False),
    ]


def _document_ddl() -> list[str]:
    """D-1 / D-12 / R-21 columns on ``kb_document`` + their CHECKs and read indexes."""
    return [
        *(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {c}"
          for t, c in _NEW_COLUMNS if t in ("kb_document", "kb_ingest_job")),
        _check("kb_document", "kb_document_lifecycle_status_chk",
               "lifecycle_status IS NULL OR lifecycle_status IN "
               f"({_in(DOC_LIFECYCLE_STATUSES)})"),
        # D-1 pairing: the two axes may not contradict on OCR review. NULL lifecycle =
        # a row not yet classified (written by pre-T-4 ingest code) — admitted.
        _check("kb_document", "kb_document_lifecycle_ocr_pair_chk",
               "lifecycle_status IS NULL OR "
               f"((lifecycle_status = '{LIFECYCLE_OCR_REVIEW}') = "
               f"(status = '{LIFECYCLE_OCR_REVIEW}'))"),
        _check("kb_document", "kb_document_serving_since_chk",
               "NOT serving OR serving_since IS NOT NULL"),
        _check("kb_document", "kb_document_counters_chk",
               "file_revision >= 1 AND row_version >= 1"),
        _check("kb_document", "kb_document_display_code_chk",
               "display_code IS NULL OR display_code ~ '^VB-[0-9]{4}-[0-9]{5,}$'"),
        # Tenancy lives on kb_collection: codes are allocated per tenant by
        # kb_display_seq; the index makes a duplicate within a collection impossible.
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_document_display_code "
        "ON kb_document (collection_id, display_code) WHERE display_code IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_kb_document_lifecycle "
        "ON kb_document (collection_id, lifecycle_status)",
        "CREATE INDEX IF NOT EXISTS idx_kb_document_serving "
        "ON kb_document (collection_id) WHERE serving",
    ]


def _faq_ddl() -> list[str]:
    """D-6 / D-12 / D-14 / R-7 / R-8 / R-18 / R-21 columns on ``kb_faq``."""
    return [
        *(f"ALTER TABLE kb_faq ADD COLUMN IF NOT EXISTS {c}"
          for t, c in _NEW_COLUMNS if t == "kb_faq"),
        _check("kb_faq", "kb_faq_origin_kind_chk",
               f"origin_kind IS NULL OR origin_kind IN ({_in(FAQ_ORIGIN_KINDS)})"),
        _check("kb_faq", "kb_faq_source_kind_chk",
               f"source_kind IS NULL OR source_kind IN ({_in(FAQ_SOURCE_KINDS)})"),
        _check("kb_faq", "kb_faq_removal_code_chk",
               f"removal_code IS NULL OR removal_code IN ({_in(FAQ_REMOVAL_CODES)})"),
        _check("kb_faq", "kb_faq_first_decision_chk",
               "first_decision IS NULL OR first_decision IN "
               f"({_in(FAQ_FIRST_DECISIONS)})"),
        _check("kb_faq", "kb_faq_first_decision_pair_chk",
               "(first_decision IS NULL) = (first_decided_at IS NULL)"),
        _check("kb_faq", "kb_faq_counters_chk",
               "row_version >= 1 AND (display_seq IS NULL OR display_seq > 0) "
               "AND (cancel_revision IS NULL OR cancel_revision > 0)"),
        _check("kb_faq", "kb_faq_cancel_level_chk",
               f"(cancel_by_level IS NULL OR cancel_by_level IN ({_LEVELS})) "
               f"AND (cancel_stage IS NULL OR cancel_stage IN ({_LEVELS}))"),
        # R-7: a note belongs to a code; ``KHAC`` (other) is unreadable without one.
        _check("kb_faq", "kb_faq_cancel_note_chk",
               "(cancel_note IS NULL OR (cancel_reason_code IS NOT NULL "
               f"AND char_length(cancel_note) <= {NOTE_MAX_CHARS})) "
               "AND (cancel_reason_code IS DISTINCT FROM 'KHAC' "
               "OR btrim(coalesce(cancel_note, '')) <> '')"),
        _check("kb_faq", "kb_faq_cancel_code_chk",
               "cancel_reason_code IS NULL OR cancel_reason_code ~ '^[A-Z][A-Z0-9_]*$'"),
        _check("kb_faq", "kb_faq_removal_note_chk",
               "removal_note IS NULL OR (removal_code IS NOT NULL "
               f"AND char_length(removal_note) <= {NOTE_MAX_CHARS})"),
        # D-14: an override is a recorded human decision — who, when, why, and the
        # gate's own verdict at that moment. Never an empty marker.
        _check("kb_faq", "kb_faq_gate_override_chk",
               "gate_override IS NULL OR (jsonb_typeof(gate_override) = 'object' "
               "AND gate_override ?& ARRAY['by', 'at', 'reason', 'verdict'] "
               "AND char_length(btrim(gate_override->>'reason')) BETWEEN 1 AND "
               f"{NOTE_MAX_CHARS})"),
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_faq_display_seq "
        "ON kb_faq (source_document_id, display_seq) WHERE display_seq IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_cancel_reason "
        "ON kb_faq (tenant_id, cancel_reason_code) WHERE cancel_reason_code IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_first_decided "
        "ON kb_faq (tenant_id, first_decided_at) WHERE first_decided_at IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_gate_override "
        "ON kb_faq (tenant_id) WHERE gate_override IS NOT NULL",
    ]


def _expected_constraints() -> tuple[str, ...]:
    """Every named CHECK this module writes — derived from the DDL, so it cannot drift."""
    import re

    pat = re.compile(r"conname = '([a-z0-9_]+)'")
    names = [m.group(1) for ddl in (*_standalone_ddl(), *_document_ddl(), *_faq_ddl())
             for m in pat.finditer(ddl)]
    return tuple(dict.fromkeys(names))


def _present(conn: Any, tables: tuple[str, ...]) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT count(*) AS n FROM unnest(%s::text[]) t(name) "
                    "WHERE to_regclass('public.' || t.name) IS NOT NULL", (list(tables),))
        return int(cur.fetchone()["n"]) == len(tables)


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: is this whole change set (DDL, seeds, one-shot) in place?

    Read-only. With the KB layer absent only the standalone half is required."""
    if not _present(conn, _NEW_TABLES):
        return False
    kb = _present(conn, _KB_TABLES)
    cols = _EXPECTED_COLUMNS if kb else ()
    cons = [c for c in _expected_constraints()
            if kb or not c.startswith(("kb_document_", "kb_faq_"))]
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT"
            " (SELECT count(*) FROM information_schema.columns"
            "   WHERE table_schema = 'public' AND (table_name, column_name) IN"
            "     (SELECT * FROM unnest(%(ct)s::text[], %(cc)s::text[]))) AS cols,"
            " (SELECT count(*) FROM pg_constraint"
            "   WHERE contype = 'c' AND conname = ANY(%(cons)s)) AS cons,"
            " (SELECT count(*) FROM kb_cancel_reason WHERE tenant_id IS NULL) AS reasons,"
            " (SELECT count(*) FROM kb_quality_threshold WHERE tenant_id IS NULL) AS thr,"
            " (SELECT count(*) FROM kb_lifecycle_setting WHERE tenant_id IS NULL) AS sets,"
            " (SELECT count(*) FROM kb_job_run WHERE job = %(job)s"
            "   AND outcome = 'ok') AS marker",
            {"ct": [c[0] for c in cols], "cc": [c[1] for c in cols], "cons": cons,
             "job": MIGRATION_JOB})
        row = cur.fetchone()
    return (row["cols"] == len(cols) and row["cons"] == len(cons)
            and row["reasons"] >= len(SEED_CANCEL_REASONS)
            and row["thr"] >= len(SEED_QUALITY_THRESHOLDS)
            and row["sets"] >= len(SEED_LIFECYCLE_SETTINGS)
            and row["marker"] >= 1)


def _schema_complete_safe(conn: Any) -> bool:
    """:func:`schema_complete` reading "a probed relation does not exist yet" as
    incomplete (fresh DB) rather than an error; the failed probe is rolled back."""
    import psycopg

    try:
        return schema_complete(conn)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
        conn.rollback()
        return False


def apply_postgres(conn: Any) -> None:
    """Apply ``kb-doc-faq-lifecycle`` T-1. Idempotent — safe on every boot."""
    if _schema_complete_safe(conn):
        return
    with conn.cursor() as cur:
        for ddl in _standalone_ddl():
            cur.execute(ddl)
    conn.commit()
    seed_catalogs(conn)
    kb = _present(conn, _KB_TABLES)
    if kb:
        with conn.cursor() as cur:
            for ddl in (*_document_ddl(), *_faq_ddl()):
                cur.execute(ddl)
        conn.commit()
    else:
        logger.warning("kb_doc_faq_lifecycle: KB tables missing (pgvector unavailable) "
                       "— kb_document/kb_faq lifecycle columns skipped")
    detail = run_one_shot(conn)
    if detail:
        logger.info("kb_doc_faq_lifecycle: 2-level chain converged: %s", detail)


__all__ = ["DEPARTMENT_MEMBER_ROLES", "DISPLAY_SEQ_SCOPES", "JOB_OUTCOMES",
           "NOTE_MAX_CHARS", "ROW_STATUSES", "THRESHOLD_PERIODS", "apply_postgres",
           "schema_complete"]
