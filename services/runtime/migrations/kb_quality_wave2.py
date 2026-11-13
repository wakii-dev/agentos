"""Migration: ONE idempotent schema change set for ``docs/specs/kb-quality-wave-2.html``.

T-4 of the wave. Every table / column / CHECK / seed row the stage-2 backend slices
need lands HERE, so no slice adds a second migration. The FULL DDL contract (types,
constraints, seed rows, consumer notes, re-ingest protocol) is
``docs/_handoff/kb-quality-wave-2-stage-1-schema.md`` — read that before coding
against these columns. Requirement → object:

* **R-19** ``kb_approval_stage`` (chain as DATA) · ``kb_faq.approval_stage_id`` ·
  ``kb_gate_log.{approval_stage_id,actor_role}`` + 2 decisions. NO new FAQ *status* is
  invented: T1 serving stays the single condition ``status = 'published'``
  (``kb_answer_router._FAQ_SQL``), so an unapproved FAQ cannot be served BY
  CONSTRUCTION, not via a second check somebody could forget.
* **R-20** :func:`_converge_kb_permissions` · **R-23** :func:`_section_fk_ddl` ·
  **R-6** :func:`_message_ddl` · **R-8/R-17/R-12** :func:`_document_ddl` ·
  **R-26a/b** :func:`_faq_ddl` · **R-27** :func:`_standalone_ddl`. R-13 / R-14 need no
  schema — T-16 DATA work.

Shape notes that outlive this file:

* Two halves, as in ``kb_feedback_wave``: the standalone half (:func:`_standalone_ddl`
  + RBAC) runs even without pgvector; the KB half is presence-probed and skipped.
* :func:`schema_complete` is a LOCK-FREE probe and ``apply_postgres`` returns at once
  when it holds — ``migrations.apply`` runs on EVERY ``Store()`` construction and a
  re-issued ``ALTER TABLE`` takes AccessExclusiveLock even when it changes nothing
  (the pattern that once stalled a live KB turn). Its column list is DERIVED from the
  DDL (:data:`_NEW_COLUMNS`) so it cannot drift; the outcome vocabulary and the
  per-chain keys are probed by DEFINITION, not name.
* v3 port (spec ``kb-v2-port`` T-2 / R-26): ``kb_document_status_chk`` and
  ``kb_gate_log_decision_chk`` are NOT written here any more — each has ONE final
  writer (``_kb_vocab.FINAL_CHECKS``). The R-20 RBAC convergence lives in
  ``_kb_rbac_converge`` (500-LOC split, body unchanged).
* Idempotent throughout: safe on every boot, never resurrects an archived stage or
  overwrites an admin edit."""
from __future__ import annotations

import logging
from typing import Any

from ._kb_vocab import (
    HARDENING_TURN_OUTCOMES,
    INFRA_ERROR,
    TURN_OUTCOMES,
    WAVE2_GATE_DECISIONS,
)
from ._kb_rbac_converge import (  # noqa: F401  (HR_KB_* re-exported: v2 import surface)
    HR_KB_PERMISSIONS,
    HR_KB_ROLES,
    _converge_kb_permissions,
    _stale_kb_permissions,
)
from .knowledge_policy_kb import DOC_CHECK_STATUSES, _check, _in

logger = logging.getLogger(__name__)

#: ``kb_document.status`` (R-8 · R-17): ``incomplete`` + ``link_only``, neither ``ready``
#: ⇒ both stay out of retrieval. v3 (spec ``kb-v2-port`` R-26, one final writer per
#: widened CHECK): ``knowledge_policy_kb`` writes ``kb_document_status_chk`` ONCE with
#: this vocabulary; this module no longer re-widens it.
WAVE2_DOC_STATUSES = DOC_CHECK_STATUSES
# ``WAVE2_GATE_DECISIONS`` (R-19: ``submitted`` / ``stage_approved``) and
# ``TURN_OUTCOMES`` (R-6: every verdict + ``aborted``) live in ``_kb_vocab`` and are
# re-exported here. ``kb_gate_log_decision_chk`` is written ONCE, final, by
# ``kb_feedback_wave``; ``kb_message_outcome_chk`` is written ONCE, final (incl.
# ``infra_error``), HERE.
#: ``kb_approval_stage.granularity`` (R-19/HR #10) · ``.status`` (soft-delete, §5.3).
STAGE_GRANULARITIES = ("per_question", "per_document")
STAGE_STATUSES = ("active", "archived")

