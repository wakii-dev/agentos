"""Migration: ONE idempotent schema change set for ``docs/specs/kb-feedback-wave.html``.

T-0 of the wave. Every column / table / CHECK the 14 HR-AF feedback items need lands
HERE, so stage 1 (3 parallel backend slices) and stage 2 (FE) never have to add a
second migration. Mapped to the spec requirements:

* **R-5** ``kb_document.allow_download`` — default **FALSE**: an ordinary employee may
  only READ a document inline; downloading is the exception an admin grants per
  document (``kb.admin`` is allowed regardless, enforced in the route, not here).
* **AD-2** ``kb_document.external_url`` — the eventual QMS deep link. Nullable because
  OQ-1 (the URL template) is still open; adding it now means wiring QMS later is a
  code change, not a schema change. CHECKed to ``http(s)://`` so a ``javascript:``
  string can never reach the renderer R-14 builds.
* **R-12** ``kb_category`` (business category as DATA) + ``kb_document.category_id``.
  ``tenant_id IS NULL`` = the SHARED catalogue the seed writes; a row with the same
  ``slug`` and a concrete tenant OVERRIDES it for that tenant only — the same shape
  ``kb_scope`` / ``kb_shorthand`` already use. ``slug`` is English kebab-case (it is a
  machine identifier that travels on query strings), ``label`` is the Vietnamese
  display text. FAQ inherits its category from ``source_document_id`` (R-12), so there
  is deliberately NO ``kb_faq.category_id``.
* **R-6** FAQ review vocabulary grows by ``changes_requested`` ("Yêu cầu chỉnh sửa") +
  ``kb_faq.review_note``. Three CHECKs are REPLACED, not added, because all three were
  created inline (auto-named ``*_check``) and ``_check`` can only add a MISSING
  constraint: ``kb_faq.status``, ``kb_faq_revision.status`` (``faq_store.add_revision``
  copies ``f.status`` into the snapshot, so a narrower revision CHECK would reject the
  history row of a FAQ in the new state) and ``kb_gate_log.decision`` (R-6: *every*
  transition is journalled — the journal must be able to name this one).
* **R-9** ``kb_message.feedback_reason`` — the quick reason behind a 👎/👍, closed
  vocabulary, and only together with a vote (a reason with no vote is not data, it is
  a bug).
* **R-8** ``kb_shorthand.kind`` — ``abbreviation`` (replaces the matched word) vs
  ``synonym`` (ADDS wording to the query). The uniqueness rule is deliberately
  UNCHANGED (``coalesce(tenant_id,''), term``): one dictionary entry per term per
  tenant, so the normaliser can never find the same term classified two ways with
  contradictory handling, and every existing ``ON CONFLICT`` target still infers.

Shape notes that outlive this file:

* The module is a STANDALONE step (registered last in ``migrations.__init__``), so the
  ``kb_category`` half is created even on a DB without pgvector (where the KB layer is
  skipped); the ``kb_document``/``kb_faq``/``kb_message`` half is guarded by a presence
  probe and skipped with a warning, mirroring ``knowledge_policy_kb.apply_postgres``.
* :func:`schema_complete` is a LOCK-FREE catalog probe and ``apply_postgres`` returns
  immediately when it is satisfied. This is not an optimisation: ``migrations.apply``
  runs on every ``Store()`` construction, and re-issuing ``ALTER TABLE … ADD COLUMN IF
  NOT EXISTS`` takes AccessExclusiveLock even when it changes nothing — the exact
  pattern that once stalled a live KB turn for ``lock_timeout`` (see the
  ``knowledge_policy_kb.schema_complete`` docstring). The probe enumerates precisely
  what this module creates, so unlike a version stamp it cannot drift from the DDL.
* Idempotent throughout (``ADD COLUMN IF NOT EXISTS`` / ``DROP CONSTRAINT IF EXISTS``
  before a catalog-guarded ADD / ``CREATE … IF NOT EXISTS`` / ``ON CONFLICT DO
  NOTHING`` seed), so it is safe on every boot and never overwrites an admin edit nor
  resurrects an archived category.
"""
from __future__ import annotations

