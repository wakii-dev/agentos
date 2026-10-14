"""Temporal activity: ingest a KB document from MinIO (spec T-3, R-01; D-5).

Why an activity and not the API request: parsing + chunking + embedding a long
policy document would hold an HTTP request open for minutes. Temporal gives
durability + retry for free (harness component **Orchestration**), and the API
only ever embeds the one-sentence question.

Flow — every step fails loud, nothing degrades to a silently empty document:

1. resolve the tenant (from the activity payload, which the API derived from the
   verified principal — never from user input);
2. **validate the object key belongs to that tenant** (``kb/<tenant>/…``, TD-0198)
   BEFORE any object-store call, so a forged key cannot read another tenant's file;
3. read the original through the shared S3/MinIO gateway
   (``activities._s3`` → ``services.infra.s3_client.get_s3_client``) — no boto3 here;
4. convert to canonical Markdown via document-ingestion Part A
   (``knowledge.source_parse.to_markdown``);
5. ``KnowledgeIngestor.ingest_document`` (sections + chunks + audience +
   applicability + supersede + status flip).
"""
from __future__ import annotations

import asyncio

import logging
from datetime import date, datetime
from typing import Any

from . import register

logger = logging.getLogger(__name__)

KB_INGEST_ACTIVITY = "kb_ingest_document"
DEFAULT_COLLECTION = "policy"