#: The SHARED chain seeded by R-19 from HR answer #10:
#: ``(ord, stage_key, label, role, granularity, can_edit)`` — ``stage_key`` English
#: kebab-case (machine id on a query string, §13.1), ``label`` the Vietnamese display
#: text. HR owns it as data: a starting point, not a closed list.
SEED_STAGES: tuple[tuple[int, str, str, str, str, bool], ...] = (
    (10, "draft-review", "Người tải lên soát & gửi duyệt",
     "hr.operator", "per_question", True),
    (20, "lead-review", "Trưởng phòng HR duyệt từng câu",
     "hr.lead", "per_question", True),
    (30, "director-release", "GĐ/PGĐ HR duyệt & phát hành theo văn bản",
     "hr.approver", "per_document", True),
)


#: ``(table, column-definition)`` — the ONE list of columns this wave adds; both the
#: ``ALTER TABLE`` statements and the :func:`schema_complete` probe come from it, so the
#: probe cannot drift. ``kb_shorthand``/``kb_gate_log`` get a plain ``BIGINT`` (no FK, like
#: ``kb_gate_log.document_id``): both must stay creatable/readable without pgvector.
_NEW_COLUMNS: tuple[tuple[str, str], ...] = (
    ("kb_shorthand", "source_document_id BIGINT"),
    ("kb_document", "quality_flags JSONB NOT NULL DEFAULT '{}'"),
    ("kb_document", "broken_space_ratio REAL"),
    ("kb_faq", "approval_stage_id BIGINT REFERENCES kb_approval_stage(id)"),
    ("kb_faq", "section_ord INTEGER"),
    ("kb_faq", "source_unanswered_id BIGINT REFERENCES kb_unanswered(id)"),
    ("kb_gate_log", "approval_stage_id BIGINT"),
    ("kb_gate_log", "actor_role TEXT NOT NULL DEFAULT ''"),
    ("kb_message", "outcome TEXT"),
    ("kb_message", "outcome_reason TEXT"),
    ("kb_message", "next_step JSONB"),
    ("kb_unanswered", "category_id BIGINT REFERENCES kb_category(id)"),
)
_EXPECTED_COLUMNS = tuple((t, c.split()[0]) for t, c in _NEW_COLUMNS)

#: Named CHECKs installed here (the outcome vocabulary's DEFINITION is probed
#: separately — a name cannot prove the final set was written).
_EXPECTED_CONSTRAINTS = (
    *(f"kb_approval_stage_{s}_chk" for s in
      ("key", "label", "role", "granularity", "status", "ord")),
    "kb_document_incomplete_reason_chk",
    "kb_document_link_only_url_chk", "kb_document_broken_space_ratio_chk",
    "kb_message_outcome_chk", "kb_message_outcome_reason_chk",
)

#: ``(constraint, token)``: the token MUST appear in the constraint definition.
_EXPECTED_VOCABULARY = (("kb_message_outcome_chk", "aborted"),
                        ("kb_message_outcome_chk", INFRA_ERROR))

#: ``(index, token)``: the approval-chain keys are created PER CHAIN from the start
#: (``category_id`` in the key — R-13, spec ``kb-v2-port`` R-26 "create the widened
#: ``uq_kb_approval_stage_*`` directly"), probed by DEFINITION.
_EXPECTED_INDEX_DEFS = (("uq_kb_approval_stage_key", "category_id"),
                        ("uq_kb_approval_stage_ord", "category_id"),
                        ("idx_kb_approval_stage_lookup", "category_id"))

#: EVERY derived-knowledge FK onto ``kb_section``, re-created ``ON DELETE SET NULL``
#: (R-23). All three columns are nullable with no pairing CHECK, and leaving ONE as
#: ``NO ACTION`` hard-stops a re-ingest — so the fix covers the class.
_SECTION_FKS = (("kb_faq", "kb_faq_section_id_fkey"),
                ("kb_fact", "kb_fact_section_id_fkey"),
                ("kb_relation", "kb_relation_section_id_fkey"))
#: Tables the KB half alters. Absent ⇒ pgvector unavailable ⇒ half skipped.
_KB_TABLES = ("kb_document", "kb_faq", "kb_fact", "kb_gate_log", "kb_message",
              "kb_unanswered", "kb_section", "kb_relation")


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is — ``migrate.py`` (the
    DEPLOY GATE) uses psycopg's DEFAULT tuple factory, every app path ``dict_row``."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _add_columns(*tables: str) -> list[str]:
    """``ADD COLUMN IF NOT EXISTS`` for the :data:`_NEW_COLUMNS` of ``tables``."""
    return [f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {c}"
            for t, c in _NEW_COLUMNS if t in tables]


