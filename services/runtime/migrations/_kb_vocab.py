"""KB CHECK vocabularies, ONE place — the v2 KB migrations ported by spec ``kb-v2-port`` T-2.

v2 (``frt-aix-bo`` @ ``a51e47ba``) widened four CHECK vocabularies wave after wave,
each wave DROPping and re-ADDing the same named constraint:

* ``kb_gate_log_decision_chk`` — feedback-wave → quality-wave-2 → governance-wave-4 →
  faq-delete-wave-4 (four writers);
* ``kb_faq_status_chk`` / ``kb_faq_revision_status_chk`` — feedback-wave →
  faq-delete-wave-4 (two writers each);
* ``kb_message_outcome_chk`` — quality-wave-2 → harness-hardening (two writers).

v3 creates a database with its FINAL shape (R-2b; spec ``kb-v2-port`` R-26: "one final
writer per widened CHECK"), so each constraint is written ONCE, by the first module
that owns it, with the vocabulary every later wave needs. The later waves keep their
public names (``WAVE2_GATE_DECISIONS``, ``FAQ_STATUSES_WITH_DELETE``, … — v2 stores
import them) by re-exporting from here, and the two waves whose ONLY v2 change was a
widening (``kb_governance_wave4``, ``kb_faq_delete_wave4``) now VERIFY that the single
writer admitted their verbs and fail loud otherwise.

:data:`FINAL_CHECKS` is the ownership table: constraint → (table, column, writer
module, vocabulary). The schema test pins every row against the live catalog.

This module holds tuples only — no DDL, no I/O — so every KB migration can import it
without an import cycle (it depends only on the base KB vocabulary modules).
"""
from __future__ import annotations

from .knowledge_policy_kb import DERIVED_STATUSES, DOC_CHECK_STATUSES, VERDICTS
from .knowledge_policy_kb_derived import GATE_DECISIONS

# ── kb_faq.status / kb_faq_revision.status ───────────────────────────────────

#: R-6 (kb-feedback-wave): ``changes_requested`` = "Yêu cầu chỉnh sửa", the reviewer
#: sends the FAQ back with ``review_note`` instead of rejecting it. Kept OUT of
#: ``kb_fact`` (facts have no human edit round-trip). This is the vocabulary the FAQ
#: stores VALIDATE against; ``deleted`` is deliberately not in it (below).
FAQ_STATUSES = (*DERIVED_STATUSES, "changes_requested")

#: R-32 (kb-harness-wave-4): the FAQ soft-delete terminal state — a human removed this
#: ONE row, keeping its audit trail; no restore path walks it. FAQ-only.
STATUS_DELETED = "deleted"

#: What ``kb_faq_status_chk`` / ``kb_faq_revision_status_chk`` admit.
FAQ_STATUSES_WITH_DELETE = (*FAQ_STATUSES, STATUS_DELETED)

# ── kb_gate_log.decision ─────────────────────────────────────────────────────

#: R-6: every FAQ transition is journalled, including the send-back.
FAQ_GATE_DECISIONS = (*GATE_DECISIONS, "changes_requested")
#: R-19 (kb-quality-wave-2): ``submitted`` = sent into the approval chain ·
#: ``stage_approved`` = a stage passed it on (``published`` stays FINAL).
WAVE2_GATE_DECISIONS = (*FAQ_GATE_DECISIONS, "submitted", "stage_approved")
#: R-22 (kb-harness-wave-4): document-lifecycle verbs no FAQ decision names.
DOC_LIFECYCLE_DECISIONS = ("created", "reingested", "recategorized")
WAVE4_GATE_DECISIONS = (
    *WAVE2_GATE_DECISIONS,
    *(d for d in DOC_LIFECYCLE_DECISIONS if d not in WAVE2_GATE_DECISIONS),
)
#: R-32: the gate verdict journalled for an FAQ soft-delete.
DECISION_DELETED = "deleted"
#: spec ``kb-doc-faq-lifecycle`` D-14 / R-10b: the last-stage lead OVERRODE the
#: grounding gate with a written reason — journalled as its own verdict so the gate's
#: result and the human decision stay two rows, never one silently loosened check.
#: (Cancel = ``rejected`` and remove = ``retracted`` already exist, D-6 — no new verb.)
DECISION_OVERRIDDEN = "overridden"
LIFECYCLE_GATE_DECISIONS = (DECISION_OVERRIDDEN,)
#: What ``kb_gate_log_decision_chk`` admits.
GATE_DECISIONS_WITH_DELETE = (
    *WAVE4_GATE_DECISIONS,
    *(d for d in (DECISION_DELETED, *LIFECYCLE_GATE_DECISIONS)
      if d not in WAVE4_GATE_DECISIONS),
)

