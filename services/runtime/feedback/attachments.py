"""Feedback files: type check, object keys, MinIO write/read (spec platform-feedback R-5, R-8).

* **Type** (AD-10): extension ∈ :data:`~services.runtime.feedback.ALLOWED_TYPES`,
  the declared content type agrees with it (or is the browser's generic
  ``application/octet-stream`` / empty), and the BYTES agree too — magic bytes for
  images/video, strict UTF-8 for text. The stored ``content_type`` is the
  canonical one derived here, never the client's string.
* **Key**: server-minted ``tenants/<t>/feedback/<feedback_id>/<attachment_id>-<name>``
  (``object_key_scope.tenant_key_prefix``); re-checked with
  ``require_tenant_scoped_key`` against the ROW's tenant before any read.
* **Write**: the ONE upload door ``routes_uploads._store_upload_to_object_store``
  (lazy import — the API module imports this package). Not configured or a failed
  write ⇒ :class:`FeedbackStorageUnavailable` (502) BEFORE any row exists; objects
  already written on that call are counted as orphans (:func:`record_orphans`).
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from services.infra.object_key_scope import (
    ObjectKeyScopeError, require_tenant_scoped_key, tenant_key_prefix,
)

from . import (
    ALLOWED_TYPES, MAX_FILE_NAME, FeedbackNotFound, FeedbackStorageUnavailable,
    FeedbackValidationError, count,
)

logger = logging.getLogger("agentos.runtime.feedback.attachments")

FILE_TYPE = "FEEDBACK_FILE_TYPE"
_GENERIC_TYPES = frozenset({"", "application/octet-stream"})
_EXT_TO_TYPE = {ext: ctype for ctype, exts in ALLOWED_TYPES.items() for ext in exts}


@dataclass(frozen=True)
class IncomingFile:
    """One uploaded part as read by the route (name already ``Path(...).name``)."""

    name: str
    declared_type: str | None
    content: bytes


@dataclass(frozen=True)
class PreparedFile:
    """A validated file ready to store."""

    attachment_id: str
    file_name: str
    content_type: str
    kind: str
    content: bytes
    sha256: str

    @property
    def size(self) -> int:
        return len(self.content)


def safe_file_name(raw: str | None) -> str:
    """Base name only; ``''`` / ``..`` / dot-prefixed / control chars ⇒ 422."""
    name = Path(str(raw or "")).name.strip()
    if (not name or name == ".." or name.startswith(".") or "\\" in name
            or any(ord(ch) < 32 for ch in name)):
        raise FeedbackValidationError(f"tên tệp không hợp lệ: {raw!r}")
    if len(name) > MAX_FILE_NAME:
        raise FeedbackValidationError(f"tên tệp dài quá {MAX_FILE_NAME} ký tự")
    return name


def _magic_ok(ctype: str, data: bytes) -> bool:
    if ctype == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ctype == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if ctype == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if ctype == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if ctype == "video/webm":
        return data.startswith(b"\x1a\x45\xdf\xa3")
    if ctype == "video/mp4":
        return data[4:8] == b"ftyp"
    try:  # text/plain, application/json
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return b"\x00" not in data


def classify(name: str, declared_type: str | None, content: bytes) -> tuple[str, str]:
    """``(canonical content_type, kind)`` or :class:`FeedbackValidationError`.

    ``kind`` follows the type (no extra form field exists): image ⇒ ``screenshot``,
    video ⇒ ``recording``, text/JSON ⇒ ``file``.
    """
    ctype = _EXT_TO_TYPE.get(Path(name).suffix.lower())
    if ctype is None:
        raise FeedbackValidationError(f"loại tệp không được nhận: {name}", code=FILE_TYPE)
    declared = (declared_type or "").split(";", 1)[0].strip().lower()
    textual = ctype.startswith("text/") and declared.startswith("text/")
    if declared not in _GENERIC_TYPES and declared != ctype and not textual:
        raise FeedbackValidationError(
            f"loại tệp {declared!r} không khớp đuôi tệp {name}", code=FILE_TYPE)
    if not content:
        raise FeedbackValidationError(f"tệp rỗng: {name}")
    if not _magic_ok(ctype, content):
        raise FeedbackValidationError(
            f"nội dung tệp không khớp loại {ctype}: {name}", code=FILE_TYPE)
    kind = ("screenshot" if ctype.startswith("image/")
            else "recording" if ctype.startswith("video/") else "file")
    return ctype, kind


def prepare(files: list[IncomingFile]) -> list[PreparedFile]:
    """Validate every file (fail on the first bad one) and mint attachment ids."""
    out: list[PreparedFile] = []
    for item in files:
        name = safe_file_name(item.name)
        ctype, kind = classify(name, item.declared_type, item.content)
        out.append(PreparedFile(
            attachment_id=f"fba_{uuid4().hex[:16]}", file_name=name, content_type=ctype,
            kind=kind, content=item.content,
            sha256=hashlib.sha256(item.content).hexdigest()))
    return out


def key_prefix(tenant_id: str, feedback_id: str) -> str:
    return tenant_key_prefix(tenant_id, "feedback", feedback_id)


def record_orphans(feedback_id: str, keys: dict[str, str], reason: str) -> None:
    """Log + count objects that were stored but will never get a DB row (R-8).

    The ONE place ``agentos_feedback_orphan_objects_total`` moves: a DB failure
    after ``put_all``, a report closed under a reply, and a ``put_all`` that failed
    part-way all name the keys left behind under the report's prefix."""
    if not keys:
        return
    logger.error("feedback %s: %d orphan object(s) (%s): %s", feedback_id, len(keys),
                 reason, sorted(keys.values()))
    for _ in keys:
        count("agentos_feedback_orphan_objects_total",
              "Feedback objects stored without a DB row")