def _standalone_ddl() -> list[str]:
    """The half that needs no KB table: ``kb_approval_stage`` (R-19) + the synonym
    proposal's provenance column and review-queue index (R-27). ``tenant_id IS NULL`` =
    the SHARED chain, overridable per tenant by the same ``stage_key``; RLS follows
    ``kb_scope`` (shared rows readable by all, writes own-tenant).

    v3 FINAL shape (R-2b): ``category_id`` (R-13, NULL = the chain for every category)
    and ``sod_mode`` (R-13, separation of duties; its CHECK is owned by
    ``kb_governance_wave3``) are declared here, so the per-chain unique keys can be
    created in their final form at once — v2 created narrow keys and widened them in
    place in wave 3. ``kb_category`` exists by now (``kb_feedback_wave`` runs first)."""
    return [
        """
        CREATE TABLE IF NOT EXISTS kb_approval_stage (
            id BIGSERIAL PRIMARY KEY,
            tenant_id TEXT,                 stage_key TEXT NOT NULL,
            label TEXT NOT NULL,            role TEXT NOT NULL,
            can_edit BOOLEAN NOT NULL DEFAULT FALSE,
            ord INTEGER NOT NULL DEFAULT 0,
            granularity TEXT NOT NULL DEFAULT 'per_question',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            category_id BIGINT REFERENCES kb_category(id),
            sod_mode TEXT NOT NULL DEFAULT 'off'
        )
        """,
        # Machine id on ``?stage=`` ⇒ ASCII kebab-case (§13.1): a Vietnamese label can
        # never be pasted into the key. Role IDENTITY stays in ``auth.VALID_ROLES``;
        # the schema only refuses a blank one (unattributable = unactionable).
        _check("kb_approval_stage", "kb_approval_stage_key_chk",
               "stage_key ~ '^[a-z0-9]+(-[a-z0-9]+)*$'"),
        _check("kb_approval_stage", "kb_approval_stage_label_chk", "btrim(label) <> ''"),
        _check("kb_approval_stage", "kb_approval_stage_role_chk", "btrim(role) <> ''"),
        _check("kb_approval_stage", "kb_approval_stage_granularity_chk",
               f"granularity IN ({_in(STAGE_GRANULARITIES)})"),
        _check("kb_approval_stage", "kb_approval_stage_status_chk",
               f"status IN ({_in(STAGE_STATUSES)})"),
        _check("kb_approval_stage", "kb_approval_stage_ord_chk", "ord > 0"),
        # One row per (tenant, chain, stage_key) and an unambiguous ORDER per chain
        # ("the next stage" must never be a coin flip) — PER CHAIN, not per tenant:
        # two categories may each own a ``draft-review`` at ord 10 (R-13). The seed
        # uses WHERE NOT EXISTS, so it never depends on the key's shape.
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_approval_stage_key "
        "ON kb_approval_stage (coalesce(tenant_id, ''), coalesce(category_id, 0), "
        "stage_key)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_approval_stage_ord "
        "ON kb_approval_stage (coalesce(tenant_id, ''), coalesce(category_id, 0), ord)",
        "CREATE INDEX IF NOT EXISTS idx_kb_approval_stage_active "
        "ON kb_approval_stage (status, coalesce(tenant_id, ''), ord)",
        # The chain-resolution read path: one chain, ordered, active rows only.
        "CREATE INDEX IF NOT EXISTS idx_kb_approval_stage_lookup "
        "ON kb_approval_stage (coalesce(tenant_id, ''), coalesce(category_id, 0), ord) "
        "WHERE status = 'active'",
        "ALTER TABLE kb_approval_stage ENABLE ROW LEVEL SECURITY",
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = "
        "'kb_approval_stage' AND policyname = 'kb_approval_stage_tenant') THEN "
        "CREATE POLICY kb_approval_stage_tenant ON kb_approval_stage "
        "USING (tenant_id IS NULL OR tenant_id = current_setting('app.tenant', true)) "
        "WITH CHECK (tenant_id = current_setting('app.tenant', true)); "
        "END IF; END $$",
        *_add_columns("kb_shorthand"),
        "CREATE INDEX IF NOT EXISTS idx_kb_shorthand_proposals "
        "ON kb_shorthand (status, source, coalesce(tenant_id, ''))",
    ]


