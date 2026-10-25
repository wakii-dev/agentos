"""Uploads — /uploads, /uploads/preview routes.

Extracted from app.py (P7a, mechanical behavior-preserving move).
"""
from __future__ import annotations

import hashlib
import logging
import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from .auth import Principal, require_permission, tenant_of
from .config import UPLOAD_DIR
from ..runtime.preview import build_upload_preview
from ._intake_sampling import SAMPLE_MAX_FILE_SIZE
from ._source_sample_manifest import public_source_samples
from ._source_sample_storage import (
    SourceSampleStorageError, delete_source_sample_objects, put_source_sample,
)
from ._source_sample_writer import persist_uploaded_sample
from ._upload_read import read_bounded

logger = logging.getLogger("agentos.api.uploads")

router = APIRouter(tags=["uploads"])

#: What a chat attachment may be (spec cowork-sheet-row-enrich H8): a spreadsheet the
#: turn reads rows from. Anything else is refused before a byte is stored.
CHAT_ATTACHMENT_SUFFIXES = frozenset({".xlsx", ".xls", ".csv"})
#: Same bound as ``ChatBody.conversation_id`` — a longer id could never be named by a
#: ``/chat`` turn, so the record would be unreachable.
MAX_CONVERSATION_ID_CHARS = 64


class ObjectStoreWriteError(Exception):
    """Object storage IS configured but the upload write failed — a prod-like run would
    later be unable to read the file, so fail the upload LOUD instead of returning a
    local path that dooms the run (garbage-in guard)."""


def _store_upload_to_object_store(
    *, key_prefix: str, safe_name: str, content: bytes, content_type: str | None
) -> str | None:
    """Store an uploaded file to MinIO/S3 so the RUN (worker pod, a SEPARATE filesystem
    from the API pod) can read it — the upload twin of the browser download-to-MinIO flow.

    Returns the object key on success, or ``None`` when object storage is NOT configured
    (dev without S3 → the local-FS path serves the single-process read). When S3 IS
    configured but the write FAILS, raises :class:`ObjectStoreWriteError` — a prod run must
    never receive a local path it cannot read, so the upload fails loud + actionable rather
    than silently emitting a doomed reference."""
    from .config_infra import get_s3_bucket_if_set
    from ..infra.s3_client import get_s3_client

    bucket = get_s3_bucket_if_set()
    if not bucket:
        return None  # dev / no object storage — local-FS single-process read is fine.
    key = f"{key_prefix}{safe_name}"
    try:
        get_s3_client().put_object(
            Bucket=bucket, Key=key, Body=content,
            ContentType=content_type or "application/octet-stream",
        )
    except Exception as exc:  # configured-but-failed → fail loud (never return a path)
        logger.error("upload object-store write failed (%s → %s): %s", safe_name, key, exc)
        raise ObjectStoreWriteError(str(exc)) from exc
    return key


def _get_store():
    from .app import get_store
    return get_store()


def _bind_team_upload(
    *, session_id: str, input_name: str | None, content_kind: str,
    filename: str, path: str, key: str | None, principal: Principal,
) -> None:
    """Persist an optional upload→team-session binding through the canonical store.

    A bare /uploads call remains byte-for-byte compatible.  Binding is explicit,
    owner/tenant checked, and records durable object identity rather than relying on
    API-pod local state.
    """
    if content_kind not in {"table", "document"}:
        raise HTTPException(400, "content_kind must be table or document")
    from ._teams_helpers import _get_store, _get_tenant_id, _require_session

    tenant_id = _get_tenant_id(principal)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=principal.username)
    bindings = dict(sess.get("upload_bindings") or {})
    binding_name = (input_name or filename).strip()
    bindings[binding_name] = {
        "filename": filename,
        "key": key,
        "path": path,
        "backend": "minio" if key else "local",
        "content_kind": content_kind,
    }
    patch: dict[str, Any] = {"upload_bindings": bindings}
    if content_kind == "document":
        patch.update({
            "uploaded_file_name": filename,
            "uploaded_file_key": key or path,
            "uploaded_file_backend": "minio" if key else "local",
            "uploaded_file_path": None if key else path,
        })
    store.update(session_id, **patch)


def _object_store_unavailable(exc: Exception | str) -> HTTPException:
    return HTTPException(
        502,
        {"error": "OBJECT_STORE_UNAVAILABLE",
         "detail": "Không lưu được tệp lên kho lưu trữ — vui lòng thử tải lại. "
                   f"({exc})"})


