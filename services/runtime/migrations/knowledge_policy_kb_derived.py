"""Schema v5 — derived knowledge lifecycle + in-document dates (spec T-17, T-20, T-21).

Third statement-list module of the KB policy schema (after
``knowledge_policy_kb_tables``), split purely for the 500-LOC code-health budget.
``knowledge_policy_kb.apply_postgres`` stays the single entry point.

What v5 adds, and why each piece exists:

* **in-document dates on ``kb_document``** (R-27 / ADR-0054 amendment) —
  ``doc_date`` + ``doc_date_kind`` + ``doc_date_span``. Supersede compares the date
  WRITTEN IN THE DOCUMENT, never ``created_at``/upload time, and only when the date
  carries a verbatim ``verify_span`` evidence string. No span ⇒ no date ⇒ no
  automatic supersede (conflict instead).
* **manual-edit surface on ``kb_faq``** (R-28 / ADR-0055 §6b) — ``needs_review``
  (source changed ⇒ pulled from T1 until a human confirms), ``source_content_hash``
  (what "changed" is measured against), ``edited_by``/``edited_at``, ``revision``,
  ``paraphrases`` (alternative phrasings; search keys only, never displayed as an
  assertion) and ``retract_reason``.
* **``kb_faq_revision``** — append-only version history, so a regenerate or a human
  edit can never destroy the previous wording.
* **``kb_faq_feedback``** — one row per 👍/👎 with its timestamp, because the
  auto-retract rule is "≥ N 👎 **inside a rolling window**" (ADR-0055 §6c: 3 in 30
  days). A pair of counters on ``kb_faq`` cannot express a window.
* **``kb_gate_log``** — the publish-gate journal (published / rejected / retracted /
  restored + reason). There is NO human approval queue (B 2026-10-07), so this log
  IS the oversight surface and must record every automatic decision.
* **``kb_conflict.kind`` / ``.detail``** — the same table now also carries
  "two versions, missing or equal in-document dates" (R-27), so the row needs to say
  which kind of conflict it is and why, in words an admin can act on.

Every statement is idempotent (``IF NOT EXISTS`` / catalog-guarded). Nothing here
runs on its own.
"""
from __future__ import annotations

from .knowledge_policy_kb import DERIVED_STATUSES, _check, _in

#: ``kb_document.doc_date_kind`` vocabulary — which date in the text was used.
#: ``effective`` (ngày hiệu lực) outranks ``issued`` (ngày ban hành) when both are
#: present, matching ADR-0054 ("ngày hiệu lực, hoặc ngày ban hành nếu không ghi").
DOC_DATE_KINDS = ("effective", "issued")

#: ``kb_gate_log.decision`` vocabulary. ``superseded`` is recorded for derived rows
#: pulled because their source document lost effectivity.
GATE_DECISIONS = ("published", "rejected", "retracted", "restored", "superseded")

#: ``kb_conflict.kind`` vocabulary. ``value`` = same attribute/question + same scope
#: + different value (R-25). ``doc_date`` = two candidate versions whose in-document
#: dates are missing or equal, so neither may supersede the other (R-27).
CONFLICT_KINDS = ("value", "doc_date")

#: Tables added by v5 that carry a direct ``tenant_id`` → one uniform RLS policy.
#: Consumed by ``knowledge_policy_kb_tables.RLS_TABLES``.
DERIVED_RLS_TABLES = ("kb_faq_revision", "kb_faq_feedback", "kb_gate_log")


def _document_date_ddl() -> list[str]:
    return [
        "ALTER TABLE kb_document ADD COLUMN IF NOT EXISTS doc_date DATE",
        "ALTER TABLE kb_document ADD COLUMN IF NOT EXISTS doc_date_kind TEXT",
        "ALTER TABLE kb_document ADD COLUMN IF NOT EXISTS doc_date_span TEXT",
        _check("kb_document", "kb_document_doc_date_kind_chk",
               f"doc_date_kind IS NULL OR doc_date_kind IN ({_in(DOC_DATE_KINDS)})"),
        # A date without its verbatim evidence span is NOT usable for supersede
        # (ADR-0054: "ngày phải trích được kèm bằng chứng nguyên văn"). Enforce the
        # pairing in the schema so no writer can persist a bare, unevidenced date.
        _check("kb_document", "kb_document_doc_date_span_chk",
               "doc_date IS NULL OR (doc_date_kind IS NOT NULL "
               "AND doc_date_span IS NOT NULL AND length(btrim(doc_date_span)) > 0)"),
        # Supersede candidates are looked up by (doc_code, doc_date) within a tenant's
        # collections; the partial index keeps it to rows that can actually compete.
        "CREATE INDEX IF NOT EXISTS idx_kb_document_code_date "
        "ON kb_document(doc_code, doc_date) WHERE doc_code IS NOT NULL",
    ]


