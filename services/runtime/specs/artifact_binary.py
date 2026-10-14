"""Opaque artifact references and the shared recording-download resolver."""
from __future__ import annotations

import mimetypes
from pathlib import PurePosixPath
from typing import Any

from services.runtime.operations.base import OperationError


def is_binary_ref(value: Any) -> bool:
    """Return whether *value* is the canonical JSON-safe opaque-object handle."""
    return (
        isinstance(value, dict)
        and value.get("content_kind") == "binary"
        and (value.get("artifact_id") is None or (
            isinstance(value.get("artifact_id"), int)
            and not isinstance(value.get("artifact_id"), bool)
            and value.get("artifact_id") > 0
        ))
        and isinstance(value.get("uri"), str)
        and bool(value.get("uri"))
        and isinstance(value.get("minio_key"), str)
        and bool(value.get("minio_key"))
        and value.get("uri") == value.get("minio_key")
        and isinstance(value.get("filename"), str)
        and bool(value.get("filename"))
        and isinstance(value.get("content_type"), str)
        and bool(value.get("content_type"))
        and isinstance(value.get("size_bytes"), int)
        and not isinstance(value.get("size_bytes"), bool)
        and value.get("size_bytes") >= 0
    )


def load_download_blob(
    store,
    *,
    minio_key: str | None = None,
    artifact_id: int | None = None,
    filename: str | None = None,
    content_type: str | None = None,
    size_bytes: int | None = None,
) -> dict:
    """Resolve opaque download metadata without reading the object's bytes."""
    from services.api.config import settings
    from .artifact_data import _resolve_key

    key, stored_content_type = _resolve_key(
        store, minio_key=minio_key, artifact_id=artifact_id, filename=filename
    )
    safe_name = PurePosixPath(filename or key).name
    if not safe_name or safe_name in {".", ".."} or safe_name.startswith("."):
        raise OperationError(f"unsafe binary download filename {filename!r}", kind="fetch")

    resolved_size = int(size_bytes) if size_bytes is not None else None
    if artifact_id is not None and store is not None and resolved_size is None:
        row = store.get_artifact(artifact_id)
        if row and row.get("size_bytes") is not None:
            resolved_size = int(row["size_bytes"])
    if resolved_size is None or resolved_size < 0:
        raise OperationError(
            f"binary download {safe_name!r} has no valid size metadata", kind="fetch"
        )
    limit = settings.doc_limit_binary_bytes
    if resolved_size > limit:
        raise OperationError(
            f"binary download {safe_name!r} is {resolved_size} bytes; maximum is {limit} bytes",
            kind="fetch",
        )

    mime = (content_type or stored_content_type or "").split(";", 1)[0].strip()
    if not mime or mime.lower() == "application/octet-stream":
        mime = mimetypes.guess_type(safe_name, strict=True)[0] or "application/octet-stream"
    return {
        "content_kind": "binary",
        "artifact_id": artifact_id,
        "uri": key,
        "minio_key": key,
        "filename": safe_name,
        "content_type": mime,
        "size_bytes": resolved_size,
    }


def resolve_download_data(
    store,
    download: dict,
    *,
    max_rows: int | None = None,
    run_id: str | None = None,
    step_id: str | None = None,
    sheet: str | None = None,
    sheet_pattern: str | None = None,
):
    """Resolve one recording download identically in production and trial.

    ``sheet``/``sheet_pattern`` carry the confirmed workbook sheet selection (spec
    excel-multi-sheet-selection R-6/R-7) down to the tabular reader; they are inert
    for an opaque ``binary`` download, which is never parsed.
    """
    from services.runtime.content_formats import OPAQUE_SHAPES, classify_or_binary
    from .artifact_data import load_download_frame

    filename = str(download.get("filename") or "")
    content_type = download.get("content_type")
    descriptor = classify_or_binary(filename, content_type)
    locator = {
        "minio_key": download.get("minio_key"),
        "artifact_id": download.get("artifact_id"),
        "filename": filename,
    }
    # OPAQUE_SHAPES (binary + slides) have no reader on this lane, so they are
    # served as a blob; load_download_frame is tabular and fails CLOSED otherwise.
    if descriptor.shape in OPAQUE_SHAPES:
        return load_download_blob(
            store,
            **locator,
            content_type=content_type,
            size_bytes=download.get("size_bytes"),
        )
    return load_download_frame(
        store, **locator, max_rows=max_rows, run_id=run_id, step_id=step_id,
        sheet=sheet, sheet_pattern=sheet_pattern,
    )
