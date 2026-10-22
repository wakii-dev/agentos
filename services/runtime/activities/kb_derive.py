"""Temporal activity: derive FAQ + facts from a ready KB document (spec T-17, T-11).

Runs as the SECOND activity of ``KbIngestWorkflow``, after ``kb_ingest_document`` has
produced ``kb_section`` / ``kb_chunk`` rows and flipped the document to ``ready``.

Why a separate activity rather than more work inside the ingest one:

* the ingest activity's retry policy is tuned for parse/embed faults; an LLM timeout
  must not re-run a 200-page parse + embed;
* derivation is **optional** (``kb_faq_autogen_enabled``) and must be skippable
  without touching the ingest path;
* a failure here leaves a perfectly usable document — retrieval + T2 still answer, we
  just have no T1 shortcut yet. The workflow therefore treats this activity as
  best-effort and never fails the upload over it.

Pipeline: propose (LLM ``light`` tier, or the deterministic mock) → deterministic
5-condition publish gate → intent-example bootstrap.
"""
from __future__ import annotations

import asyncio

import logging
from typing import Any

# Imported at module level ON PURPOSE (kb-faq-admin-restore R-7): the activities
# package loads this module at worker start, so the derive series
# (``agentos_kb_derive_max_tokens_hit_total``) is registered on the worker /metrics
# from boot and scrapes as 0, not only after the first derivation. Import-light
# (``prometheus_client`` only). The count itself is recorded where the call's usage
# is visible — ``knowledge.faq_gen._llm_section`` via ``record_derive_max_tokens_hit``.
from services.runtime.knowledge import metrics_extra as _kb_metrics  # noqa: F401

from . import register

logger = logging.getLogger(__name__)

KB_DERIVE_ACTIVITY = "kb_derive_knowledge"


@register(KB_DERIVE_ACTIVITY)
async def kb_derive_knowledge(
    ctx: dict | None = None, *, params: dict | None = None, **fields: Any,
) -> dict:
    """Derive + auto-publish knowledge for one ready document.

    Payload keys: ``tenant_id`` (required), ``document_id`` (required),
    ``mock`` (optional bool — forces the deterministic proposer),
    ``extracted_scope_ids`` (optional list — gate condition 3).

    Returns the gate report plus ``{skipped, proposer, intent_seed}``. A payload with
    no ``document_id`` (e.g. a duplicate upload) is a no-op, not an error, and a
    document still awaiting OCR review is skipped with ``reason='ocr_review'`` (R-9).
    """
    from services.api.config_flags_extra import kb_faq_autogen_enabled, kb_faq_max_sections
    from services.runtime.knowledge import faq_gen, faq_publish, intent_seed
    from services.runtime.knowledge.doc_ingest import OCR_REVIEW_STATUS
    from services.runtime.knowledge.faq_gate import load_document, load_sections
    from services.runtime.knowledge.structure import split_sections

    from ._db_uow import activity_connection
    from ._heartbeat import heartbeating
    from .kb_ingest import _resolve_tenant, _store_of

    payload: dict[str, Any] = {**(params or {}), **fields}
    tenant_id = _resolve_tenant(ctx, payload)
    document_id = payload.get("document_id")
    if not document_id:
        return {"skipped": True, "reason": "no_document_id"}
    document_id = int(document_id)
    if not kb_faq_autogen_enabled(tenant_id=tenant_id):
        logger.info("kb_derive_knowledge disabled for tenant=%s — skipped", tenant_id)
        return {"skipped": True, "reason": "disabled", "document_id": document_id}

    store = _store_of(ctx)
    with activity_connection(ctx or {}, store) as conn:
        doc = load_document(conn, tenant_id, document_id)
        if doc is None:
            raise ValueError(
                f"kb_derive_knowledge: document {document_id} không thuộc tenant "
                f"{tenant_id!r}")
        # R-9: never derive from text a human has not released yet. `load_document`
        # already returns `status` (`faq_gate._DOC_SQL`), so this is a read of what we
        # have, not a second query. Serving is independently fail-closed
        # (`kb_answer_router._FAQ_SQL` requires `d.status = 'ready'`), so the cost of
        # omitting this check is burning vision/LLM tokens to propose FAQ from OCR
        # output that may still be rejected — and leaving proposal rows pointing at a
        # document that may never go live.
        if str(doc.get("status") or "") == OCR_REVIEW_STATUS:
            logger.info(
                "kb_derive_knowledge: doc=%s đang chờ duyệt OCR — bỏ qua autogen",
                document_id)
            return {"skipped": True, "reason": "ocr_review", "document_id": document_id}
        content = str(doc.get("content") or "")
        # Only sections whose stored hash still matches the content are eligible —
        # load_sections already drops the rest, and proposing against text the gate
        # will refuse to verify would just burn tokens.
        eligible = load_sections(conn, tenant_id, document_id, content)

    sections = [s for s in split_sections(content) if int(s.ord) in eligible]
    # One blocking LLM call per section: keep it off the worker's event loop (the
    # same starvation that froze workflow tasks during a long ingest). Heartbeat
    # around it (TD-0278) — a 40-section document can run for minutes with nothing
    # reported to Temporal, so a pod killed by an HPA scale-down would otherwise
    # stay undetected until the 20-minute start_to_close_timeout.
    async with heartbeating("kb_derive", detail={"document_id": document_id,
                                                 "sections": len(sections)}):
        proposals = await asyncio.to_thread(
            faq_gen.propose_for_sections,
            sections, tenant_id=tenant_id, mock=payload.get("mock"),
            max_sections=kb_faq_max_sections(),
            document_title=str(doc.get("title") or ""))

    scope_ids = payload.get("extracted_scope_ids")
    with activity_connection(ctx or {}, store) as conn:
        report = faq_publish.publish_derived(
            conn, tenant_id, document_id, proposals,
            actor=str(payload.get("actor") or "system"),
            extracted_scope_ids=list(scope_ids) if scope_ids is not None else None)
        conn.commit()
        # Intent examples are grown from the FAQ just published, so this runs last.
        seeded = intent_seed.bootstrap(conn, tenant_id)
        conn.commit()

    out = {**report.as_dict(), "skipped": False, "document_id": document_id,
           "proposer": proposals.proposer, "proposal_errors": list(proposals.errors),
           "intent_seed": seeded}
    logger.info("kb_derive_knowledge tenant=%s doc=%s %s", tenant_id, document_id, out)
    return out


__all__ = ["KB_DERIVE_ACTIVITY", "kb_derive_knowledge"]
