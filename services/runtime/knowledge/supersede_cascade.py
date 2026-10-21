"""Retiring a document and retracting what was derived from it — one rule, one place
(R-27, R-24 §5; TD-0375, TD-0376).

Ordering two versions by the date written in the document (:mod:`supersede`) and
pulling the derived FAQ/facts of whatever left service (:mod:`faq_lifecycle`) are not
two decisions — they are one. Gate condition 5 says nothing derived from a document
that is not live may be served, so a retire that forgets the retraction keeps
answering from a dead version through T1.

This module exists because that chain has **several** callers and must not be copied
between them (rules.md §6.4). :func:`retract_derived_for` is the shared half; every
ground reaches it:

* :func:`services.runtime.activities.kb_ingest._apply_dates_and_supersede` — right
  after ingest, for every document that lands ``ready`` immediately;
* :func:`services.runtime.knowledge.doc_ingest.resolve_ocr_review` — when a human
  releases OCR text, which is the FIRST moment a scanned document is live;
* :func:`services.runtime.knowledge.doc_ingest.supersede_previous` — the EXPLICIT
  grounds (an operator's ``supersedes_id``, or the same source record re-ingested).
  TD-0376: that path used to only flip ``status='superseded'``, so an FAQ derived
  from a document replaced by name kept reading ``published`` in the admin screens
  while the date path (same outcome, different ground) retracted correctly. The
  retraction now lives INSIDE the writer, for the same reason the "actor must be
  live" guard does (``doc_ingest._ACTOR_IS_LIVE``): a rule at the writer cannot be
  reintroduced by a future caller forgetting to chain it, one at the call site can;
* ``PATCH /kb/documents/{id}`` — an admin archiving a document or closing its
  effective window (spec ``kb-feedback-wave`` R-2), with
  :data:`RETRACT_REASON_NOT_LIVE` instead of "replaced".

Pure DB: every write goes through the ``conn`` it is handed and **the caller commits**,
so the review gate can run the chain inside the request transaction that flips the
status (approve + order + retract land atomically, or not at all).
"""
from __future__ import annotations

import logging
from typing import Any

from . import faq_gate, faq_lifecycle, supersede

logger = logging.getLogger(__name__)

#: ``kb_faq.retract_reason`` / ``kb_gate_log.reason_code`` for derived content whose
#: source document was replaced by another version. Bounded vocabulary (the gate log
#: feeds metric labels), and the SAME value on both call paths — an FAQ retracted at
#: ingest and one retracted at OCR approval must be attributable to one cause. Taken
#: from :mod:`faq_gate` rather than re-spelled here: one vocabulary, one owner.
RETRACT_REASON = faq_gate.REASON_SOURCE_CHANGED

#: Reason for derived content whose source document left service WITHOUT being
#: replaced — an admin archived it, or its effective window closed (spec
#: ``kb-feedback-wave`` R-2 / #14). Distinct from :data:`RETRACT_REASON` on purpose:
#: "replaced by a newer version" and "withdrawn with nothing behind it" are different
#: answers to "why did this FAQ stop being served?".
RETRACT_REASON_NOT_LIVE = faq_gate.REASON_SOURCE_NOT_LIVE


def retract_derived_for(
    conn: Any, tenant_id: str, document_ids: Any, *,
    reason: str = RETRACT_REASON, actor: str = "system",
) -> list[int]:
    """Retract the FAQ/facts derived from every document in ``document_ids``.

    THE one place that turns "this document is no longer in service" into "nothing
    derived from it is served" (gate condition 5, R-24 §5). Every ground funnels
    through here — the in-document date (:func:`apply_date_supersede_cascade`), the
    explicit grounds (:func:`~.doc_ingest.supersede_previous`, TD-0376) and an admin
    archiving/expiring a document (``PATCH /kb/documents/{id}``) — so the rule cannot
    hold on one path and be missing on another, which is exactly how TD-0376 arose:
    the date path retracted, the explicit path only flipped ``status``.

    Deduplicates ids (the same document can be retired on two grounds in one pass)
    and returns the FAQ ids actually retracted, in encounter order. Idempotent:
    :func:`faq_lifecycle.retract_for_document` only touches ``published`` rows, so a
    second call for the same document journals nothing a second time.

    Pure DB — the caller commits, so a retire and its retraction land atomically.
    """
    retracted: list[int] = []
    seen: set[int] = set()
    for raw in document_ids or ():
        document_id = int(raw)
        if document_id in seen:
            continue
        seen.add(document_id)
        retracted += faq_lifecycle.retract_for_document(
            conn, tenant_id, document_id, reason=reason, actor=actor)
    return retracted


def apply_date_supersede_cascade(
    conn: Any, tenant_id: str, document_id: int,
) -> dict[str, Any]:
    """Order ``document_id`` against its peers by doc date, then retract what died.

    Returns :func:`supersede.apply_date_supersede`'s dict unchanged
    (``{superseded_ids, self_superseded, conflict_ids, skipped}``) so both callers
    keep reporting exactly what they reported before this module existed — with the
    cross-level conflict ids (below) appended to ``conflict_ids``, which is the same
    key and the same meaning ("a human must look at this pair").

    Retraction covers BOTH directions of the comparison:

    * every peer this document retired (``superseded_ids``);
    * **this document itself** when the date pass found it to be the OLDER version
      (``self_superseded``) — it is retired on arrival, so its own derived rows must
      go too, not only its predecessors'.

    After the same-tenant ordering, :func:`supersede.apply_parent_precedence` runs
    the CROSS-LEVEL half of D-2 (ADR-0067): a holding-company document with a newer
    in-document date than a subsidiary's same-``doc_code`` version files a
    ``kb_conflict`` for the subsidiary's reviewer. It retires nothing and retracts
    nothing — the subsidiary's version keeps answering (D-2) — so it is deliberately
    placed AFTER the retraction above and cannot interfere with it.

    Nothing is swallowed. A failure here leaves the caller's transaction to roll
    back: a committed "retired" with no retraction is precisely the silent-wrong
    state gate condition 5 exists to prevent.
    """
    result = supersede.apply_date_supersede(conn, tenant_id, int(document_id))
    dead: list[int] = [int(i) for i in result["superseded_ids"]]
    if result["self_superseded"]:
        dead.append(int(document_id))
    retracted = retract_derived_for(conn, tenant_id, dead)
    if retracted:
        logger.info(
            "kb date-supersede cascade tenant=%s doc=%s retired=%s faq_retracted=%s",
            tenant_id, document_id, dead, retracted)
    # Cross-level (parent tenant) precedence — only when this document survived:
    # a version that was just retired has no business flagging anyone else's.
    if not result["self_superseded"]:
        cross = supersede.apply_parent_precedence(conn, tenant_id, int(document_id))
        result["conflict_ids"] = list(result["conflict_ids"]) + cross["conflict_ids"]
    return result


__all__ = ["RETRACT_REASON", "RETRACT_REASON_NOT_LIVE",
           "apply_date_supersede_cascade", "retract_derived_for"]