def _document_ddl() -> list[str]:
    """Hollow / link-only states (R-8 R-17) + ingest quality numbers (R-12)."""
    return [
        *_add_columns("kb_document"),
        # ``incomplete`` / ``link_only`` are admitted by ``kb_document_status_chk``,
        # written ONCE by ``knowledge_policy_kb`` (DOC_CHECK_STATUSES) — not here.
        # Fail-loud pairing: a held-back state must say WHY machine-readably, else the
        # admin screen shows a stuck document with no next step.
        _check("kb_document", "kb_document_incomplete_reason_chk",
               "status <> 'incomplete' OR error_code IS NOT NULL"),
        _check("kb_document", "kb_document_link_only_url_chk",
               "status <> 'link_only' OR external_url IS NOT NULL"),
        _check("kb_document", "kb_document_broken_space_ratio_chk",
               "broken_space_ratio IS NULL "
               "OR (broken_space_ratio >= 0 AND broken_space_ratio <= 1)"),
        # Admin worklist: documents waiting for content (R-8 / R-17 branch b).
        "CREATE INDEX IF NOT EXISTS idx_kb_document_held "
        "ON kb_document(collection_id, status) "
        "WHERE status IN ('incomplete', 'link_only')",
    ]


def _faq_ddl() -> list[str]:
    """Approval position (R-19) · durable section binding (R-23) · backlog provenance
    (R-26b) · the category filter the export needs (R-26a)."""
    return [
        *_add_columns("kb_faq", "kb_unanswered"),
        # The queue reads "FAQs waiting on stage X" per tenant; the ord index is R-23
        # re-resolution after a re-ingest: (document, ord) → the NEW section id.
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_stage "
        "ON kb_faq(tenant_id, approval_stage_id, status) "
        "WHERE approval_stage_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_section_ord "
        "ON kb_faq(source_document_id, section_ord) "
        "WHERE source_document_id IS NOT NULL AND section_ord IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_source_unanswered "
        "ON kb_faq(source_unanswered_id) WHERE source_unanswered_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_kb_unanswered_category "
        "ON kb_unanswered(tenant_id, category_id, created_at DESC) "
        "WHERE category_id IS NOT NULL",
    ]


def _section_fk_ddl() -> list[str]:
    """Re-create every ``section_id`` FK ``ON DELETE SET NULL`` (R-23).

    ``kb_section.id`` is NOT stable: a re-ingest runs ``doc_ingest.clear_partial``
    (``DELETE FROM kb_section WHERE document_id = …``) then ``write_sections``
    re-INSERTs fresh BIGSERIAL ids, and ``section_path`` is the very string R-5
    rewrites. What survives both is ``(document_id, ord)``, already the table's UNIQUE
    key — so the FAQ's DURABLE binding is ``(source_document_id, section_ord)`` and
    ``section_id`` is only the resolved pointer. Under the original ``NO ACTION`` FK
    that DELETE RAISES for every row citing a section: a hard stop where a resolvable
    state exists. Nulling the pointer loses nothing."""
    return [stmt for table, name in _SECTION_FKS for stmt in (
        f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}",
        f"ALTER TABLE {table} ADD CONSTRAINT {name} FOREIGN KEY (section_id) "
        f"REFERENCES kb_section(id) ON DELETE SET NULL")]


def _gate_log_ddl() -> list[str]:
    """Who decided, in which role, at which stage (R-19). The two new decisions
    (``submitted``/``stage_approved``) are admitted by ``kb_gate_log_decision_chk``,
    written ONCE, final, by ``kb_feedback_wave``."""
    return [
        *_add_columns("kb_gate_log"),
        "CREATE INDEX IF NOT EXISTS idx_kb_gate_log_stage "
        "ON kb_gate_log(tenant_id, approval_stage_id, created_at DESC) "
        "WHERE approval_stage_id IS NOT NULL",
    ]


