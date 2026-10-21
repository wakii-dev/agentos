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
#: What ``kb_gate_log_decision_chk`` admits.
GATE_DECISIONS_WITH_DELETE = (
    *WAVE4_GATE_DECISIONS,
    *(d for d in (DECISION_DELETED,) if d not in WAVE4_GATE_DECISIONS),
)

# ── kb_message.verdict / kb_message.outcome ──────────────────────────────────

#: R-6 (kb-quality-wave-2): a user turn's terminal outcome = every verdict + ``aborted``.
TURN_OUTCOMES = (*VERDICTS, "aborted")
#: R-1 (kb-harness-hardening): the turn ended because a leg of the harness FAILED
#: (retrieval / embedding / rerank / DB / LLM out of retries), not because the corpus
#: has no answer — so it must never be recorded as ``abstained``.
INFRA_ERROR = "infra_error"
#: What ``kb_message_verdict_check`` admits.
HARDENING_VERDICTS = (*VERDICTS, INFRA_ERROR)
#: What ``kb_message_outcome_chk`` admits.
HARDENING_TURN_OUTCOMES = (*TURN_OUTCOMES, INFRA_ERROR)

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
    "DECISION_DELETED", "DOC_LIFECYCLE_DECISIONS", "FAQ_GATE_DECISIONS", "FAQ_STATUSES",
    "FAQ_STATUSES_WITH_DELETE", "FINAL_CHECKS", "GATE_DECISIONS_WITH_DELETE",
    "HARDENING_TURN_OUTCOMES", "HARDENING_VERDICTS", "INFRA_ERROR", "STATUS_DELETED",
    "TURN_OUTCOMES", "WAVE2_GATE_DECISIONS", "WAVE4_GATE_DECISIONS",
    "constraint_admits",
]
