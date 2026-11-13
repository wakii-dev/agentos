"""The OCR review gate — ``POST /kb/documents/{id}/ocr-review`` (spec
``kb-ocr-scanned-pdf`` R-8).

Mounted as a SUB-ROUTER of ``routes_kb_admin`` (same pattern as
``routes_kb_sources``): one ``kb.admin`` surface, one registration in ``app.py``.
It lives in its own module because it is the one ``kb_document`` transition that is
a GOVERNANCE decision rather than metadata editing — it journals an accountable
human into ``kb_gate_log`` and, since TD-0374, is also the moment the previous
version is retired.

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_ocr")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)

#: ``kb_document.status`` a derivation may be started for. The decision alone is NOT
#: enough: approving a document that supersedes ITSELF leaves it ``superseded``
#: (``row['self_superseded']``), and deriving FAQ for a document that is not live
#: would only produce rows the publish gate then quarantines
#: (``faq_gate.verify_source_live``).
DERIVABLE_STATUS = "ready"


async def _get_temporal_client():
    """Monkeypatchable Temporal accessor (same seam as ``routes_kb_admin``)."""
    from .app import _get_temporal_client as app_client

    return await app_client()


def _already_derived(conn, tenant_id: str, document_id: int) -> bool:
    """Has derivation already produced FAQ for this document?

    ``origin='generated'`` is what :func:`faq_publish.publish_derived` writes, in ANY
    gate state (candidate / published / quarantined / retracted) — so this answers
    "has the model already been run over this document", not "is there a live FAQ".
    That is the right question for a token guard: ``publish_derived`` is already
    span-idempotent, so a second run would not duplicate rows, it would just pay for
    the same LLM calls again.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM kb_faq WHERE tenant_id = %s AND source_document_id = %s "
            "  AND origin = 'generated' LIMIT 1",
            (tenant_id, int(document_id)))
        return cur.fetchone() is not None


async def _start_background_derive(
    tenant_id: str, document_id: int, *, actor: str,
) -> dict:
    """Start :class:`KbDeriveKnowledgeWorkflow` for a just-approved document (R-18).

    Returns ``{started, reason}`` — never raises. The OCR approval is ALREADY
    committed when this runs, and it is a governance decision journaled in
    ``kb_gate_log``: it must not be reported as failed because a downstream queue was
    down. So a missing or refusing Temporal client is logged at ERROR (fail-loud, the
    operator can re-run the derivation) and swallowed (degrade-to-resolvable) rather
    than turned into a 5xx that would tell the admin their approval did not happen.

    A duplicate ``workflow_id`` is the IDEMPOTENCY guard doing its job, not a fault:
    the id is derived from the document, so a double-clicked approval cannot start a
    second concurrent derivation (Temporal rejects a start while one is RUNNING).
    """
    from temporalio.exceptions import WorkflowAlreadyStartedError

    from services.runtime.kb_derive_workflow import KB_DERIVE_WORKFLOW

    from ._kb_upload import TASK_QUEUE

    workflow_id = f"kb-derive-{tenant_id}-{document_id}"
    try:
        client = await _get_temporal_client()
    except Exception as exc:  # noqa: BLE001 — never fail an approval over the queue
        logger.error("kb ocr-review: không lấy được Temporal client, FAQ của văn bản "
                     "%s chưa được sinh (duyệt OCR vẫn thành công): %s",
                     document_id, exc)
        return {"started": False, "reason": "temporal_client_error"}
    if client is None:
        # Fail-loud: without this line a scanned document silently keeps zero FAQ —
        # the exact failure mode R-18 exists to close.
        logger.error("kb ocr-review: Temporal không khả dụng — chưa sinh được FAQ cho "
                     "văn bản %s (tenant=%s). Duyệt OCR VẪN thành công; chạy lại "
                     "derivation khi hàng đợi trở lại.", document_id, tenant_id)
        return {"started": False, "reason": "temporal_unavailable"}
    payload = {"tenant_id": tenant_id, "document_id": int(document_id), "actor": actor}
    try:
        await client.start_workflow(KB_DERIVE_WORKFLOW, payload, id=workflow_id,
                                    task_queue=TASK_QUEUE)
    except WorkflowAlreadyStartedError:
        logger.info("kb ocr-review: derivation của văn bản %s đang chạy (%s) — bỏ qua "
                    "lần khởi động trùng", document_id, workflow_id)
        return {"started": False, "reason": "already_running"}
    except Exception as exc:  # noqa: BLE001 — same posture as the None client above
        logger.error("kb ocr-review: gửi derivation thất bại cho văn bản %s "
                     "(duyệt OCR vẫn thành công): %s", document_id, exc)
        return {"started": False, "reason": "dispatch_failed"}
    logger.info("kb ocr-review: đã khởi động derivation nền tenant=%s doc=%s wf=%s",
                tenant_id, document_id, workflow_id)
    return {"started": True, "reason": "started", "workflow_id": workflow_id}