# ── spec kb-doc-faq-lifecycle (T-1): document / FAQ lifecycle vocabularies ────
# Machine codes; the Vietnamese labels live in the Portal copy only. Written ONCE by
# ``kb_doc_faq_lifecycle`` (rows in :data:`FINAL_CHECKS` below); later stages import
# them from HERE, never re-spell them.

#: ``kb_document.lifecycle_status`` (D-1, R-1) — the business axis, the 8 states of the
#: requirement doc §5. ``kb_document.status`` stays the processing/content axis.
LIFECYCLE_OCR_REVIEW = "ocr_review"          # Chờ duyệt OCR
LIFECYCLE_OCR_REJECTED = "ocr_rejected"      # Từ chối duyệt OCR (terminal)
LIFECYCLE_PENDING_EFFECTIVE = "pending_effective"  # Chờ hiệu lực
LIFECYCLE_EFFECTIVE = "effective"            # Hiệu lực
LIFECYCLE_REMOVED = "removed"                # Đã gỡ (terminal)
LIFECYCLE_EXPIRED = "expired"                # Hết hiệu lực (terminal)
LIFECYCLE_SUPERSEDED = "superseded"          # Bị thay thế (terminal)
LIFECYCLE_REPLACE_REJECTED = "replace_rejected"  # Từ chối thay thế (terminal)
DOC_LIFECYCLE_STATUSES = (
    LIFECYCLE_OCR_REVIEW, LIFECYCLE_OCR_REJECTED, LIFECYCLE_PENDING_EFFECTIVE,
    LIFECYCLE_EFFECTIVE, LIFECYCLE_REMOVED, LIFECYCLE_EXPIRED, LIFECYCLE_SUPERSEDED,
    LIFECYCLE_REPLACE_REJECTED,
)
#: Terminal states — no way out (R-1). A document here never re-enters serving.
DOC_LIFECYCLE_TERMINAL = (
    LIFECYCLE_OCR_REJECTED, LIFECYCLE_REMOVED, LIFECYCLE_EXPIRED, LIFECYCLE_SUPERSEDED,
    LIFECYCLE_REPLACE_REJECTED,
)

#: ``kb_faq.origin_kind`` (R-18, ``nguon_sinh``). ``LEAD`` = AI-generated for a document
#: the level-2 lead (Trưởng bộ phận, ``kb.lead``) of its department uploaded /
#: re-uploaded; the two MANUAL_*
#: kinds are UC13 single additions by level 1 / level 2. Written at creation, never
#: changed.
ORIGIN_AI = "AI"
ORIGIN_LEAD = "LEAD"
ORIGIN_MANUAL_AUTHOR = "MANUAL_AUTHOR"
ORIGIN_MANUAL_LEAD = "MANUAL_LEAD"
FAQ_ORIGIN_KINDS = (ORIGIN_AI, ORIGIN_LEAD, ORIGIN_MANUAL_AUTHOR, ORIGIN_MANUAL_LEAD)

#: ``kb_faq.source_kind`` (R-18, ``loai_nguon``): text layer vs OCR.
SOURCE_TEXT = "TEXT"
SOURCE_OCR = "OCR"
FAQ_SOURCE_KINDS = (SOURCE_TEXT, SOURCE_OCR)

#: ``kb_faq.removal_code`` (R-8, requirement doc §6.2) — data codes shown in UI/reports,
#: kept verbatim. ``MIGRATED`` = a pre-lifecycle retraction whose cause cannot be
#: derived (R-23). None of these is a cancel (BR-02, BR-16). v2 R-36 / D-22: the lead's
#: single removal is ``GO_LE`` (was ``HR_GO_LE`` — the old spelling survives only in the
#: conversion of ``kb_lifecycle_v2``, which rewrites stored rows and the CHECK).
REMOVAL_LEAD_SINGLE = "GO_LE"
REMOVAL_CLEAR_REUPLOAD = "CLEAR_TAI_LAI_FILE"
REMOVAL_CASCADE_DOC_REMOVED = "CASCADE_VB_GO"
REMOVAL_CASCADE_EXPIRED = "CASCADE_HET_HL"
REMOVAL_CASCADE_REPLACED = "CASCADE_THAY_THE"
REMOVAL_CASCADE_REPLACE_REJECTED = "CASCADE_TU_CHOI_THAY_THE"
REMOVAL_MIGRATED = "MIGRATED"
FAQ_REMOVAL_CODES = (
    REMOVAL_LEAD_SINGLE, REMOVAL_CLEAR_REUPLOAD, REMOVAL_CASCADE_DOC_REMOVED,
    REMOVAL_CASCADE_EXPIRED, REMOVAL_CASCADE_REPLACED, REMOVAL_CASCADE_REPLACE_REJECTED,
    REMOVAL_MIGRATED,
)