def _as_date(value: Any, field: str) -> date | None:
    """Coerce an ISO date (or ``date``/``datetime``) to ``date``; ``None`` passes."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ValueError(f"{field} phải theo định dạng YYYY-MM-DD, nhận {value!r}") from exc


def _resolve_tenant(ctx: dict | None, payload: dict) -> str:
    tenant = str(payload.get("tenant_id") or "").strip()
    if not tenant:
        tenant = str(((ctx or {}).get("vars") or {}).get("chain") or "").strip()
    if not tenant:
        raise ValueError("kb_ingest_document requires tenant_id (fail-closed)")
    return tenant


def _store_of(ctx: dict | None) -> Any:
    store = (ctx or {}).get("store")
    if store is None:
        raise ValueError("kb_ingest_document requires ctx['store'] (database access)")
    return store


@register(KB_INGEST_ACTIVITY)
async def kb_ingest_document(
    ctx: dict | None = None, *, params: dict | None = None, **fields: Any,
) -> dict:
    """Ingest one KB document identified by its MinIO ``object_key``.

    Accepts both call shapes: the worker's registry convention
    ``kb_ingest_document(ctx, **payload)`` and an explicit
    ``kb_ingest_document(ctx, params={...})`` (the two are merged, explicit kwargs win).

    Payload keys: ``tenant_id`` (required), ``object_key`` (required),
    ``collection_name``, ``filename``, ``title``, ``doc_code``, ``content_type`` /
    ``mime_type``, ``effective_from``, ``effective_to``, ``audience``
    (``[{kind, value}]``), ``scope_ids`` (required, non-empty), ``owner_contact``,
    ``supersedes_id``, ``source_id``, ``external_id``, ``namespace``.

    Returns ``{document_id, status, chunk_count, section_count, section_paths,
    format_id, page_count, superseded_ids, skipped, redacted}``.
    """
    from services.runtime.knowledge.object_keys import validate_kb_object_key

    payload: dict[str, Any] = {**(params or {}), **fields}
    tenant_id = _resolve_tenant(ctx, payload)
    # Tenant-scoped key check BEFORE any object-store call (TD-0198).
    object_key = validate_kb_object_key(payload.get("object_key"), tenant_id)
    # Cheap payload validation before the (slow, billable) object-store round trip:
    # a malformed date must fail fast, not after downloading and parsing a 10 MB PDF.
    effective_from = _as_date(payload.get("effective_from"), "effective_from")
    effective_to = _as_date(payload.get("effective_to"), "effective_to")
    filename = str(payload.get("filename") or object_key.rsplit("/", 1)[-1])
    store = _store_of(ctx)

    job_id = str(payload.get("job_id") or "") or None
    try:
        result, parsed = await _run_ingest(ctx, store, payload, tenant_id, object_key,
                                           filename, effective_from, effective_to)
    except Exception as exc:  # noqa: BLE001 — record the terminal state, then re-raise
        # Only the LAST attempt is terminal. Writing 'failed' on attempt 1 of a
        # retryable fault (MinIO blip, embed OOM) makes the admin screen stop
        # polling and report a failure the workflow is still about to fix.
        if _is_final_attempt() or _is_non_retryable(exc):
            _finish_job(ctx, store, tenant_id, job_id, status="failed",
                        error_code=getattr(exc, "code", None) or type(exc).__name__)
        else:
            logger.warning("kb_ingest_document attempt failed, will retry (job=%s): %s",
                           job_id, exc)
        raise
    _finish_job(ctx, store, tenant_id, job_id,
                status="duplicate" if result.get("status") == "duplicate" else "ready",
                document_id=result.get("document_id"))

    # In-document date + date-based supersede (R-27, T-20). Runs AFTER the document is
    # ready and only for a real new row: a duplicate created nothing to order. Failing
    # here must not fail the ingest — the document is already retrievable; the date is
    # a lifecycle refinement that the next ingest/backfill re-attempts.
    dates: dict[str, Any] = {}
    if not result.get("skipped") and result.get("document_id"):
        dates = _apply_dates_and_supersede(
            ctx, store, tenant_id, int(result["document_id"]))

    # Textual supersede/amend relations (R-6, T-6): lift "thay thế {mã}" / "sửa đổi
    # {mã}" citations into span-verified kb_relation rows between document entities.
    # Best-effort for the same reason as the date block — the document is already
    # retrievable, so a failure here (e.g. entity layer not yet migrated) must not
    # fail the ingest; the scan is idempotent and the next ingest re-attempts.
    relations: dict[str, Any] = {}
    if not result.get("skipped") and result.get("document_id"):
        relations = _apply_doc_relations(
            ctx, store, tenant_id, int(result["document_id"]))

    logger.info(
        "kb_ingest_document tenant=%s key=%s -> document_id=%s status=%s chunks=%s",
        tenant_id, object_key, result.get("document_id"), result.get("status"),
        result.get("chunk_count"),
    )
    return {
        "document_id": result.get("document_id"),
        "status": result.get("status"),
        "chunk_count": result.get("chunk_count", 0),
        "section_count": result.get("section_count", 0),
        "superseded_ids": sorted(set(
            list(result.get("superseded_ids") or [])
            + list(dates.get("superseded_ids") or []))),
        "skipped": bool(result.get("skipped")),
        "redacted": bool(result.get("redacted")),
        "format_id": parsed.format_id,
        "page_count": parsed.page_count,
        "doc_date": dates.get("doc_date"),
        "doc_date_kind": dates.get("doc_date_kind"),
        "self_superseded": bool(dates.get("self_superseded")),
        "date_conflict_ids": dates.get("conflict_ids") or [],
        "doc_relations": relations.get("admitted", 0),
    }


def _apply_dates_and_supersede(ctx: dict | None, store: Any, tenant_id: str,
                               document_id: int) -> dict[str, Any]:
    """Extract the in-document date, store it, then order versions by it (R-27).

    Any document retired by the comparison (a peer, or this one when it turns out to
    be the older version) also loses its derived FAQ/facts: gate condition 5 says
    nothing derived from a document that is not live may be served.
    """
    from services.runtime.knowledge import faq_lifecycle, supersede
    from services.runtime.knowledge.doc_dates import extract_doc_date

    from ._db_uow import activity_connection

    out: dict[str, Any] = {}
    try:
        with activity_connection(ctx or {}, store) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT content FROM kb_document WHERE id = %s",
                            (document_id,))
                row = cur.fetchone()
            # The STORED (redacted) content is the text every span is verified
            # against later, so the date evidence must be extracted from it too.
            doc_date = extract_doc_date(str((row or {}).get("content") or ""))
            if doc_date is not None:
                supersede.store_doc_date(conn, document_id, doc_date)
                out["doc_date"] = doc_date.iso
                out["doc_date_kind"] = doc_date.kind
            result = supersede.apply_date_supersede(conn, tenant_id, document_id)
            out.update({k: result[k] for k in
                        ("superseded_ids", "self_superseded", "conflict_ids")})
            for retired in result["superseded_ids"]:
                faq_lifecycle.retract_for_document(
                    conn, tenant_id, retired, reason="source_changed")
            if result["self_superseded"]:
                faq_lifecycle.retract_for_document(
                    conn, tenant_id, document_id, reason="source_changed")
            conn.commit()
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("kb_ingest_document: date supersede skipped for doc=%s (%s: %s)",
                       document_id, type(exc).__name__, exc)
    return out


def _apply_doc_relations(ctx: dict | None, store: Any, tenant_id: str,
                         document_id: int) -> dict[str, Any]:
    """Create span-verified ``thay_thế``/``sửa_đổi`` relations the document cites
    (spec R-6, T-6). Own transaction; commits on success. Best-effort — any failure
    is logged and swallowed so a relation refinement can never fail an upload whose
    document is already ``ready`` (the scan is idempotent, so the next ingest retries).
    """
    from services.runtime.knowledge import doc_relations

    from ._db_uow import activity_connection

    try:
        with activity_connection(ctx or {}, store) as conn:
            summary = doc_relations.create_doc_relations(conn, tenant_id, int(document_id))
            conn.commit()
            return summary
    except Exception as exc:  # noqa: BLE001 — justified: post-ready refinement, never terminal
        logger.warning("kb_ingest_document: doc-relations skipped for doc=%s (%s: %s)",
                       document_id, type(exc).__name__, exc)
        return {}


def _is_non_retryable(exc: BaseException) -> bool:
    """True when the retry policy will NOT retry ``exc`` (e.g. ``SourceParseError``
    for a scanned PDF) — then THIS attempt is terminal and the job must say so,
    otherwise the admin screen spins on ``processing`` forever (TD-0267)."""
    from services.runtime.kb_ingest_workflow import INGEST_RETRY

    names = set(INGEST_RETRY.non_retryable_error_types or ())
    return any(cls.__name__ in names for cls in type(exc).__mro__)


def _is_final_attempt() -> bool:
    """True when this activity attempt is the last the retry policy allows.

    Outside a Temporal worker (direct call in tests / a local run) there is no
    retry at all, so the single attempt IS final. Inside a worker the server-sent
    policy wins; :data:`INGEST_RETRY` is the fallback when the server did not send
    one (older server versions report ``retry_policy=None``).
    """
    from temporalio import activity

    if not activity.in_activity():
        return True
    info = activity.info()
    policy = getattr(info, "retry_policy", None)
    maximum = getattr(policy, "maximum_attempts", 0) or 0
    if maximum <= 0:
        from services.runtime.kb_ingest_workflow import INGEST_RETRY

        maximum = INGEST_RETRY.maximum_attempts or 0
    # maximum_attempts == 0 means "unlimited" — then no attempt is ever final, so
    # fall back to treating it as final rather than leaving the job in limbo.
    return maximum <= 0 or int(info.attempt) >= int(maximum)


def _finish_job(ctx: dict | None, store: Any, tenant_id: str, job_id: str | None, *,
                status: str, document_id: Any = None, error_code: str | None = None) -> None:
    """Write the job's terminal outcome (no-op for callers that pass no job id)."""
    if not job_id:
        return
    from ._db_uow import activity_connection

    with activity_connection(ctx or {}, store) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE kb_ingest_job SET status = %s, document_id = %s, error_code = %s, "
                "updated_at = NOW() WHERE id = %s AND tenant_id = %s",
                (status, document_id, (error_code or None) and str(error_code)[:64],
                 job_id, tenant_id),
            )
        conn.commit()