def _message_ddl() -> list[str]:
    """``outcome``/``outcome_reason`` on the USER row (R-6) + ``next_step`` (D-4 · R-15).

    E-13: 13 turns left a user row and no ``kb_unanswered`` entry, so they were invisible
    — the outcome now lives on the turn's OWN row. ``next_step`` is the ASSISTANT row's
    "đi đâu tiếp" (TD-0426): the ONE ``done`` field with no column ⇒ it died with the frame."""
    return [
        *_add_columns("kb_message"),
        # FINAL vocabulary, written once: every verdict + ``aborted`` + ``infra_error``
        # (kb-harness-hardening R-1 — v2 re-widened this name in a later wave).
        "ALTER TABLE kb_message DROP CONSTRAINT IF EXISTS kb_message_outcome_chk",
        _check("kb_message", "kb_message_outcome_chk",
               "outcome IS NULL OR (role = 'user' AND outcome IN "
               f"({_in(HARDENING_TURN_OUTCOMES)}))"),
        _check("kb_message", "kb_message_outcome_reason_chk",
               "outcome_reason IS NULL OR outcome IS NOT NULL"),
        # R-6's audit must be a routine check, not a table scan.
        "CREATE INDEX IF NOT EXISTS idx_kb_message_turn_open "
        "ON kb_message(tenant_id, created_at DESC) "
        "WHERE role = 'user' AND outcome IS NULL",
    ]


def _seed_stages(conn: Any) -> int:
    """Seed the SHARED approval chain (R-19) — existing rows LEFT ALONE (a re-run must
    never revive an archived stage). NOT an upsert: see ``kb_governance_wave3`` (R-13)."""
    inserted = 0
    with conn.cursor() as cur:
        for ord_, key, label, role, granularity, can_edit in SEED_STAGES:
            cur.execute(
                "INSERT INTO kb_approval_stage (tenant_id, stage_key, label, role, "
                "granularity, can_edit, ord, status) "
                "SELECT NULL, %s, %s, %s, %s, %s, %s, 'active' WHERE NOT EXISTS "
                "(SELECT 1 FROM kb_approval_stage WHERE tenant_id IS NULL AND stage_key = %s)",
                (key, label, role, granularity, can_edit, ord_, key))
            inserted += int(cur.rowcount or 0)
    conn.commit()
    return inserted


def _backfill_faq_bindings(conn: Any) -> None:
    """Fill the durable section binding + the approval position (R-23 R-19). Scoped to
    ``IS NULL`` ⇒ a re-run touches zero rows. Neither statement changes what T1 serves
    (the predicate is ``status = 'published'`` and nothing here moves a status): a
    published FAQ is de facto past the chain ⇒ LAST stage, anything else awaits review
    ⇒ FIRST."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_faq f SET section_ord = s.ord FROM kb_section s "
            "WHERE f.section_id = s.id AND f.section_ord IS NULL")
        cur.execute(
            "UPDATE kb_faq SET approval_stage_id = s.id FROM ("
            "  SELECT id, row_number() OVER (ORDER BY ord) AS first_rank, "
            "         row_number() OVER (ORDER BY ord DESC) AS last_rank "
            "  FROM kb_approval_stage WHERE tenant_id IS NULL AND status = 'active'"
            ") s "
            "WHERE kb_faq.approval_stage_id IS NULL "
            "  AND ((kb_faq.status = 'published' AND s.last_rank = 1) "
            "       OR (kb_faq.status <> 'published' AND s.first_rank = 1))")
    conn.commit()


def _backfill_turn_outcomes(conn: Any) -> None:
    """Give every historical user turn a terminal outcome (R-6). Idempotent.

    Provable evidence first: the verdict of the next assistant message in the same
    conversation. What is left had no answer at all — the aborted turn E-13 counted.
    Both passes stamp a ``backfill_*`` reason, so a derived row is never mistaken for
    one the live ``finally`` branch wrote."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_message u SET outcome = a.verdict, "
            "       outcome_reason = 'backfill_from_assistant' "
            "FROM (SELECT DISTINCT ON (m.id) m.id AS user_id, nxt.verdict "
            "      FROM kb_message m JOIN kb_message nxt "
            "        ON nxt.conversation_id = m.conversation_id "
            "       AND nxt.role = 'assistant' AND nxt.verdict IS NOT NULL "
            "       AND nxt.created_at >= m.created_at "
            "      WHERE m.role = 'user' AND m.outcome IS NULL "
            "      ORDER BY m.id, nxt.created_at) a "
            "WHERE u.id = a.user_id")
        cur.execute(
            "UPDATE kb_message SET outcome = 'aborted', "
            "       outcome_reason = 'backfill_no_assistant' "
            "WHERE role = 'user' AND outcome IS NULL")
    conn.commit()