#: ``kb_faq.first_decision`` (M1–M9 denominators: "has a first decision"). FAQ status
#: words, not new ones (D-6): ``published`` = Đã duyệt, ``rejected`` = Huỷ.
FAQ_FIRST_DECISIONS = ("published", "rejected")

#: Approval level of an actor / of the FAQ when cancelled (``huy_boi`` /
#: ``cap_duyet_khi_huy``): 1 = Nhân viên soạn (``kb.author``), 2 = Trưởng bộ phận
#: (``kb.lead``).
APPROVAL_LEVELS = (1, 2)

#: v2 R-36 / D-22: how a stored level travels on the API / export / UI — ONE mapping
#: for every reader (the DB keeps 1 / 2). ``cancel_by`` = who cancelled (``huy_boi``),
#: ``cancel_level`` = the FAQ's level when cancelled (``cap_duyet_khi_huy``).
CANCEL_BY_CODES: dict[int, str] = {1: "AUTHOR", 2: "LEAD"}
CANCEL_LEVEL_CODES: dict[int, str] = {1: "CAP_1", 2: "CAP_2"}

# ── spec kb-doc-faq-lifecycle v2 (T-13): kill switch + eval department ────────

#: ``kb_chat_switch.state`` (R-40 / D-18): ``on`` = the KB answers, ``off`` = every
#: KB turn gets the fixed notice. A missing row / failed read is treated as ``off``.
CHAT_SWITCH_ON = "on"
CHAT_SWITCH_OFF = "off"
CHAT_SWITCH_STATES = (CHAT_SWITCH_ON, CHAT_SWITCH_OFF)
#: ``kb_chat_switch_log.action``: turned off / turned on / notice or contact edited.
CHAT_SWITCH_LOG_MESSAGE = "message"
CHAT_SWITCH_LOG_ACTIONS = (CHAT_SWITCH_OFF, CHAT_SWITCH_ON, CHAT_SWITCH_LOG_MESSAGE)

#: R-25 / D-17 (B OQ-11): the technical department that owns the golden category. No
#: one holds a level in it (even with a ``kb/eval/*`` group); it never enters a queue.
EVAL_DEPARTMENT = "eval"
#: The golden category's slug — the same value as
#: ``services.runtime.ai.eval.kb_faq_golden_run.EVAL_PREFIX`` (a migration must not
#: import the eval runner).
EVAL_CATEGORY_SLUG = "eval-faq-golden"

# ── kb_message.verdict / kb_message.outcome ──────────────────────────────────

#: R-6 (kb-quality-wave-2): a user turn's terminal outcome = every verdict + ``aborted``.
TURN_OUTCOMES = (*VERDICTS, "aborted")
#: R-1 (kb-harness-hardening): the turn ended because a leg of the harness FAILED
#: (retrieval / embedding / rerank / DB / LLM out of retries), not because the corpus
#: has no answer — so it must never be recorded as ``abstained``.
INFRA_ERROR = "infra_error"
#: What ``kb_message_verdict_check`` admits.
HARDENING_VERDICTS = (*VERDICTS, INFRA_ERROR)
#: v2 R-40 / D-18: the turn hit the kill switch (or its state could not be read) and got
#: the fixed notice — no model, no cache, not unanswered, outside M1–M9 and golden.
TURN_PAUSED = "paused"
#: What ``kb_message_outcome_chk`` admits (``paused`` added by v2; an existing DB is
#: converged by ``kb_lifecycle_v2`` re-running the ONE writer's DDL).
HARDENING_TURN_OUTCOMES = (*TURN_OUTCOMES, INFRA_ERROR, TURN_PAUSED)

# ── ownership table ──────────────────────────────────────────────────────────

