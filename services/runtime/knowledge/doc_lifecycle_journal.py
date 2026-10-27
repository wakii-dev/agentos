"""Document-lifecycle journal (R-22) — ``docs/specs/kb-harness-wave-4.html`` T-4.

One place that turns a *document lifecycle verb* into an append-only row in
``kb_gate_log``, through the ONE journal writer the whole KB uses
(:func:`services.runtime.knowledge.faq_store.log_gate`). The BU complaint this closes:
"after a document is ingested / archived / superseded nobody can see *who* did it, or
even that it happened" — nine lifecycle write points existed and none journaled.

**Why a map, not nine ``if``\\ s (rules §0 invariant 3 — fix at the generic tier).**
Each call site used to decide, inline, what to write — or wrote nothing. Here the verb
vocabulary is DATA: :data:`DOC_LIFECYCLE_GATE` maps ``verb → (decision, reason_code)``
exactly as ``doc_ingest.OCR_REVIEW_GATE`` maps ``decision → (gate_decision,
reason_code)``. A call site states its VERB; this module owns the translation to the
``kb_gate_log`` vocabulary and the metric labels. Adding a verb is a one-line edit
here, not nine edits spread across ``doc_ingest`` / ``kb_reingest`` / ``supersede`` /
``source_store``.

**Why no new actor column on ``kb_document`` (R-22, explicit).** "Who touched this
document" must have ONE answer, and ``kb_gate_log`` (append-only, with ``actor`` /
``actor_role``) already is it. A ``created_by`` / ``updated_by`` column on
``kb_document`` would be a second, divergent source of truth — forbidden. The actor
flows in as an argument and lands on the journal row; ``actor=""`` is legitimate for
the automatic paths (a connector sync archiving a tombstoned record, the ingest
pipeline releasing a document) exactly as ``faq_store.log_gate`` already treats
``actor`` as optional for the gate's own non-human decisions.

**Fail-loud on an unknown verb.** :func:`journal` raises ``KeyError`` via
:data:`DOC_LIFECYCLE_GATE` if a caller invents a verb — it cannot silently write a
blank/wrong decision that the ``kb_gate_log_decision_chk`` (widened by
``migrations/kb_governance_wave4``) would then reject at the database with a far less
legible error. The ``decision`` half of every entry here is admitted by that CHECK;
:func:`services.runtime.migrations.kb_governance_wave4.schema_complete` keeps the two
from drifting.

Contract handed to T-6 (R-29 re-ingest/dedup) and T-11 (R-30 recategorize) in
``docs/_handoff/kb-harness-wave-4-stage-1-t4-done.md``.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

#: ``subject_kind`` every row this module writes carries. Already admitted by
#: ``knowledge_policy_kb.GATE_SUBJECT_KINDS`` (v7) — this module never widens it.
SUBJECT_KIND = "document"

#: Document-lifecycle verb → ``(kb_gate_log.decision, kb_gate_log.reason_code)``.
#:
#: The VERB is the business event a call site reports; the DECISION is the bounded
#: ``kb_gate_log`` vocabulary (its CHECK is ``migrations/kb_governance_wave4``) and the
#: REASON_CODE is the bounded metric label on ``agentos_kb_gate_decision_total`` — both
#: code-controlled, never free text, never per-document (same discipline as
#: ``doc_ingest.OCR_REVIEW_GATE``). Q28's eight verbs:
#:
#:   =================  ============  =========================
#:   verb               decision      reason_code
#:   =================  ============  =========================
#:   created            created       document_created
#:   recategorized      recategorized document_recategorized
#:   reingested         reingested    document_reingested
#:   archived           retracted     document_archived
#:   restored           restored      document_restored
#:   superseded         superseded    document_superseded
#:   ocr_approved       published     document_ocr_approved
#:   ocr_rejected       rejected      document_ocr_rejected
#:   =================  ============  =========================
#:
#: ``created`` / ``recategorized`` / ``reingested`` are the three verbs wave 4 adds to
#: the decision vocabulary (``kb_governance_wave4.DOC_LIFECYCLE_DECISIONS``); the other
#: five reuse decisions that already mean precisely the right thing. ``ocr_approved`` /
#: ``ocr_rejected`` reproduce exactly what ``routes_kb_ocr`` already writes via
#: ``OCR_REVIEW_GATE`` (so the OCR surface MAY migrate to this module later without
#: changing a single stored value — same decision, same reason_code).
DOC_LIFECYCLE_GATE: dict[str, tuple[str, str]] = {
    "created": ("created", "document_created"),
    "recategorized": ("recategorized", "document_recategorized"),
    "reingested": ("reingested", "document_reingested"),
    "archived": ("retracted", "document_archived"),
    "restored": ("restored", "document_restored"),
    "superseded": ("superseded", "document_superseded"),
    "ocr_approved": ("published", "document_ocr_approved"),
    "ocr_rejected": ("rejected", "document_ocr_rejected"),
    # spec kb-doc-faq-lifecycle (T-4, BR-14): the business lifecycle axis. Decisions
    # reuse the words ``kb_gate_log_decision_chk`` already admits (no CHECK change);
    # the reason_code says which event it was.
    "effective": ("published", "document_effective"),
    "pending_effective": ("retracted", "document_pending_effective"),
    "removed": ("retracted", "document_removed"),
    "expired": ("retracted", "document_expired"),
    "replace_rejected": ("rejected", "document_replace_rejected"),
    "replace_confirmed": ("published", "document_replace_confirmed"),
    "ocr_edited": ("reingested", "document_ocr_edited"),
    "reuploaded": ("reingested", "document_reuploaded"),
    "dates_edited": ("recategorized", "document_dates_edited"),
}

#: Lifecycle state → the verb its arrival is journalled under (``transition``).
LIFECYCLE_STATE_VERB: dict[str, str] = {
    "effective": "effective", "pending_effective": "pending_effective",
    "removed": "removed", "expired": "expired", "superseded": "superseded",
    "replace_rejected": "replace_rejected", "ocr_rejected": "ocr_rejected",
}

#: The verbs, for callers/tests that want to enumerate the contract.
DOC_LIFECYCLE_VERBS: tuple[str, ...] = tuple(DOC_LIFECYCLE_GATE)


def journal(
    conn: Any, tenant_id: str, *, verb: str, document_id: int,
    actor: str = "", actor_role: str = "", detail: str = "",
    section_path: str = "",
) -> int:
    """Append one document-lifecycle row to ``kb_gate_log``; return its row id.

    ``verb`` MUST be a key of :data:`DOC_LIFECYCLE_GATE` (fail-loud ``KeyError``
    otherwise — a mistyped verb is a bug, not a blank journal row). ``actor`` may be
    empty for an automatic path (connector sync, ingest pipeline); a human path passes
    the acting principal and, where known, its role (R-19 "which role decided").

    Delegates to the ONE writer :func:`faq_store.log_gate`, so this module adds no
    second INSERT into ``kb_gate_log`` and automatically feeds
    ``agentos_kb_gate_decision_total{subject_kind,decision,reason_code}`` (R-22 metric
    — no new counter). The caller owns the transaction and commits.
    """
    from . import faq_store

    decision, reason_code = DOC_LIFECYCLE_GATE[verb]
    return faq_store.log_gate(
        conn, tenant_id,
        subject_kind=SUBJECT_KIND, decision=decision, document_id=int(document_id),
        reason_code=reason_code, detail=detail, section_path=section_path,
        actor=actor, actor_role=actor_role,
    )


def journal_event(
    conn: Any, tenant_id: str, *, verb: str, document_id: int, actor: str,
    facts: dict[str, Any],
) -> int:
    """BR-14 row: ``facts`` (from → to, row version, reason, old/new values) is stored
    as compact JSON in ``detail`` so the audit reads back field by field."""
    import json

    text = json.dumps({k: v for k, v in facts.items() if v is not None},
                      ensure_ascii=False, default=str, separators=(",", ":"))
    return journal(conn, tenant_id, verb=verb, document_id=document_id,
                   actor=actor or "SYSTEM", detail=text[:1000])


def journal_admin_patch(
    conn: Any, tenant_id: str, document_id: int, *, before: dict[str, Any],
    status: str | None, category_id: int | None, clear_category: bool, actor: str,
) -> list[str]:
    """Journal what an admin ``PATCH /kb/documents/{id}`` changed; return the verbs.

    The PATCH is the only admin write that can archive, restore or recategorize a
    document without going through :mod:`source_store`, so before kb-v2-port T-14 it
    changed the lifecycle with ZERO ``kb_gate_log`` rows (v2 gap). Only a REAL change
    is journaled: re-sending the current status or category writes nothing, so a
    double-click cannot inflate the journal. ``before`` is the row read before the
    UPDATE. Caller owns the transaction.
    """
    verbs: list[str] = []
    old_status = str(before.get("status") or "")
    if status is not None and status != old_status:
        if status == "archived":
            verbs.append("archived")
        elif old_status == "archived":
            verbs.append("restored")
    old_category = before.get("category_id")
    new_category = None if clear_category else category_id
    if (clear_category or category_id is not None) and new_category != old_category:
        verbs.append("recategorized")
    for verb in verbs:
        journal(conn, tenant_id, verb=verb, document_id=int(document_id), actor=actor)
    return verbs


__all__ = [
    "DOC_LIFECYCLE_GATE", "DOC_LIFECYCLE_VERBS", "LIFECYCLE_STATE_VERB", "SUBJECT_KIND",
    "journal", "journal_admin_patch", "journal_event",
]
