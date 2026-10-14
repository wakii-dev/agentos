"""Bounded, tenant/session/source scoped MinIO storage for source samples."""
from __future__ import annotations

import hashlib
import logging
import random
import time
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from ._intake_sampling import SAMPLE_MAX_FILE_SIZE
from .config_infra import get_s3_bucket_if_set
from services.infra.s3_client import get_s3_client

logger = logging.getLogger("agentops.api.source_samples")


class SourceSampleStorageError(RuntimeError):
    def __init__(self, code: str, status_code: int = 502):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def source_sample_prefix(tenant_id: str, session_id: str, source_name: str) -> str:
    if not all(isinstance(v, str) and v.strip() for v in (tenant_id, session_id, source_name)):
        raise SourceSampleStorageError("SOURCE_SAMPLE_FORBIDDEN", 403)
    source_hash = hashlib.sha256(source_name.encode("utf-8")).hexdigest()
    return (
        f"tenants/{quote(tenant_id, safe='')}/team-sessions/"
        f"{quote(session_id, safe='')}/source-samples/{source_hash}/"
    )


def _bucket() -> str:
    bucket = get_s3_bucket_if_set()
    if not bucket:
        raise SourceSampleStorageError("OBJECT_STORE_UNAVAILABLE")
    return bucket


def put_source_sample(
    tenant_id: str, session_id: str, source_name: str,
    filename: str, content: bytes, content_type: str | None,
) -> dict:
    """Store validated bytes once; return a manifest file entry."""
    if not content or len(content) > SAMPLE_MAX_FILE_SIZE:
        raise SourceSampleStorageError("FILE_TOO_LARGE", 413)
    if (not filename or filename != Path(filename).name or filename.startswith(".")
            or "/" in filename or "\\" in filename):
        raise SourceSampleStorageError("SAMPLE_INVALID_FILENAME", 400)
    sample_id = f"ss_{uuid4().hex}"
    key = f"{source_sample_prefix(tenant_id, session_id, source_name)}{sample_id}"
    try:
        get_s3_client().put_object(
            Bucket=_bucket(), Key=key, Body=content,
            ContentType=content_type or "application/octet-stream",
        )
    except SourceSampleStorageError:
        raise
    except Exception as exc:
        logger.error("source sample object write failed", exc_info=True)
        raise SourceSampleStorageError("OBJECT_STORE_UNAVAILABLE") from exc
    return {
        "sample_id": sample_id,
        "filename": filename,
        "object_key": key,
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
        "content_type": content_type or "application/octet-stream",
        "sheet_used": None,
    }


def get_source_sample_bytes(
    tenant_id: str, session_id: str, source_name: str, file_entry: dict,
) -> bytes:
    """Read at most 64MB and verify locator scope, size and SHA256."""
    key = file_entry.get("object_key") if isinstance(file_entry, dict) else None
    if not isinstance(key, str) or not key.startswith(
        source_sample_prefix(tenant_id, session_id, source_name)
    ):
        raise SourceSampleStorageError("SOURCE_SAMPLE_FORBIDDEN", 403)
    size = file_entry.get("size_bytes")
    digest = file_entry.get("sha256")
    if isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= SAMPLE_MAX_FILE_SIZE:
        raise SourceSampleStorageError("SOURCE_SAMPLE_INVALID", 409)
    if not isinstance(digest, str) or len(digest) != 64:
        raise SourceSampleStorageError("SOURCE_SAMPLE_INVALID", 409)
    try:
        response = get_s3_client().get_object(Bucket=_bucket(), Key=key)
        body = response["Body"]
        try:
            content = body.read(SAMPLE_MAX_FILE_SIZE + 1)
        finally:
            body.close()
    except SourceSampleStorageError:
        raise
    except Exception as exc:
        error_response = getattr(exc, "response", None)
        code = error_response.get("Error", {}).get("Code") if isinstance(error_response, dict) else None
        if code in {"NoSuchKey", "404", "NotFound"}:
            raise SourceSampleStorageError("SOURCE_SAMPLE_NOT_FOUND", 409) from exc
        logger.error("source sample object read failed", exc_info=True)
        raise SourceSampleStorageError("OBJECT_STORE_UNAVAILABLE") from exc
    if len(content) != size or hashlib.sha256(content).hexdigest() != digest:
        raise SourceSampleStorageError("SOURCE_SAMPLE_CHECKSUM_MISMATCH", 409)
    return content


def delete_source_sample_objects(
    tenant_id: str, session_id: str, source_name: str, entries: list[dict],
) -> None:
    """Best-effort cleanup after a committed manifest change."""
    prefix = source_sample_prefix(tenant_id, session_id, source_name)
    for entry in entries:
        key = entry.get("object_key") if isinstance(entry, dict) else None
        if not isinstance(key, str) or not key.startswith(prefix):
            logger.error("source sample cleanup refused out-of-scope locator")
            continue
        for attempt in range(3):
            try:
                get_s3_client().delete_object(Bucket=_bucket(), Key=key)
                break
            except Exception:
                if attempt == 2:
                    logger.error("source sample cleanup failed after retries", exc_info=True)
                else:
                    time.sleep(random.uniform(0, 0.1 * (2 ** attempt)))


__all__ = [
    "SourceSampleStorageError", "put_source_sample", "get_source_sample_bytes",
    "delete_source_sample_objects", "source_sample_prefix",
]