def _kb_base_present(conn: Any) -> bool:
    """Are the KB tables this migration alters there at all?"""
    with _cursor(conn) as cur:
        cur.execute("SELECT count(*) AS n FROM unnest(%s::text[]) t(name) "
                    "WHERE to_regclass('public.' || t.name) IS NOT NULL",
                    (list(_KB_TABLES),))
        return int(cur.fetchone()["n"]) == len(_KB_TABLES)


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: is this whole change set already in place?

    Read-only and exact — every column, named CHECK, widened vocabulary, seeded stage,
    the two FKs re-created ``ON DELETE SET NULL``, and the RBAC convergence."""
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT "
            " (SELECT count(*) FROM information_schema.columns"
            "   WHERE table_schema = 'public'"
            "     AND (table_name, column_name) IN"
            "         (SELECT * FROM unnest(%(ct)s::text[], %(cc)s::text[]))) AS cols,"
            " (SELECT count(*) FROM pg_constraint"
            "   WHERE contype = 'c' AND conname = ANY(%(cons)s)) AS cons,"
            " (SELECT count(*) FROM unnest(%(vn)s::text[], %(vt)s::text[]) v(n, t)"
            "   WHERE EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conname = v.n"
            "     AND pg_get_constraintdef(c.oid) LIKE '%%' || v.t || '%%')) AS vocab,"
            " (SELECT count(*) FROM pg_constraint WHERE contype = 'f'"
            "   AND conname = ANY(%(fks)s) AND confdeltype = 'n') AS fks,"
            " (SELECT count(*) FROM unnest(%(ixn)s::text[], %(ixt)s::text[]) x(n, t)"
            "   WHERE EXISTS (SELECT 1 FROM pg_indexes p WHERE p.schemaname = 'public'"
            "     AND p.indexname = x.n AND p.indexdef LIKE '%%' || x.t || '%%')) AS idx,"
            " (SELECT count(*) FROM kb_approval_stage WHERE tenant_id IS NULL) AS seeded",
            {"ct": [c[0] for c in _EXPECTED_COLUMNS], "cons": list(_EXPECTED_CONSTRAINTS),
             "cc": [c[1] for c in _EXPECTED_COLUMNS], "fks": [f[1] for f in _SECTION_FKS],
             "vn": [v[0] for v in _EXPECTED_VOCABULARY],
             "vt": [v[1] for v in _EXPECTED_VOCABULARY],
             "ixn": [i[0] for i in _EXPECTED_INDEX_DEFS],
             "ixt": [i[1] for i in _EXPECTED_INDEX_DEFS]})
        row = cur.fetchone()
    return (row["cols"] == len(_EXPECTED_COLUMNS)
            and row["cons"] == len(_EXPECTED_CONSTRAINTS)
            and row["vocab"] == len(_EXPECTED_VOCABULARY)
            and row["fks"] == len(_SECTION_FKS)
            and row["idx"] == len(_EXPECTED_INDEX_DEFS)
            and row["seeded"] >= len(SEED_STAGES) and not _stale_kb_permissions(conn))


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
    """Apply the ``kb-quality-wave-2`` schema. Idempotent — safe on every boot."""
    if _schema_complete_safe(conn):
        return
    with conn.cursor() as cur:
        for ddl in _standalone_ddl():
            cur.execute(ddl)
    conn.commit()
    inserted = _seed_stages(conn)
    if inserted:
        logger.info("kb_quality_wave2: seeded %d shared approval stage(s)", inserted)
    if _kb_base_present(conn):
        with conn.cursor() as cur:
            # Stages exist by now (``approval_stage_id`` references them).
            for ddl in (*_document_ddl(), *_faq_ddl(), *_section_fk_ddl(),
                        *_gate_log_ddl(), *_message_ddl()):
                cur.execute(ddl)
        conn.commit()
        _backfill_faq_bindings(conn)
        _backfill_turn_outcomes(conn)
    else:
        logger.warning("kb_quality_wave2: KB tables missing (pgvector unavailable) "
                       "— kb_document/kb_faq/kb_message changes skipped")
    changed = _converge_kb_permissions(conn)
    if changed:
        logger.info("kb_quality_wave2: converged %d kb.* permission row(s) to the "
                    "code default (R-20)", changed)

__all__ = ["HR_KB_PERMISSIONS", "HR_KB_ROLES", "SEED_STAGES", "STAGE_GRANULARITIES",
           "STAGE_STATUSES", "TURN_OUTCOMES", "WAVE2_DOC_STATUSES",
           "WAVE2_GATE_DECISIONS", "apply_postgres", "schema_complete"]