async def _run_ingest(ctx, store, payload, tenant_id, object_key, filename,
                      effective_from, effective_to):
    from services.runtime.knowledge import metrics as _m
    from services.runtime.knowledge.ingest import KnowledgeIngestor
    from services.runtime.knowledge.source_parse import to_markdown

    from ._db_uow import activity_connection
    from ._heartbeat import heartbeating
    from ._s3 import download_bytes_from_s3

    with _m.measure_ingest("activity"):
        with _m.measure_ingest("fetch"):
            content = download_bytes_from_s3(object_key)
        with _m.measure_ingest("parse"):
            parsed = to_markdown(
                content, filename,
                str(payload.get("content_type") or payload.get("mime_type") or "") or None,
            )
        ingestor_kwargs = dict(
            collection_name=str(payload.get("collection_name") or DEFAULT_COLLECTION),
            markdown=parsed.markdown,
            title=str(payload.get("title") or filename),
            scope_ids=list(payload.get("scope_ids") or []),
            audience=list(payload.get("audience") or []),
            doc_code=payload.get("doc_code") or None,
            mime_type=str(payload.get("mime_type") or payload.get("content_type") or "")
            or None,
            object_key=object_key,
            effective_from=effective_from,
            effective_to=effective_to,
            owner_contact=payload.get("owner_contact") or None,
            supersedes_id=payload.get("supersedes_id") or None,
            source_id=payload.get("source_id") or None,
            external_id=payload.get("external_id") or None,
            source_uri=str(payload.get("source_uri") or f"s3://{object_key}"),
            metadata={"format": parsed.format_id, "pages": parsed.page_count},
        )
        def _ingest_blocking() -> dict:
            with activity_connection(ctx or {}, store) as conn:
                ingestor = KnowledgeIngestor(
                    conn, tenant_id, namespace=str(payload.get("namespace") or "general"),
                )
                return ingestor.ingest_document(**ingestor_kwargs)

        # Chunk + embed is CPU-bound for minutes on a large workbook. Running it on
        # the worker's event loop froze every other workflow task on the pod
        # ("Workflow task exceeded 10 seconds", 61 s) — run it in a thread.
        # The thread sends nothing to Temporal, so heartbeat around it (TD-0278):
        # without it a pod killed mid-embed stayed invisible until the 30-minute
        # start_to_close_timeout instead of being retried within heartbeat_timeout.
        async with heartbeating("kb_ingest", detail={"object_key": object_key}):
            result = await asyncio.to_thread(_ingest_blocking)
    return result, parsed


__all__ = ["KB_INGEST_ACTIVITY", "kb_ingest_document"]