async def _upload_chat_attachment(
    file: UploadFile, *, safe_name: str, conversation_id: str, p: Principal,
) -> dict:
    """``conversation_id`` branch (H8): MinIO ONLY + an ownership record.

    No local ``UPLOAD_DIR`` write — the attachment is read by a run (worker pod),
    never by the API pod. Object storage NOT configured is the same 502 as a failed
    write: a chat attachment without a durable object is a doomed reference. The
    record is written only after the object exists, so a 502 leaves no row."""
    from ..runtime import chat_attachments_store

    if Path(safe_name).suffix.lower() not in CHAT_ATTACHMENT_SUFFIXES:
        raise HTTPException(400, {"error": "SAMPLE_UNSUPPORTED_FORMAT"})
    conversation_id = conversation_id.strip()
    if not conversation_id or len(conversation_id) > MAX_CONVERSATION_ID_CHARS:
        raise HTTPException(400, "invalid conversation_id")
    tenant = tenant_of(p)  # fail-closed: no tenant ⇒ 403, nothing stored
    content = await read_bounded(file, SAMPLE_MAX_FILE_SIZE)
    sha256 = hashlib.sha256(content).hexdigest()
    upload_id = f"up_{uuid4().hex[:16]}"
    try:
        key = _store_upload_to_object_store(
            key_prefix=f"tenants/{tenant}/uploads/{upload_id}/", safe_name=safe_name,
            content=content, content_type=file.content_type)
    except ObjectStoreWriteError as exc:
        raise _object_store_unavailable(exc) from exc
    if key is None:
        raise _object_store_unavailable("object storage is not configured")

    def _record() -> str:
        with _get_store()._conn() as conn:  # noqa: SLF001 — the canonical pooled door
            return chat_attachments_store.create(
                conn, tenant_id=tenant, user_sub=p.username,
                conversation_id=conversation_id, object_key=key, filename=safe_name,
                size_bytes=len(content), sha256=sha256)

    attachment_id = await asyncio.to_thread(_record)
    _get_store().audit(actor=p.username, event_type="upload.created",
                       payload={"upload_id": upload_id, "name": safe_name,
                                "size": len(content), "key": key,
                                "attachment_id": attachment_id,
                                "conversation_id": conversation_id})
    return {"upload_id": upload_id, "filename": safe_name, "path": "", "key": key,
            "size": len(content), "attachment_id": attachment_id}