class OcrReviewBody(BaseModel):
    """``decision`` is validated against ``doc_ingest.OCR_REVIEW_DECISIONS`` in the
    writer, not re-declared here as a pattern — one vocabulary, one place."""

    decision: str = Field(..., min_length=1, max_length=20)
    note: str = Field(default="", max_length=1000)
    #: spec kb-doc-faq-lifecycle D-12: required for a lifecycle-managed document.
    row_version: int | None = Field(default=None, ge=1)


class OcrTextBody(BaseModel):
    """UC3 "chỉnh text OCR" — the corrected Markdown of the whole document."""

    text: str = Field(..., min_length=1, max_length=2_000_000)
    row_version: int = Field(..., ge=1)


def _is_managed(tenant_id: str, document_id: int) -> bool:
    from services.runtime.knowledge.doc_lifecycle import load

    with kbdb.kb_connection() as conn:
        row = load(conn, tenant_id, document_id)
    return row is not None and row["lifecycle_status"] is not None


async def _review_managed(document_id: int, body: OcrReviewBody, p: Principal) -> dict:
    """spec kb-doc-faq-lifecycle R-12 (UC3/UC4): Cấp 1 or 2 of the department; approve
    is refused once the expiry date has passed (BR-07) and lands on Chờ hiệu lực /
    Hiệu lực by date; reject is the terminal Từ chối duyệt OCR. Nothing is retired by
    doc code (OQ-3). Derivation starts exactly as on the pre-lifecycle path."""
    from services.runtime.knowledge import doc_lifecycle_actions as actions

    from .config_flags_extra import kb_faq_autogen_enabled
    from .routes_kb_doc_lifecycle import doc_errors

    tenant_id = tenant_of(p)
    decision = body.decision.strip()
    if decision not in ("ready", "archived"):
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "detail": f"decision không hợp lệ: {decision!r}"})
    if body.row_version is None:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {"row_version": "bắt buộc"},
                                  "message_vi": "Thiếu số phiên bản văn bản đang xem."})

    def run() -> tuple[dict, dict, bool]:
        with kbdb.kb_connection() as conn:
            if decision == "ready":
                result = actions.ocr_approve(conn, tenant_id, document_id, actor=p.username,
                                             roles=p.kb_claims, row_version=body.row_version)
            else:
                result = actions.ocr_reject(conn, tenant_id, document_id, actor=p.username,
                                            roles=p.kb_claims, row_version=body.row_version,
                                            note=body.note)
            conn.commit()
            document = kbdb.get_document(conn, tenant_id, document_id) or {}
            pending = (decision == "ready"
                       and str(document.get("status") or "") == DERIVABLE_STATUS
                       and kb_faq_autogen_enabled(tenant_id=tenant_id)
                       and not _already_derived(conn, tenant_id, int(document_id)))
            return result, document, pending

    result, document, derive_pending = doc_errors(run)
    derive = {"started": False, "reason": "not_applicable"}
    if derive_pending:
        derive = await _start_background_derive(tenant_id, int(document_id),
                                                actor=p.username)
    logger.info("kb ocr-review (lifecycle) tenant=%s doc=%s decision=%s actor=%s → %s "
                "derive=%s", tenant_id, document_id, decision, p.username,
                result.get("to"), derive["reason"])
    return {"document": document, "decision": decision,
            "gate_log_id": result.get("journal_id"), "superseded_ids": [],
            "self_superseded": False, "lifecycle": result}