import logging
from typing import Any

from ._kb_vocab import (
    DECISION_DELETED,
    DOC_LIFECYCLE_DECISIONS,
    FAQ_GATE_DECISIONS,
    FAQ_STATUSES,
    FAQ_STATUSES_WITH_DELETE,
    GATE_DECISIONS_WITH_DELETE,
    LIFECYCLE_GATE_DECISIONS,
    STATUS_DELETED,
    constraint_admits,
)
from .kb_shorthand import KINDS
from .knowledge_policy_kb import _check, _in

logger = logging.getLogger(__name__)

# ``FAQ_STATUSES`` (R-6, the vocabulary FAQ stores validate against) and
# ``FAQ_GATE_DECISIONS`` live in ``_kb_vocab`` and are re-exported here (v2 import
# surface). v3 / spec ``kb-v2-port`` R-26: THIS module is the ONE writer of
# ``kb_faq_status_chk``, ``kb_faq_revision_status_chk`` and ``kb_gate_log_decision_chk``
# and writes them with their FINAL vocabularies (``FAQ_STATUSES_WITH_DELETE`` /
# ``GATE_DECISIONS_WITH_DELETE`` — wave 2/4 verbs included), so no later wave re-widens.

#: ``(constraint, token)`` — the token MUST appear in the CHECK definition. A name
#: cannot prove the FINAL vocabulary was written (an older narrow form shares it).
_EXPECTED_VOCABULARY = (
    ("kb_faq_status_chk", STATUS_DELETED),
    ("kb_faq_revision_status_chk", STATUS_DELETED),
    ("kb_gate_log_decision_chk", DECISION_DELETED),
    *(("kb_gate_log_decision_chk", d) for d in DOC_LIFECYCLE_DECISIONS),
    ("kb_gate_log_decision_chk", "stage_approved"),
    # kb-doc-faq-lifecycle D-14: probed so an already-migrated DB re-writes the CHECK.
    *(("kb_gate_log_decision_chk", d) for d in LIFECYCLE_GATE_DECISIONS),
)

#: ``kb_message.feedback_reason`` vocabulary (R-9). Machine keys in English; the
#: Vietnamese labels ("Sai thông tin / Thiếu thông tin / Không liên quan / Khó hiểu /
#: Khác") belong to the FE copy, never to the data.
FEEDBACK_REASONS = (
    "wrong_info", "missing_info", "irrelevant", "hard_to_understand", "other",
)

#: ``kb_shorthand.kind`` vocabulary (R-8) — ONE tuple, owned by ``kb_shorthand``.
SHORTHAND_KINDS = KINDS

#: ``kb_category.status`` vocabulary — soft-delete, never a hard DELETE (rules §5.3).
CATEGORY_STATUSES = ("active", "archived")

#: The SHARED catalogue seeded by R-12 / AD-3: ``(slug, label, ord)``. AF reviews and
#: edits it on the admin screen (it is data), so this is a starting point, not a
#: closed list — ``other`` stays last.
SEED_CATEGORIES: tuple[tuple[str, str, int], ...] = (
    ("human-resources", "Nhân sự", 10),
    ("payroll-benefits", "Tiền lương & phúc lợi", 20),
    ("finance-accounting", "Tài chính – Kế toán", 30),
    ("payments-invoicing", "Thanh toán & hoá đơn", 40),
    ("travel-expenses", "Công tác phí", 50),
    ("administration", "Hành chính", 60),
    ("legal-contracts", "Pháp chế – Hợp đồng", 70),
    ("sales-customer-service", "Bán hàng & CSKH", 80),
    ("information-technology", "Công nghệ thông tin", 90),
    ("other", "Khác", 100),
)

#: Columns this module adds — also the :func:`schema_complete` probe list.
_EXPECTED_COLUMNS = (
    ("kb_document", "allow_download"), ("kb_document", "external_url"),
    ("kb_document", "category_id"), ("kb_faq", "review_note"),
    ("kb_message", "feedback_reason"), ("kb_shorthand", "kind"),
)