#: ``constraint -> (table, column, ONE writer module, admitted vocabulary)``.
FINAL_CHECKS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "kb_document_status_chk": (
        "kb_document", "status", "knowledge_policy_kb", DOC_CHECK_STATUSES),
    "kb_faq_status_chk": (
        "kb_faq", "status", "kb_feedback_wave", FAQ_STATUSES_WITH_DELETE),
    "kb_faq_revision_status_chk": (
        "kb_faq_revision", "status", "kb_feedback_wave", FAQ_STATUSES_WITH_DELETE),
    "kb_gate_log_decision_chk": (
        "kb_gate_log", "decision", "kb_feedback_wave", GATE_DECISIONS_WITH_DELETE),
    "kb_message_outcome_chk": (
        "kb_message", "outcome", "kb_quality_wave2", HARDENING_TURN_OUTCOMES),
    "kb_message_verdict_check": (
        "kb_message", "verdict", "kb_harness_hardening", HARDENING_VERDICTS),
    "kb_document_lifecycle_status_chk": (
        "kb_document", "lifecycle_status", "kb_doc_faq_lifecycle", DOC_LIFECYCLE_STATUSES),
    "kb_faq_origin_kind_chk": (
        "kb_faq", "origin_kind", "kb_doc_faq_lifecycle", FAQ_ORIGIN_KINDS),
    "kb_faq_source_kind_chk": (
        "kb_faq", "source_kind", "kb_doc_faq_lifecycle", FAQ_SOURCE_KINDS),
    "kb_faq_removal_code_chk": (
        "kb_faq", "removal_code", "kb_doc_faq_lifecycle", FAQ_REMOVAL_CODES),
    "kb_faq_first_decision_chk": (
        "kb_faq", "first_decision", "kb_doc_faq_lifecycle", FAQ_FIRST_DECISIONS),
}


def constraint_admits(conn, conname: str, tokens: tuple[str, ...]) -> list[str]:
    """Tokens of ``tokens`` the live CHECK ``conname`` does NOT admit (read-only).

    Probed by the constraint DEFINITION, never by its name (a name proves nothing — the
    narrow and the wide form share it). A missing constraint admits nothing.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT pg_get_constraintdef(c.oid) AS def FROM pg_constraint c "
            "WHERE c.contype = 'c' AND c.conname = %s", (conname,))
        row = cur.fetchone()
    if row is None:
        return list(tokens)
    definition = str(row["def"] if isinstance(row, dict) else row[0])
    return [t for t in tokens if f"'{t}'" not in definition]


__all__ = [
    "APPROVAL_LEVELS", "CANCEL_BY_CODES", "CANCEL_LEVEL_CODES", "CHAT_SWITCH_LOG_ACTIONS",
    "CHAT_SWITCH_LOG_MESSAGE", "CHAT_SWITCH_OFF", "CHAT_SWITCH_ON", "CHAT_SWITCH_STATES",
    "EVAL_CATEGORY_SLUG", "EVAL_DEPARTMENT", "TURN_PAUSED", "DECISION_OVERRIDDEN", "DOC_LIFECYCLE_STATUSES",
    "DOC_LIFECYCLE_TERMINAL", "FAQ_FIRST_DECISIONS", "FAQ_ORIGIN_KINDS",
    "FAQ_REMOVAL_CODES", "FAQ_SOURCE_KINDS", "LIFECYCLE_EFFECTIVE", "LIFECYCLE_EXPIRED",
    "LIFECYCLE_GATE_DECISIONS", "LIFECYCLE_OCR_REJECTED", "LIFECYCLE_OCR_REVIEW",
    "LIFECYCLE_PENDING_EFFECTIVE", "LIFECYCLE_REMOVED", "LIFECYCLE_REPLACE_REJECTED",
    "LIFECYCLE_SUPERSEDED", "ORIGIN_AI", "ORIGIN_LEAD", "ORIGIN_MANUAL_AUTHOR",
    "ORIGIN_MANUAL_LEAD", "REMOVAL_CASCADE_DOC_REMOVED", "REMOVAL_CASCADE_EXPIRED",
    "REMOVAL_CASCADE_REPLACED", "REMOVAL_CASCADE_REPLACE_REJECTED",
    "REMOVAL_CLEAR_REUPLOAD", "REMOVAL_LEAD_SINGLE", "REMOVAL_MIGRATED", "SOURCE_OCR",
    "SOURCE_TEXT",
    "DECISION_DELETED", "DOC_LIFECYCLE_DECISIONS", "FAQ_GATE_DECISIONS", "FAQ_STATUSES",
    "FAQ_STATUSES_WITH_DELETE", "FINAL_CHECKS", "GATE_DECISIONS_WITH_DELETE",
    "HARDENING_TURN_OUTCOMES", "HARDENING_VERDICTS", "INFRA_ERROR", "STATUS_DELETED",
    "TURN_OUTCOMES", "WAVE2_GATE_DECISIONS", "WAVE4_GATE_DECISIONS",
    "constraint_admits",
]