def put_all(tenant_id: str, feedback_id: str, files: list[PreparedFile]) -> dict[str, str]:
    """Write every file; ``attachment_id → object_key``. Any failure ⇒ 502 error,
    with the objects already written on this call recorded as orphans first."""
    if not files:
        return {}
    from services.api.routes_uploads import (  # lazy: the API layer imports us
        ObjectStoreWriteError, _store_upload_to_object_store,
    )
    prefix = key_prefix(tenant_id, feedback_id)
    keys: dict[str, str] = {}
    try:
        for item in files:
            key = _store_upload_to_object_store(
                key_prefix=prefix, safe_name=f"{item.attachment_id}-{item.file_name}",
                content=item.content, content_type=item.content_type)
            if key is None:
                raise FeedbackStorageUnavailable("kho lưu trữ tệp chưa được cấu hình")
            keys[item.attachment_id] = key
    except ObjectStoreWriteError as exc:
        _partial(feedback_id, keys, len(files))
        raise FeedbackStorageUnavailable(
            "không lưu được tệp lên kho lưu trữ — vui lòng thử lại") from exc
    except Exception:  # noqa: BLE001 — count what was left behind, then re-raise as is
        _partial(feedback_id, keys, len(files))
        raise
    return keys


def _partial(feedback_id: str, keys: dict[str, str], total: int) -> None:
    record_orphans(feedback_id, keys,
                   f"object store failed on file {len(keys) + 1} of {total}")


def scoped_key(row: dict) -> str:
    """The row's object key, re-checked against the ROW's tenant + report prefix
    (``require_tenant_scoped_key``); out of scope ⇒ :class:`ObjectKeyScopeError`.
    THE key check of every reader and of the retention sweep (R-16)."""
    return require_tenant_scoped_key(
        row["object_key"], row["tenant_id"], "feedback", row["feedback_id"])


def _scoped(row: dict) -> str:
    try:
        return scoped_key(row)
    except ObjectKeyScopeError as exc:
        logger.error("feedback attachment %s has an out-of-scope key", row["attachment_id"])
        raise FeedbackNotFound("không tìm thấy tệp đính kèm") from exc


def content_disposition(file_name: str) -> str:
    """``attachment`` with an ASCII fallback + RFC 5987 UTF-8 name (no header injection)."""
    fallback = "".join(ch if ch.isascii() and ch.isalnum() or ch in "._-" else "_"
                       for ch in file_name) or "download"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(file_name)}"


def _bucket() -> str:
    from services.api.config_infra import get_s3_bucket_if_set
    bucket = get_s3_bucket_if_set()
    if not bucket:
        raise FeedbackStorageUnavailable("kho lưu trữ tệp chưa được cấu hình")
    return bucket


def presigned_url(row: dict, expires_in: int = 300) -> str:
    """A short-lived GET URL that downloads (never renders) the stored object."""
    from services.infra.s3_client import get_s3_presign_client
    return get_s3_presign_client().generate_presigned_url(
        "get_object", ExpiresIn=expires_in,
        Params={"Bucket": _bucket(), "Key": _scoped(row),
                "ResponseContentType": row["content_type"],
                "ResponseContentDisposition": content_disposition(row["file_name"])})


def read_object(row: dict) -> bytes:
    """Stream fallback when presigning is unavailable."""
    from services.infra.s3_client import get_s3_client
    try:
        obj = get_s3_client().get_object(Bucket=_bucket(), Key=_scoped(row))
        return obj["Body"].read()
    except (FeedbackNotFound, FeedbackStorageUnavailable):
        raise
    except Exception as exc:  # noqa: BLE001 — any S3 failure is the same 502
        logger.error("feedback attachment read failed (%s): %s", row["attachment_id"], exc)
        raise FeedbackStorageUnavailable("không đọc được tệp từ kho lưu trữ") from exc


__all__ = [
    "IncomingFile", "PreparedFile", "classify", "content_disposition", "key_prefix",
    "prepare", "presigned_url", "put_all", "read_object", "record_orphans",
    "safe_file_name", "scoped_key",
]