#: Named CHECKs this module installs (the three REPLACED ones included, so a DB that
#: still carries only the narrow inline ``*_check`` is never reported complete).
_EXPECTED_CONSTRAINTS = (
    "kb_document_external_url_chk", "kb_category_slug_chk", "kb_category_status_chk",
    "kb_faq_status_chk", "kb_faq_revision_status_chk", "kb_gate_log_decision_chk",
    "kb_message_feedback_reason_chk", "kb_shorthand_kind_chk",
)

#: Tables the KB-dependent half of this migration alters. Absent ⇒ pgvector is
#: unavailable and the KB layer was skipped, so that half is skipped too.
_KB_TABLES = ("kb_document", "kb_faq", "kb_faq_revision", "kb_gate_log", "kb_message")


# ── statement lists ──────────────────────────────────────────────────────────


def _category_ddl() -> list[str]:
    """``kb_category`` + uniqueness + list index + RLS (R-12)."""
    return [
        """
        CREATE TABLE IF NOT EXISTS kb_category (
            id         BIGSERIAL PRIMARY KEY,
            tenant_id  TEXT,
            slug       TEXT NOT NULL,
            label      TEXT NOT NULL,
            ord        INTEGER NOT NULL DEFAULT 0,
            status     TEXT NOT NULL DEFAULT 'active',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        # Machine identifier, travels on ``?category=`` — English ASCII kebab-case
        # (rules §13.1 "Định danh trên URL/URI"). Enforced so a Vietnamese label can
        # never be pasted into the slug and break every link that quotes it.
        _check("kb_category", "kb_category_slug_chk", "slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'"),
        _check("kb_category", "kb_category_status_chk",
               f"status IN ({_in(CATEGORY_STATUSES)})"),
        _check("kb_category", "kb_category_label_chk", "btrim(label) <> ''"),
        # One row per (tenant, slug) incl. the NULL "shared" rows; this exact
        # expression is what the seed's ON CONFLICT target infers.
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_category_slug "
        "ON kb_category (coalesce(tenant_id, ''), slug)",
        # The picker reads active rows for "my tenant or shared", ordered.
        "CREATE INDEX IF NOT EXISTS idx_kb_category_active "
        "ON kb_category (status, coalesce(tenant_id, ''), ord)",
    ]


def _category_rls_ddl() -> list[str]:
    """Same posture as ``kb_scope``/``kb_shorthand``: the shared (NULL) rows are
    readable by every tenant, writes are confined to the caller's own tenant."""
    return [
        "ALTER TABLE kb_category ENABLE ROW LEVEL SECURITY",
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = 'kb_category'
                             AND policyname = 'kb_category_tenant') THEN
                CREATE POLICY kb_category_tenant ON kb_category
                    USING (tenant_id IS NULL
                           OR tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """,
    ]


def _shorthand_kind_ddl() -> list[str]:
    """``kb_shorthand.kind`` (R-8).

    The unique index stays ``(coalesce(tenant_id,''), term)`` ON PURPOSE — see the
    module docstring. ``kind`` classifies an entry, it does not widen the key.
    """
    return [
        "ALTER TABLE kb_shorthand ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL "
        "DEFAULT 'abbreviation'",
        _check("kb_shorthand", "kb_shorthand_kind_chk", f"kind IN ({_in(SHORTHAND_KINDS)})"),
        # The read path filters (status, kind) to apply the two behaviours separately.
        "CREATE INDEX IF NOT EXISTS idx_kb_shorthand_kind "
        "ON kb_shorthand (status, kind, coalesce(tenant_id, ''))",
    ]


def _document_ddl() -> list[str]:
    """``allow_download`` (R-5) · ``external_url`` (AD-2) · ``category_id`` (R-12)."""
    return [
        "ALTER TABLE kb_document ADD COLUMN IF NOT EXISTS allow_download BOOLEAN "
        "NOT NULL DEFAULT FALSE",
        "ALTER TABLE kb_document ADD COLUMN IF NOT EXISTS external_url TEXT",
        "ALTER TABLE kb_document ADD COLUMN IF NOT EXISTS category_id BIGINT "
        "REFERENCES kb_category(id)",
        # Only a web link may be stored, so neither the citation renderer (R-14) nor
        # an admin screen can ever be handed a ``javascript:``/``data:`` URL.
        _check("kb_document", "kb_document_external_url_chk",
               "external_url IS NULL OR external_url ~* '^https?://'"),
        # R-10/R-12 filter "documents in category X".
        "CREATE INDEX IF NOT EXISTS idx_kb_document_category "
        "ON kb_document(category_id) WHERE category_id IS NOT NULL",
    ]


def _faq_review_ddl() -> list[str]:
    """``review_note`` (R-6) + the FINAL FAQ status / gate-decision vocabularies.

    Each vocabulary is REPLACED (the named ``*_chk`` is dropped too, so the
    :func:`schema_complete` gate can heal a DB whose CHECK is narrower than final): all three constraints were created inline inside a
    ``CREATE TABLE IF NOT EXISTS`` (auto-named ``<table>_<column>_check``, verified on
    the live schema), which that statement can never revisit and ``_check`` can never
    widen. Drop-then-add is idempotent and, with the ``schema_complete`` gate above,
    runs once per database.
    """
    return [
        "ALTER TABLE kb_faq ADD COLUMN IF NOT EXISTS review_note TEXT",
        "ALTER TABLE kb_faq DROP CONSTRAINT IF EXISTS kb_faq_status_check",
        "ALTER TABLE kb_faq DROP CONSTRAINT IF EXISTS kb_faq_status_chk",
        _check("kb_faq", "kb_faq_status_chk", f"status IN ({_in(FAQ_STATUSES_WITH_DELETE)})"),
        # ``faq_store.add_revision`` snapshots ``f.status`` verbatim.
        "ALTER TABLE kb_faq_revision DROP CONSTRAINT IF EXISTS kb_faq_revision_status_check",
        "ALTER TABLE kb_faq_revision DROP CONSTRAINT IF EXISTS kb_faq_revision_status_chk",
        _check("kb_faq_revision", "kb_faq_revision_status_chk",
               f"status IN ({_in(FAQ_STATUSES_WITH_DELETE)})"),
        "ALTER TABLE kb_gate_log DROP CONSTRAINT IF EXISTS kb_gate_log_decision_check",
        "ALTER TABLE kb_gate_log DROP CONSTRAINT IF EXISTS kb_gate_log_decision_chk",
        _check("kb_gate_log", "kb_gate_log_decision_chk",
               f"decision IN ({_in(GATE_DECISIONS_WITH_DELETE)})"),
    ]


def _message_feedback_ddl() -> list[str]:
    """``kb_message.feedback_reason`` (R-9) — closed vocabulary, vote required."""
    return [
        "ALTER TABLE kb_message ADD COLUMN IF NOT EXISTS feedback_reason TEXT",
        _check("kb_message", "kb_message_feedback_reason_chk",
               "feedback_reason IS NULL OR (feedback IS NOT NULL AND feedback_reason IN "
               f"({_in(FEEDBACK_REASONS)}))"),
        # The admin feedback screen lists votes by recency and filters by reason.
        "CREATE INDEX IF NOT EXISTS idx_kb_message_feedback "
        "ON kb_message(tenant_id, created_at DESC) WHERE feedback IS NOT NULL",
    ]


# ── seed ─────────────────────────────────────────────────────────────────────


def _seed_categories(conn: Any) -> int:
    """Seed the SHARED catalogue (R-12 / AD-3). Idempotent.

    ``ON CONFLICT DO NOTHING``: a re-run must not revive a category AF archived, nor
    overwrite a label they corrected. Returns the rows actually inserted (0 on every
    boot after the first).
    """
    inserted = 0
    with conn.cursor() as cur:
        for slug, label, ord_ in SEED_CATEGORIES:
            cur.execute(
                "INSERT INTO kb_category (tenant_id, slug, label, ord, status) "
                "VALUES (NULL, %s, %s, %s, 'active') "
                "ON CONFLICT (coalesce(tenant_id, ''), slug) DO NOTHING",
                (slug, label, ord_),
            )
            inserted += int(cur.rowcount or 0)
    conn.commit()
    return inserted


# ── gate + entry point ───────────────────────────────────────────────────────


def _kb_base_present(conn: Any) -> bool:
    """Are the KB tables this migration alters there at all?"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM unnest(%s::text[]) t(name) "
            "WHERE to_regclass('public.' || t.name) IS NOT NULL",
            (list(_KB_TABLES),),
        )
        row = cur.fetchone()
    found = int(row["n"] if isinstance(row, dict) else row[0])
    return found == len(_KB_TABLES)


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: is this whole change set already in place?

    Read-only and exact — it enumerates every column, named CHECK and seeded row the
    module produces, so it cannot report "complete" for a database that is missing any
    of them (including one that still carries only the narrow inline FAQ CHECK).
    Returns False whenever the KB half is absent, which keeps the standalone half
    re-applying on a pgvector-less dev DB instead of being skipped forever.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT "
            " (SELECT count(*) FROM information_schema.columns"
            "   WHERE table_schema = 'public'"
            "     AND (table_name, column_name) IN"
            "         (SELECT * FROM unnest(%(ct)s::text[], %(cc)s::text[]))) AS cols,"
            " (SELECT count(*) FROM pg_constraint"
            "   WHERE contype = 'c' AND conname = ANY(%(cons)s)) AS cons,"
            " (SELECT count(*) FROM pg_constraint"
            "   WHERE conname IN ('kb_faq_status_check', 'kb_faq_revision_status_check',"
            "                     'kb_gate_log_decision_check')) AS stale,"
            " (SELECT count(*) FROM kb_category WHERE tenant_id IS NULL) AS seeded",
            {"ct": [c[0] for c in _EXPECTED_COLUMNS],
             "cc": [c[1] for c in _EXPECTED_COLUMNS],
             "cons": list(_EXPECTED_CONSTRAINTS)},
        )
        row = cur.fetchone()
    get = (lambda k, i: row[k]) if isinstance(row, dict) else (lambda k, i: row[i])
    return (get("cols", 0) == len(_EXPECTED_COLUMNS)
            and get("cons", 1) == len(_EXPECTED_CONSTRAINTS)
            and get("stale", 2) == 0
            and get("seeded", 3) >= len(SEED_CATEGORIES)
            and not any(constraint_admits(conn, name, (token,))
                        for name, token in _EXPECTED_VOCABULARY))


