"""Temporal activities for one KB source sync run (spec T-15/T-16, R-19).

Two activities, because the two halves have different failure shapes:

``kb_sync_source`` (plan + stage)
    Talks to the OUTSIDE system: list the changes, classify them against
    ``kb_sync_state``, download + hash the changed ones, upload the originals to
    MinIO, and apply deletions. Returns the ingest payloads for the workflow to
    dispatch. Retryable as a whole (a flaky QMS), and it heartbeats while the
    network work runs.

``kb_sync_commit`` (per-record state + report)
    Pure database: record ``(document_id, content_hash)`` per external record,
    write the run report, advance the cursor. Runs AFTER the child ingests, so a
    crash in between simply means the next run re-ingests — and the content hash
    plus ``find_duplicate`` make that a no-op.

The actual ingest is NOT here: the workflow starts the EXISTING
:class:`~services.runtime.kb_ingest_workflow.KbIngestWorkflow` per staged record, so
a connector document walks the very same path as an upload (Part A parse →
sections/chunks → audience/applicability → supersede by ``(source_id,
external_id)`` → FAQ derivation). No second ingest path (ADR-0055 §1, A1).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from . import register

logger = logging.getLogger(__name__)

KB_SYNC_ACTIVITY = "kb_sync_source"
KB_SYNC_COMMIT_ACTIVITY = "kb_sync_commit"


def _store_of(ctx: dict | None) -> Any:
    store = (ctx or {}).get("store")
    if store is None:
        raise ValueError("kb_sync requires ctx['store'] (database access)")
    return store


def _tenant_of(payload: dict) -> str:
    tenant = str(payload.get("tenant_id") or "").strip()
    if not tenant:
        raise ValueError("kb_sync requires tenant_id (fail-closed)")
    return tenant


async def _upload(object_key: str, data: bytes) -> None:
    """Off-loop MinIO upload + existence probe (boto3 is blocking).

    Verifying the object landed BEFORE an ingest is dispatched mirrors the upload
    route: dispatching an ingest for an object that is not there would produce a
    ``failed`` document and an error no operator can act on.
    """
    from ._s3 import _s3_object_exists, upload_to_s3

    def _blocking() -> None:
        upload_to_s3(object_key, data)
        if not _s3_object_exists(object_key):
            raise RuntimeError(
                f"Không lưu được bản gốc vào kho đối tượng ({object_key}).")

    await asyncio.to_thread(_blocking)


@register(KB_SYNC_ACTIVITY)
async def kb_sync_source(
    ctx: dict | None = None, *, params: dict | None = None, **fields: Any,
) -> dict:
    """List → classify → stage → archive for ONE source.

    Payload: ``tenant_id`` (required), ``source_id`` (required), ``run_id``
    (required — the row the API opened).

    Returns ``{run_id, source_id, tenant_id, staged: [{external_id, content_hash,
    object_key, payload}], counts, errors, next_cursor, pending_remaining,
    archived_ids}``.
    """
    from services.runtime.knowledge import source_store, sync_runner
    from services.runtime.knowledge.connectors import build_connector

    from ._db_uow import activity_connection
    from ._heartbeat import heartbeating

    payload: dict[str, Any] = {**(params or {}), **fields}
    tenant_id = _tenant_of(payload)
    source_id = int(payload.get("source_id") or 0)
    run_id = int(payload.get("run_id") or 0)
    if not source_id or not run_id:
        raise ValueError("kb_sync_source requires source_id and run_id")
    store = _store_of(ctx)

    with activity_connection(ctx or {}, store) as conn:
        source = source_store.get_source(conn, tenant_id, source_id)
    if source is None:
        raise ValueError(f"Không tìm thấy nguồn {source_id} trong tenant {tenant_id!r}")
    if source.get("status") == "archived":
        raise ValueError(f"Nguồn {source_id} đã lưu trữ — không đồng bộ.")

    report = sync_runner.SyncReport()
    since = source.get("sync_cursor") or None
    vault = _vault()
    connector = build_connector(
        source.get("config") or {}, tenant_id=tenant_id, source_id=source_id,
        vault=vault)

    async with heartbeating("kb_sync", detail={"source_id": source_id}):
        records = await connector.list_changes(since)
        next_cursor = connector.next_cursor()
        staged, archived_ids = await _process(
            ctx, store, connector, records, report,
            tenant_id=tenant_id, source_id=source_id, source=source,
            full_listing=not since)

    logger.info("kb_sync_source tenant=%s source=%s staged=%s counts=%s",
                tenant_id, source_id, len(staged), report.counts)
    # The cursor may only advance when the WHOLE listing was consumed; otherwise
    # the records we deferred would never be listed again.
    return {
        "run_id": run_id, "source_id": source_id, "tenant_id": tenant_id,
        "staged": staged, "counts": report.counts, "errors": report.errors,
        "archived_ids": archived_ids, "pending_remaining": report.pending_remaining,
        "next_cursor": None if report.pending_remaining else next_cursor,
    }


def _vault() -> Any:
    """The shared session vault, or ``None`` when it cannot be opened.

    A source with ``auth.kind='none'`` must still sync on a host where the vault is
    unavailable; the connector raises its own fail-closed error when a secret IS
    required (``ConnectorError(reason='auth')``), so returning ``None`` here never
    silently drops authentication.
    """
    try:
        from services.runtime.session_vault import SessionVault

        return SessionVault()
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        logger.warning("kb_sync: session vault unavailable (%s: %s)",
                       type(exc).__name__, exc)
        return None


async def _process(
    ctx: dict | None, store: Any, connector: Any, records: list, report: Any, *,
    tenant_id: str, source_id: int, source: dict, full_listing: bool,
) -> tuple[list[dict], list[str]]:
    """Classify every listed record, stage the changed ones, archive the gone ones."""
    from services.runtime.knowledge import source_store, sync_runner
    from services.runtime.knowledge.connectors.base import ConnectorError

    from ._db_uow import activity_connection

    listed = {r.external_id for r in records}
    truncated = len(records) >= sync_runner.MAX_LISTED_RECORDS
    staged: list[dict] = []
    archived_ids: list[str] = []
    with activity_connection(ctx or {}, store) as conn:
        live = source_store.live_external_ids(conn, source_id)
        vanished = sync_runner.detect_vanished(
            listed, live, full_listing=full_listing, truncated=truncated)
        # State for everything we are about to decide on — the LISTED records AND
        # the ones that may have vanished (whose state holds the document to
        # archive). Loading only the listed ids silently skipped every deletion.
        state_by_id = source_store.load_state(
            conn, source_id, sorted(listed | set(live)))
        for record in records:
            state = state_by_id.get(record.external_id)
            # A FULL pass verifies by content; an incremental pass trusts the
            # source's change signal (see ``classify``).
            verdict = sync_runner.classify(record, state, trust_signal=not full_listing)
            if verdict == "unchanged":
                report.bump("unchanged")
                continue
            if verdict == "archived":
                if sync_runner.archive_record(conn, tenant_id, source_id,
                                              record.external_id, state,
                                              title=record.title):
                    report.bump("archived")
                    archived_ids.append(record.external_id)
                else:
                    report.bump("unchanged")  # already archived ⇒ idempotent
                continue
            if len(staged) >= sync_runner.MAX_STAGED_PER_RUN:
                report.pending_remaining += 1
                continue
            try:
                item = await sync_runner.stage_record(
                    conn, connector, record, state, tenant_id=tenant_id,
                    source_id=source_id, source=source, upload=_upload)
            except (ConnectorError, ValueError, RuntimeError) as exc:
                source_store.upsert_state(
                    conn, tenant_id, source_id, record.external_id,
                    external_title=record.title, last_error=str(exc))
                report.fail(record.external_id, exc,
                            reason=getattr(exc, "reason", type(exc).__name__))
                continue
            if item is None:
                report.bump("unchanged")
                continue
            item["verdict"] = verdict
            # The record came back after THIS sync tombstoned it ⇒ its document may
            # need un-archiving (an identical re-ingest reports ``duplicate`` and
            # creates nothing, so the old row is what becomes live again).
            item["restore"] = bool(state and state.get("deleted_at"))
            staged.append(item)
        for external_id in vanished:
            if sync_runner.archive_record(conn, tenant_id, source_id, external_id,
                                          state_by_id.get(external_id)):
                report.bump("archived")
                archived_ids.append(external_id)
        conn.commit()
    return staged, archived_ids


@register(KB_SYNC_COMMIT_ACTIVITY)
async def kb_sync_commit(
    ctx: dict | None = None, *, params: dict | None = None, **fields: Any,
) -> dict:
    """Record per-record state, write the run report, advance the cursor.

    Payload: ``tenant_id``, ``source_id``, ``run_id``, ``results``
    (``[{external_id, content_hash, document_id, status, error}]``), ``counts``,
    ``errors``, ``next_cursor``, ``pending_remaining``.
    """
    from services.runtime.knowledge import metrics as _m
    from services.runtime.knowledge import source_store

    from ._db_uow import activity_connection

    payload: dict[str, Any] = {**(params or {}), **fields}
    tenant_id = _tenant_of(payload)
    source_id = int(payload.get("source_id") or 0)
    run_id = int(payload.get("run_id") or 0)
    if not source_id or not run_id:
        raise ValueError("kb_sync_commit requires source_id and run_id")
    store = _store_of(ctx)
    counts = {str(k): int(v) for k, v in (payload.get("counts") or {}).items()}
    errors = list(payload.get("errors") or [])

    with activity_connection(ctx or {}, store) as conn:
        for result in payload.get("results") or []:
            external_id = str(result.get("external_id") or "")
            if not external_id:
                continue
            document_id = result.get("document_id")
            if result.get("status") == "failed" or not document_id:
                source_store.upsert_state(
                    conn, tenant_id, source_id, external_id,
                    last_error=str(result.get("error") or "ingest failed"))
                counts["failed"] = counts.get("failed", 0) + 1
                errors.append({"external_id": external_id, "reason": "ingest",
                               "message": str(result.get("error") or "")[:300]})
                continue
            record = dict(result.get("record") or {})
            source_store.upsert_state(
                conn, tenant_id, source_id, external_id,
                external_version=record.get("external_version"),
                external_updated_at=record.get("updated_at"),
                content_hash=result.get("content_hash"),
                document_id=int(document_id),
                external_title=str(record.get("title") or ""), last_error=None)
            if result.get("restore"):
                # The record came back at the source after THIS sync archived it. An
                # identical re-ingest reports ``duplicate`` and creates nothing, so
                # the archived row is what has to become live again.
                source_store.restore_document(conn, tenant_id, int(document_id))
            source_store.link_sync_run(conn, tenant_id, int(document_id), run_id)
            counts[str(result.get("verdict") or "updated")] = counts.get(
                str(result.get("verdict") or "updated"), 0) + 1
        status = "partial" if counts.get("failed") else "ok"
        source_store.finish_run(
            conn, tenant_id, run_id, status=status, counts={
                **counts, "pending_remaining": int(payload.get("pending_remaining") or 0)},
            errors=errors, next_cursor=payload.get("next_cursor"))
        if status == "ok":
            source_store.set_cursor(conn, tenant_id, source_id,
                                    payload.get("next_cursor"))
        conn.commit()
    for outcome, count in counts.items():
        if outcome in ("new", "updated", "unchanged", "archived", "failed"):
            _m.record_sync_outcome(outcome, int(count))
    _m.record_sync_run(status)
    logger.info("kb_sync_commit tenant=%s source=%s run=%s status=%s counts=%s",
                tenant_id, source_id, run_id, status, counts)
    return {"run_id": run_id, "status": status, "counts": counts,
            "errors": errors[:50]}


__all__ = ["KB_SYNC_ACTIVITY", "KB_SYNC_COMMIT_ACTIVITY", "kb_sync_commit",
           "kb_sync_source"]