@router.post("/uploads")
async def upload(
    file: UploadFile = File(...),
    session_id: str | None = Form(default=None),
    input_name: str | None = Form(default=None),
    content_kind: str | None = Form(default=None),
    conversation_id: str | None = Form(default=None),
    p: Principal = Depends(require_permission("uploads.create")),
) -> dict:
    name = file.filename
    if not name:
        raise HTTPException(400, "filename is required")
    safe_name = Path(name).name
    if not safe_name or safe_name == ".." or safe_name.startswith("."):
        raise HTTPException(400, "invalid filename")
    # ``isinstance``, not ``is not None``: a caller that invokes this endpoint as a plain
    # function (``routes_v2_setup.v2_upload``) gets the ``Form(...)`` default object here.
    if isinstance(conversation_id, str):
        if session_id:
            raise HTTPException(400, "conversation_id and session_id are exclusive")
        return await _upload_chat_attachment(
            file, safe_name=safe_name, conversation_id=conversation_id, p=p)
    if session_id and content_kind == "document" and input_name:
        if Path(safe_name).suffix.lower() not in {
            ".pdf", ".docx", ".html", ".htm", ".md", ".markdown",
        }:
            raise HTTPException(400, {"error": "SAMPLE_UNSUPPORTED_FORMAT"})
        from ._intake_routes_helpers import _require_intake_session

        tenant_id, store, _sess = _require_intake_session(session_id, p)
        content = await file.read(SAMPLE_MAX_FILE_SIZE + 1)
        if not content or len(content) > SAMPLE_MAX_FILE_SIZE:
            raise HTTPException(413, {"error": "FILE_TOO_LARGE"})
        try:
            artifact = await asyncio.to_thread(
                put_source_sample, tenant_id, session_id, input_name,
                safe_name, content, file.content_type,
            )
        except SourceSampleStorageError as exc:
            raise HTTPException(exc.status_code, {"error": exc.code}) from exc
        binding = {
            "filename": safe_name, "key": artifact["object_key"],
            "path": None, "backend": "minio", "content_kind": "document",
        }
        try:
            spec, obsolete = await asyncio.to_thread(
                persist_uploaded_sample, store, tenant_id, session_id,
                source_name=input_name, slot_id=f"intake:{input_name}",
                file_entry=artifact, projection={"filename": safe_name, "columns": []},
                content_kind="document", upload_binding=binding,
            )
        except BaseException:
            await asyncio.to_thread(
                delete_source_sample_objects, tenant_id, session_id, input_name, [artifact],
            )
            raise
        if obsolete:
            await asyncio.to_thread(
                delete_source_sample_objects, tenant_id, session_id, input_name, obsolete,
            )
        _get_store().audit(
            actor=p.username, event_type="upload.created",
            payload={"name": safe_name, "size": len(content), "session_id": session_id},
        )
        return {
            "upload_id": artifact["sample_id"], "filename": safe_name,
            "path": "", "size": len(content),
            "source_samples": public_source_samples(spec),
            "source_sample_revision": spec["source_sample_revision"],
        }
    # Bounded BEFORE anything is created on disk: an oversize upload is a 413
    # with no empty folder left behind (TD-0721).
    content = await read_bounded(file, SAMPLE_MAX_FILE_SIZE)
    upload_id = f"up_{uuid4().hex[:16]}"
    folder = UPLOAD_DIR / p.username / upload_id
    folder.mkdir(parents=True, exist_ok=True)
    # Local write is kept for the API-pod preview / intake-sampling read path.
    (folder / safe_name).write_bytes(content)

    # Also store to MinIO so the RUN (worker pod, separate FS) can read the file —
    # the FE sends this ``key`` as the run input, and the run-side upload bridge
    # (specs/upload_data.materialize_upload_inputs) reads it back into a DataFrame.
    tenant = tenant_of(p)
    key_prefix = (
        f"tenants/{tenant}/uploads/{upload_id}/" if tenant else f"uploads/{p.username}/{upload_id}/"
    )
    try:
        key = _store_upload_to_object_store(
            key_prefix=key_prefix, safe_name=safe_name, content=content,
            content_type=file.content_type,
        )
    except ObjectStoreWriteError as exc:
        # S3 configured but write failed — do NOT return a local path (a prod run could
        # not read it). Fail loud + actionable so the user retries, no doomed run.
        raise HTTPException(
            502,
            {"error": "OBJECT_STORE_UNAVAILABLE",
             "detail": "Không lưu được tệp lên kho lưu trữ — vui lòng thử tải lại. "
                       f"({exc})"},
        ) from exc

    if session_id:
        _bind_team_upload(
            session_id=session_id,
            input_name=input_name,
            content_kind=content_kind or "table",
            filename=safe_name,
            path=str(folder / safe_name),
            key=key,
            principal=p,
        )

    _get_store().audit(actor=p.username, event_type="upload.created",
                 payload={"upload_id": upload_id, "name": safe_name,
                          "size": len(content), "key": key})
    return {"upload_id": upload_id, "filename": safe_name,
            "path": str(folder / safe_name), "key": key, "size": len(content)}


class UploadPreviewRequest(BaseModel):
    cqt_files: list[str]
    bi_file: str
    column_map: dict[str, Any] | None = None
    row_limit: int = 50


@router.post("/uploads/preview")
async def preview_uploads(req: UploadPreviewRequest,
    p: Principal = Depends(require_permission("uploads.preview"))) -> dict:
    if not req.cqt_files:
        raise HTTPException(400, "cqt_files is required")
    if not req.bi_file:
        raise HTTPException(400, "bi_file is required")
    from ..runtime.workers.router import WorkerRouter, WorkerUnavailableError
    from ..runtime.workers.registry import worker_registry
    if not worker_registry.lookup("ai_mapping_worker"):
        # Registry not yet populated (DB seed/load deferred or failed at boot) —
        # re-run the DB-backed seed-then-load with hardcode fallback (B2 SoT).
        from ..runtime.workers.worker_seed import seed_and_load_registry
        seed_and_load_registry(_get_store(), worker_registry)
    router = WorkerRouter(worker_registry)
    fallback_info: dict | None = None
    try:
        router.select("map.columns", context={"candidate_workers": ["ai_mapping_worker", "heuristic_mapping_worker"]})
        fallback_info = router.last_fallback_info
    except WorkerUnavailableError:
        fallback_info = {"ai_unavailable": True, "fallback_worker_id": "heuristic_mapping_worker", "notification_sent": False}
    try:
        result = build_upload_preview(cqt_files=req.cqt_files, bi_file=req.bi_file,
                                       column_map=req.column_map, row_limit=min(max(req.row_limit, 1), 50))
    except Exception as exc:
        raise HTTPException(400, f"preview failed: {exc}")
    if fallback_info:
        result["ai_unavailable"] = fallback_info.get("ai_unavailable", False)
        result["fallback_worker_id"] = fallback_info.get("fallback_worker_id", "")
        result["notification_sent"] = fallback_info.get("notification_sent", False)
    _get_store().audit(actor=p.username, event_type="upload.previewed",
                 payload={"cqt_count": len(req.cqt_files), "bi_file": req.bi_file})
    return result