def _schema_complete_safe(conn: Any) -> bool:
    """:func:`schema_complete` that reads "a probed relation does not exist yet" as
    incomplete (fresh DB) rather than an error; the failed probe is rolled back."""
    import psycopg

    try:
        return schema_complete(conn)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
        conn.rollback()
        return False


def apply_postgres(conn: Any) -> None:
    """Apply the ``kb-feedback-wave`` schema. Idempotent — safe on every boot."""
    if _schema_complete_safe(conn):
        return
    with conn.cursor() as cur:
        for ddl in (*_category_ddl(), *_category_rls_ddl(), *_shorthand_kind_ddl()):
            cur.execute(ddl)
    conn.commit()
    if _kb_base_present(conn):
        with conn.cursor() as cur:
            # kb_category first (``category_id`` references it), then the rest.
            for ddl in (*_document_ddl(), *_faq_review_ddl(), *_message_feedback_ddl()):
                cur.execute(ddl)
        conn.commit()
    else:
        logger.warning(
            "kb_feedback_wave: KB tables missing (pgvector unavailable) — "
            "kb_document/kb_faq/kb_message changes skipped")
    inserted = _seed_categories(conn)
    if inserted:
        logger.info("kb_feedback_wave: seeded %d shared categor(ies)", inserted)


__all__ = [
    "CATEGORY_STATUSES", "FAQ_GATE_DECISIONS", "FAQ_STATUSES", "FEEDBACK_REASONS",
    "SEED_CATEGORIES", "SHORTHAND_KINDS", "apply_postgres", "schema_complete",
]