@router.get("/kb/documents/{document_id}/ocr-text")
async def read_ocr_text(
    document_id: int, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """UC3: the ORIGINAL OCR text for the edit box (``/content`` is the chunk text the
    assistant quotes — saving that back could overwrite the original with redaction
    placeholders). Only Cấp 1 / Cấp 2 of the document's department, only at Chờ duyệt
    OCR (``doc_lifecycle_actions.ocr_text_read``); every read is audited
    (``kb.document.ocr_text.read``, length only — the text is never logged)."""
    from services.runtime.knowledge import doc_lifecycle_actions as actions

    from . import _kb_docs_db as kbdocs
    from .routes_kb_doc_lifecycle import doc_errors

    tenant_id = tenant_of(p)

    def run() -> dict:
        with kbdb.kb_connection() as conn:
            return actions.ocr_text_read(conn, tenant_id, document_id, actor=p.username,
                                         roles=p.kb_claims)

    out = doc_errors(run)
    kbdocs.audit_admin_write(tenant_id, p.username, "kb.document.ocr_text.read", {
        "document_id": document_id, "chars": out["chars"],
        "redaction_placeholders": out["redaction_placeholders"]})
    return out


@router.patch("/kb/documents/{document_id}/ocr-text")
async def edit_ocr_text(
    document_id: int, body: OcrTextBody,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """UC3: Cấp 1 or 2 corrects the OCR text before approving it (R-12). The text is
    re-chunked and re-embedded on the same document through the canonical ingestor;
    the document stays at Chờ duyệt OCR. A body still holding redaction placeholders is
    refused (422 ``OCR_TEXT_REDACTED``) — it would overwrite the original."""
    import asyncio

    from services.runtime.knowledge import doc_lifecycle_actions as actions

    from .routes_kb_doc_lifecycle import doc_errors

    tenant_id = tenant_of(p)

    def prepare() -> dict:
        with kbdb.kb_connection() as conn:
            prepared = actions.ocr_edit_prepare(
                conn, tenant_id, document_id, actor=p.username, roles=p.kb_claims,
                row_version=body.row_version, text=body.text)
            conn.commit()
            return prepared

    prepared = doc_errors(prepare)

    def ingest() -> dict:
        with kbdb.kb_connection() as conn:
            result = actions.ocr_edit_ingest(conn, tenant_id, prepared)
            return {"result": result,
                    "document": kbdb.get_document(conn, tenant_id, document_id) or {}}

    out = await asyncio.to_thread(ingest)
    logger.info("kb ocr-text edited tenant=%s doc=%s actor=%s status=%s", tenant_id,
                document_id, p.username, out["result"].get("status"))
    return {"document": out["document"], "status": out["result"].get("status")}


@router.post("/kb/documents/{document_id}/ocr-review")
async def review_ocr_document(
    document_id: int, body: OcrReviewBody,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Release or reject text an OCR run produced (spec ``kb-ocr-scanned-pdf`` R-8).

    ``ocr_review`` → ``ready`` (the text becomes retrievable) or ``archived``. This
    is the ONLY door out of ``ocr_review``: ``PATCH`` cannot serve it because the
    decision must land in ``kb_gate_log`` — with no approval queue that journal IS
    the oversight surface (same posture as the derived-FAQ gate). The human is
    accountable for the text, so ``actor`` is the verified principal, never a body
    field.

    Fail-loud rather than silently idempotent: any other status is a 409, so a
    double-click cannot journal a decision twice and an admin can never believe
    they approved something they did not.

    Approving is also WHEN the predecessor is retired (TD-0374): ingest must not,
    because text nobody has verified cannot replace what it supersedes. All three
    grounds run here — explicit ``supersedes_id``, same source record, and the date
    written in the document (TD-0375, which also retracts the derived FAQ/facts of
    whatever leaves service) — so an approval leaves exactly one ``ready`` row per
    ``doc_code``. The grounds come from the document row, never from this request;
    ``superseded_ids`` reports what the decision took out of service, both on the
    response and in the journal, while ``self_superseded`` says the approved document
    was ITSELF the older version (its ``document.status`` is then ``superseded``).

    **The decision is a lifecycle event, so the derived FAQ are reconciled with it**
    (spec ``kb-golden-90`` R-1), in the SAME transaction as the status write and
    through the one shared rule (``faq_lifecycle.sync_for_document``). Both
    directions matter here, which is why the call cannot be skipped for either
    decision: a re-ingested document that landed back on ``ocr_review`` had its FAQ
    retracted by the ingest terminal-status writer, and APPROVING it has to put them
    back — nothing else ever would, because the drift sweep looks for published FAQ
    behind a dead document and never for lifecycle-retracted FAQ behind a live one.
    ``archived`` (and a self-supersede) reconcile the other way. The call sits here
    rather than in ``doc_ingest.resolve_ocr_review`` because that module is exactly
    at its 500-LOC budget (TD-0472) — the same reason ``mark_failed`` is hooked at
    its call sites — and ``faq_lifecycle.STATUS_WRITER_MODULES`` registers THIS
    module so the contract test holds the call in place.

    **Reconciling is not enough for a SCANNED document** (R-18, feedback BU
    2026-10-19). ``sync_for_document`` only retracts and restores FAQ that already
    exist, and for OCR text none ever did: ingest ran ``kb_derive_knowledge`` while
    the document was still ``ocr_review``, which skips by design (never propose from
    text nobody has released). "Restore" therefore had nothing to restore and scanned
    documents stayed at zero FAQ forever. Approving is the moment the text becomes
    derivable, so it also STARTS derivation — in the background
    (``KbDeriveKnowledgeWorkflow``), never inline, because it is one LLM call per
    section; and derive-only, never a re-ingest, because the sections and chunks are
    already there. See :func:`_start_background_derive` for why a queue fault still
    returns 200.
    """
    from services.runtime.knowledge import faq_lifecycle, faq_store
    from services.runtime.knowledge.doc_ingest import (
        OCR_REVIEW_GATE, OcrReviewStateError, ocr_review_gate_note, resolve_ocr_review)

    from .config_flags_extra import kb_faq_autogen_enabled

    tenant_id = tenant_of(p)
    if _is_managed(tenant_id, document_id):
        return await _review_managed(document_id, body, p)
    decision = body.decision.strip()
    try:
        with kbdb.kb_connection() as conn:
            row = resolve_ocr_review(conn, tenant_id, document_id, decision=decision)
            if row is None:
                raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
            # AFTER the supersede passes: ``resolve_ocr_review`` may have retired
            # this very document, so the reconcile must read the FINAL status.
            synced = faq_lifecycle.sync_for_document(
                conn, int(document_id), tenant_id=tenant_id, actor=p.username)
            gate_decision, reason_code = OCR_REVIEW_GATE[decision]
            gate_log_id = faq_store.log_gate(
                conn, tenant_id, subject_kind="document", decision=gate_decision,
                document_id=int(document_id), reason_code=reason_code,
                detail=ocr_review_gate_note(body.note.strip(), row["superseded_ids"]),
                actor=p.username,
            )
            conn.commit()
            document = kbdb.get_document(conn, tenant_id, document_id) or {}
            # R-18: the reconcile above only ever RETRACTS/RESTORES rows that already
            # exist — and for a scanned document none ever did, because ingest skipped
            # derivation while the text sat in ``ocr_review``. So this is the moment
            # derivation has to be (re)started. Decided here, while the connection is
            # open and the approval is already committed; STARTED below, outside this
            # error boundary, so a queue fault can never turn a journaled approval
            # into a 5xx. ``archived`` keeps today's behaviour exactly (retract only).
            derive_pending = (
                decision == "ready"
                and str(document.get("status") or "") == DERIVABLE_STATUS
                and kb_faq_autogen_enabled(tenant_id=tenant_id)
                and not _already_derived(conn, tenant_id, int(document_id))
            )
    except OcrReviewStateError as exc:
        raise HTTPException(409, {
            "error": "DOCUMENT_NOT_IN_OCR_REVIEW", "status": exc.status,
            "detail": str(exc),
        })
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    derive = {"started": False, "reason": "not_applicable"}
    if derive_pending:
        derive = await _start_background_derive(
            tenant_id, int(document_id), actor=p.username)
    logger.info("kb ocr-review tenant=%s doc=%s decision=%s actor=%s superseded=%s "
                "self_superseded=%s faq_retracted=%s faq_restored=%s derive=%s",
                tenant_id, document_id, decision, p.username, row["superseded_ids"],
                row["self_superseded"], synced["retracted"], synced["restored"],
                derive["reason"])
    return {"document": document, "decision": decision, "gate_log_id": gate_log_id,
            "superseded_ids": row["superseded_ids"],
            "self_superseded": row["self_superseded"]}