def _faq_edit_ddl() -> list[str]:
    cols = [
        "paraphrases JSONB NOT NULL DEFAULT '[]'",
        "needs_review BOOLEAN NOT NULL DEFAULT FALSE",
        "needs_review_reason TEXT",
        "source_content_hash TEXT",
        "edited_by TEXT",
        "edited_at TIMESTAMPTZ",
        "retract_reason TEXT",
        "revision INTEGER NOT NULL DEFAULT 1",
    ]
    return [
        *(f"ALTER TABLE kb_faq ADD COLUMN IF NOT EXISTS {c}" for c in cols),
        # Regenerate-after-source-change looks FAQ rows up by their source section.
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_section "
        "ON kb_faq(tenant_id, section_id) WHERE section_id IS NOT NULL",
        # The dedupe probe (same question, same source section) and the T1 serving
        # filter both read (status, needs_review).
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_serving "
        "ON kb_faq(tenant_id, status, needs_review)",
    ]


def _faq_history_ddl() -> list[str]:
    return [
        f"""
        CREATE TABLE IF NOT EXISTS kb_faq_revision (
            id             BIGSERIAL PRIMARY KEY,
            faq_id         BIGINT NOT NULL REFERENCES kb_faq(id),
            tenant_id      TEXT NOT NULL,
            revision       INTEGER NOT NULL,
            question       TEXT NOT NULL,
            answer         TEXT NOT NULL,
            answer_spans   JSONB NOT NULL DEFAULT '[]',
            paraphrases    JSONB NOT NULL DEFAULT '[]',
            origin         TEXT NOT NULL DEFAULT 'generated'
                           CHECK (origin IN ('generated', 'manual')),
            status         TEXT NOT NULL DEFAULT 'candidate'
                           CHECK (status IN ({_in(DERIVED_STATUSES)})),
            effective_from DATE,
            effective_to   DATE,
            edited_by      TEXT NOT NULL DEFAULT '',
            note           TEXT NOT NULL DEFAULT '',
            created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (faq_id, revision)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_revision_faq "
        "ON kb_faq_revision(tenant_id, faq_id, revision DESC)",
        # One row per feedback EVENT (not a counter): the auto-retract rule is a
        # rolling window, so the timestamps are the data (ADR-0055 §6c).
        """
        CREATE TABLE IF NOT EXISTS kb_faq_feedback (
            id         BIGSERIAL PRIMARY KEY,
            faq_id     BIGINT NOT NULL REFERENCES kb_faq(id),
            tenant_id  TEXT NOT NULL,
            helpful    BOOLEAN NOT NULL,
            message_id TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_feedback_window "
        "ON kb_faq_feedback(tenant_id, faq_id, created_at DESC)",
        # A given assistant message may only be counted once per direction, so a
        # user toggling 👎 → 👍 → 👎 cannot manufacture a retraction.
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_faq_feedback_message "
        "ON kb_faq_feedback(faq_id, message_id) WHERE message_id IS NOT NULL",
    ]


def _gate_log_ddl() -> list[str]:
    return [
        f"""
        CREATE TABLE IF NOT EXISTS kb_gate_log (
            id           BIGSERIAL PRIMARY KEY,
            tenant_id    TEXT NOT NULL,
            subject_kind TEXT NOT NULL CHECK (subject_kind IN ('faq', 'fact')),
            subject_id   BIGINT,
            document_id  BIGINT,
            section_path TEXT NOT NULL DEFAULT '',
            decision     TEXT NOT NULL CHECK (decision IN ({_in(GATE_DECISIONS)})),
            reason_code  TEXT NOT NULL DEFAULT '',
            detail       TEXT NOT NULL DEFAULT '',
            gate_version TEXT NOT NULL DEFAULT '',
            actor        TEXT NOT NULL DEFAULT '',
            created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_gate_log_recent "
        "ON kb_gate_log(tenant_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_kb_gate_log_subject "
        "ON kb_gate_log(tenant_id, subject_kind, subject_id)",
    ]


def _conflict_ddl() -> list[str]:
    return [
        "ALTER TABLE kb_conflict ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'value'",
        "ALTER TABLE kb_conflict ADD COLUMN IF NOT EXISTS detail TEXT NOT NULL DEFAULT ''",
        _check("kb_conflict", "kb_conflict_kind_chk", f"kind IN ({_in(CONFLICT_KINDS)})"),
    ]


def derived_ddl() -> list[str]:
    """All v5 statements, in dependency order (columns before the indexes on them)."""
    return [
        *_document_date_ddl(), *_faq_edit_ddl(), *_faq_history_ddl(),
        *_gate_log_ddl(), *_conflict_ddl(),
    ]


__all__ = [
    "CONFLICT_KINDS", "DERIVED_RLS_TABLES", "DOC_DATE_KINDS", "GATE_DECISIONS",
    "derived_ddl",
]
