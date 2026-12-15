"""Attachment files of one area: names, ids, keys, store write/read, orphans, multipart.

Extracted from ``feedback/attachments.py`` (spec work-intake S0 / AD-1; platform-feedback
R-5, R-8). An :class:`AttachmentArea` is the caller's declaration — key segment, owner
column, id prefix, :class:`~.types.TypePolicy`, typed errors, orphan metric:

* **Name**: base name only (``Path(...).name``); ``''`` / ``..`` / dot-prefixed /
  backslash / control chars / over ``max_file_name`` ⇒ ``errors.invalid``.
* **Key**: server-minted ``tenants/<t>/<area>/<owner_id>/<attachment_id>-<name>``
  (``object_key_scope.tenant_key_prefix``); re-checked with ``require_tenant_scoped_key``
  against the ROW's tenant + owner before every read and before the retention delete.
* **Write**: the ONE upload door ``routes_uploads._store_upload_to_object_store`` (lazy
  import — the API layer imports runtime). Not configured or a failed write ⇒
  ``errors.unavailable`` BEFORE any row exists; objects already written on that call are
  counted as orphans (:meth:`AttachmentArea.record_orphans`).
* **Read**: a short-lived presigned GET that downloads (never renders), or a streamed
  fallback; both through the scoped key check.
* **Multipart** (:meth:`AttachmentArea.read_parts`): bounded BEFORE anything is stored —
  at most ``max_files`` parts, each read by the caller's bounded reader with what is LEFT
  of the byte budget (and at most ``max_file`` when given).
"""
from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable
from urllib.parse import quote
from uuid import uuid4

from services.infra.object_key_scope import (
    ObjectKeyScopeError, require_tenant_scoped_key, tenant_key_prefix,
)

from . import AreaErrors, count
from .types import TypePolicy

logger = logging.getLogger("agentos.runtime.object_attachments")

_MIB = 1024 * 1024
_SEGMENT = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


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


def content_disposition(file_name: str) -> str:
    """``attachment`` with an ASCII fallback + RFC 5987 UTF-8 name (no header injection)."""
    fallback = "".join(ch if ch.isascii() and ch.isalnum() or ch in "._-" else "_"
                       for ch in file_name) or "download"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(file_name)}"


