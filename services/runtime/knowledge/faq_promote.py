"""Promote a frequently cache-answered question to a ``kb_faq`` CANDIDATE (spec
``llm-cache-and-serving`` R-7; ADR-0055 §3 publish gate).

Split out of :mod:`faq_publish` purely for the 500-LOC code-health budget — it
is the SAME publish path, not a second one: it reuses :func:`faq_gate.verify_spans`
(gate condition 1 — the answer must be verbatim in the source section) and the
:mod:`faq_store` writers, exactly like :func:`faq_publish.publish_derived`.

What is different, and why:

* **status ``candidate``, not ``published``.** The answer cache proves a question
  is *asked often and answered stably*; it does NOT replace human review. The
  candidate surfaces on the admin FAQ screen; a person publishes it (through the
  normal gate) before it ever serves at T1. The governance gate stays in the loop
  (``.kiro`` §0 §11) — the cache never auto-publishes policy.
* **provenance in ``published_by``.** ``kb_faq.origin`` is CHECK-constrained to
  ``{generated, manual}``, so the ``cache-promote`` source is stamped on
  ``published_by`` (free text) + the candidate status, with ``origin='generated'``
  (it IS machine-produced).
* **span derived the ``faq_gen`` way.** The answer the cache replayed is persona
  prose — not a verbatim span the gate can verify. So the span is re-derived from
  the cited document's section exactly as :func:`faq_gen.first_sentence` /
  :func:`faq_gen.section_body` do, which is verbatim by construction.

Idempotent (dedupe via :func:`faq_store.find_existing`), fail-safe to the caller
(returns ``None`` when it cannot ground), and never commits — the caller owns the
transaction (the cache wiring runs it under a SAVEPOINT so a fault cannot poison
the turn).
"""
from __future__ import annotations

import logging
from typing import Any

from . import faq_gate as gate, faq_provenance, faq_store

logger = logging.getLogger(__name__)

#: Provenance stamp written to ``kb_faq.published_by`` for a cache-promoted candidate.
PROMOTE_SOURCE = "cache-promote"


def _section_for_path(
    sections: dict[int, dict[str, Any]], section_path: str,
) -> dict[str, Any] | None:
    """FALLBACK resolution of a citation that carries only a path string.

    R-23: ``section_path`` is not an identity — a re-ingest re-splits the document and
    R-5 rewrites the label, so a path that matched yesterday can match nothing today.
    The durable key is ``(document_id, ord)``, which is why
    :func:`promote_cached_question` prefers ``section_ord`` when the caller has it and
    always STORES it on the row. This stays for citations that predate that field.
    """
    wanted = str(section_path or "")
    for section in sections.values():
        if str(section.get("section_path") or "") == wanted:
            return section
    return None


def promote_cached_question(
    conn: Any, tenant_id: str, *, question: str, document_id: int, section_path: str,
    section_ord: int | None = None, actor: str = PROMOTE_SOURCE,
) -> int | None:
    """Surface a frequently cache-answered question as a ``kb_faq`` CANDIDATE (R-7).

    Returns the FAQ id (new, or the existing one on a dedupe), or ``None`` when it
    could not be grounded (missing / non-``ready`` document, no applicability scope,
    the cited section is gone, or its first sentence is empty). Caller commits.

    The row enters the approval chain's first stage when one is configured (R-19) and
    stays ``candidate`` either way: the cache proves a question is asked often, never
    that an answer may be released — so unlike the generated-FAQ path this one does not
    fall back to a direct publish on a tenant without a chain.
    """
    from . import faq_approval, faq_clean, faq_gen
    from .structure import PATH_SEPARATOR

    doc = gate.load_document(conn, tenant_id, document_id)
    if doc is None or str(doc.get("status") or "") != "ready":
        return None
    scope_ids = sorted({int(s) for s in (doc.get("scope_ids") or [])})
    if not scope_ids:
        return None  # unlabelled content is never servable (R-17)
    sections = gate.load_sections(conn, tenant_id, int(doc["id"]), doc.get("content") or "")
    section = (sections.get(int(section_ord)) if section_ord is not None
               else _section_for_path(sections, section_path))
    if section is None:
        return None
    parts = [p.strip() for p in str(section_path or "").split(PATH_SEPARATOR) if p.strip()]
    leaf = parts[-1] if parts else ""
    span = faq_gen.first_sentence(faq_gen.section_body(str(section.get("text") or ""), leaf))
    # The first sentence of a Q&A-sheet section is the whole markdown field line
    # ("- TRẢ LỜI: …"); strip that scaffolding here too so a promoted candidate is
    # never surfaced with the sheet's own label (G3). Cleaning only cuts a
    # prefix/suffix, so the span stays verbatim and still passes verify_spans below.
    span = faq_clean.clean_faq_answer(span).text
    if not span or not gate.verify_spans(section["text"], [span]).ok:
        return None  # must be verbatim-grounded (gate condition 1) — else do not surface

    existing = faq_store.find_existing(
        conn, tenant_id, question=question, section_id=int(section["id"]),
        document_id=int(document_id))
    if existing is not None:
        return int(existing["id"])  # already surfaced — never duplicate

    _status, stage_id = faq_approval.entry_state(conn, tenant_id, document_id=document_id)
    # R-18: no model wrote this row — its provenance names the cache-promote source.
    faq_id = faq_provenance.insert_generated(
        conn, tenant_id, None, versions=(PROMOTE_SOURCE, PROMOTE_SOURCE), question=question,
        answer=faq_store.answer_from_spans([span]), answer_spans=[span],
        document_id=int(document_id), section_id=int(section["id"]),
        section_path=str(section.get("section_path") or ""), origin="generated",
        status="candidate", approval_stage_id=stage_id,
        section_ord=int(section["ord"]), published_by=actor,
        source_content_hash=section.get("content_hash"),
        embedding=faq_store.embed_question(question))
    faq_store.write_applicability(conn, tenant_id, faq_id, scope_ids)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=faq_approval.DECISION_SUBMITTED, subject_id=faq_id,
                       document_id=int(document_id),
                       section_path=str(section.get("section_path") or ""),
                       reason_code=gate.REASON_OK, detail=PROMOTE_SOURCE,
                       actor=actor, approval_stage_id=stage_id)
    logger.info("kb cache-promote: tenant=%s doc=%s section=%s → candidate faq %s",
                tenant_id, document_id, section["id"], faq_id)
    return faq_id


__all__ = ["PROMOTE_SOURCE", "promote_cached_question"]