@dataclass(frozen=True)
class AttachmentArea:
    """One caller's attachments. ``area`` = the key segment under ``tenants/<t>/`` (also
    the log label); ``owner_field`` = the row column holding the owner id; ``count`` =
    the counter that owns the area's metrics (one registry cache per metric family)."""

    area: str
    owner_field: str
    id_prefix: str
    types: TypePolicy
    file_type_code: str
    too_large_code: str
    orphan_metric: str
    orphan_metric_doc: str
    max_file_name: int = 200
    errors: AreaErrors = field(default_factory=AreaErrors)
    count: Callable[..., None] = count

    def __post_init__(self) -> None:
        if not _SEGMENT.match(self.area):
            raise ValueError(f"AttachmentArea: bad key segment {self.area!r}")
        if not _IDENT.match(self.owner_field):
            raise ValueError(f"AttachmentArea: bad owner column {self.owner_field!r}")
        if not _SEGMENT.match(self.id_prefix.rstrip("_")) or not self.id_prefix.endswith("_"):
            raise ValueError(f"AttachmentArea: bad id prefix {self.id_prefix!r}")

    # ── validate ─────────────────────────────────────────────────────────────

    def safe_file_name(self, raw: str | None) -> str:
        """Base name only; ``''`` / ``..`` / dot-prefixed / control chars ⇒ invalid."""
        name = Path(str(raw or "")).name.strip()
        if (not name or name == ".." or name.startswith(".") or "\\" in name
                or any(ord(ch) < 32 for ch in name)):
            raise self.errors.invalid(f"tên tệp không hợp lệ: {raw!r}")
        if len(name) > self.max_file_name:
            raise self.errors.invalid(f"tên tệp dài quá {self.max_file_name} ký tự")
        return name

    def classify(self, name: str, declared_type: str | None, content: bytes
                 ) -> tuple[str, str]:
        """``(canonical content type, kind)`` by the area's :class:`TypePolicy`."""
        return self.types.classify(name, declared_type, content,
                                   invalid=self.errors.invalid, code=self.file_type_code)

    def prepare(self, files: Iterable[IncomingFile]) -> list[PreparedFile]:
        """Validate every file (fail on the first bad one) and mint attachment ids."""
        out: list[PreparedFile] = []
        for item in files:
            name = self.safe_file_name(item.name)
            ctype, kind = self.classify(name, item.declared_type, item.content)
            out.append(PreparedFile(
                attachment_id=f"{self.id_prefix}{uuid4().hex[:16]}", file_name=name,
                content_type=ctype, kind=kind, content=item.content,
                sha256=hashlib.sha256(item.content).hexdigest()))
        return out

    async def read_parts(self, parts: Iterable[Any] | None, *,
                         read: Callable[[Any, int], Awaitable[bytes]], max_files: int,
                         max_total: int, max_file: int | None = None) -> list[IncomingFile]:
        """Multipart parts → :class:`IncomingFile`, count / name / size checked first.

        ``read(part, limit)`` is the API's ONE bounded reader (``_upload_read.read_bounded``);
        its 413 (an exception with ``status_code == 413``) becomes ``errors.too_large``:
        ``FILE_TOO_LARGE`` when one file alone is over (its own cap, or the whole budget
        as the first file), the area's ``too_large_code`` when the files together are."""
        kept = [p for p in (parts or []) if p is not None
                and (getattr(p, "filename", None) or getattr(p, "size", None))]
        if len(kept) > max_files:
            raise self.errors.invalid(f"tối đa {max_files} tệp mỗi lần gửi")
        out: list[IncomingFile] = []
        used = 0
        for part in kept:
            name = self.safe_file_name(Path(part.filename or "").name)
            left = max_total - used
            own_cap = max_file is not None and max_file < left
            try:
                content = await read(part, max_file if own_cap else left)
            except Exception as exc:  # noqa: BLE001 — only the reader's 413 is ours
                if getattr(exc, "status_code", None) != 413:
                    raise
                if own_cap:
                    raise self.errors.too_large(
                        f"mỗi tệp tối đa {max_file // _MIB} MB: {name}",
                        code="FILE_TOO_LARGE") from exc
                raise self.errors.too_large(
                    f"tổng dung lượng tệp vượt {max_total // _MIB} MB",
                    code="FILE_TOO_LARGE" if used == 0 else self.too_large_code) from exc
            used += len(content)
            out.append(IncomingFile(name=name, declared_type=getattr(part, "content_type", None),
                                    content=content))
        return out

    # ── keys + store ─────────────────────────────────────────────────────────

    def key_prefix(self, tenant_id: str, owner_id: str) -> str:
        return tenant_key_prefix(tenant_id, self.area, owner_id)

    def record_orphans(self, owner_id: str, keys: dict[str, str], reason: str) -> None:
        """Log + count objects that were stored but will never get a DB row (R-8): a DB
        failure after :meth:`put_all`, an owner closed under a reply, a ``put_all`` that
        failed part-way. The ONE place :attr:`orphan_metric` moves."""
        if not keys:
            return
        logger.error("%s %s: %d orphan object(s) (%s): %s", self.area, owner_id, len(keys),
                     reason, sorted(keys.values()))
        for _ in keys:
            self.count(self.orphan_metric, self.orphan_metric_doc)

    def put_all(self, tenant_id: str, owner_id: str, files: list[PreparedFile]
                ) -> dict[str, str]:
        """Write every file; ``attachment_id → object_key``. Any failure ⇒ unavailable,
        with the objects already written on this call recorded as orphans first."""
        if not files:
            return {}
        from services.api.routes_uploads import (  # lazy: the API layer imports us
            ObjectStoreWriteError, _store_upload_to_object_store,
        )
        prefix = self.key_prefix(tenant_id, owner_id)
        keys: dict[str, str] = {}
        try:
            for item in files:
                key = _store_upload_to_object_store(
                    key_prefix=prefix, safe_name=f"{item.attachment_id}-{item.file_name}",
                    content=item.content, content_type=item.content_type)
                if key is None:
                    raise self.errors.unavailable("kho lưu trữ tệp chưa được cấu hình")
                keys[item.attachment_id] = key
        except ObjectStoreWriteError as exc:
            self._partial(owner_id, keys, len(files))
            raise self.errors.unavailable(
                "không lưu được tệp lên kho lưu trữ — vui lòng thử lại") from exc
        except Exception:  # noqa: BLE001 — count what was left behind, then re-raise as is
            self._partial(owner_id, keys, len(files))
            raise
        return keys

    def _partial(self, owner_id: str, keys: dict[str, str], total: int) -> None:
        self.record_orphans(owner_id, keys,
                            f"object store failed on file {len(keys) + 1} of {total}")

    def scoped_key(self, row: dict) -> str:
        """The row's object key, re-checked against the ROW's tenant + owner prefix;
        out of scope ⇒ :class:`ObjectKeyScopeError`. THE key check of every reader and
        of the retention sweep."""
        return require_tenant_scoped_key(
            row["object_key"], row["tenant_id"], self.area, row[self.owner_field])

    def _scoped(self, row: dict) -> str:
        try:
            return self.scoped_key(row)
        except ObjectKeyScopeError as exc:
            logger.error("%s attachment %s has an out-of-scope key", self.area,
                         row["attachment_id"])
            raise self.errors.not_found("không tìm thấy tệp đính kèm") from exc

    def bucket(self) -> str:
        from services.api.config_infra import get_s3_bucket_if_set
        bucket = get_s3_bucket_if_set()
        if not bucket:
            raise self.errors.unavailable("kho lưu trữ tệp chưa được cấu hình")
        return bucket

    def presigned_url(self, row: dict, expires_in: int = 300) -> str:
        """A short-lived GET URL that downloads (never renders) the stored object."""
        from services.infra.s3_client import get_s3_presign_client
        return get_s3_presign_client().generate_presigned_url(
            "get_object", ExpiresIn=expires_in,
            Params={"Bucket": self.bucket(), "Key": self._scoped(row),
                    "ResponseContentType": row["content_type"],
                    "ResponseContentDisposition": content_disposition(row["file_name"])})

    def read_object(self, row: dict) -> bytes:
        """Stream fallback when presigning is unavailable."""
        from services.infra.s3_client import get_s3_client
        try:
            obj = get_s3_client().get_object(Bucket=self.bucket(), Key=self._scoped(row))
            return obj["Body"].read()
        except (self.errors.not_found, self.errors.unavailable):
            raise
        except Exception as exc:  # noqa: BLE001 — any S3 failure is the same 502
            logger.error("%s attachment read failed (%s): %s", self.area,
                         row["attachment_id"], exc)
            raise self.errors.unavailable("không đọc được tệp từ kho lưu trữ") from exc


__all__ = ["AttachmentArea", "IncomingFile", "PreparedFile", "content_disposition"]
