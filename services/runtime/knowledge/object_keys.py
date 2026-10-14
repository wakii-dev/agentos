"""Tenant-scoped MinIO object keys for KB originals (spec T-3; TD-0198).

TD-0198 was "object key not validated against the tenant": a caller-supplied key
let one tenant read another tenant's object. The KB upload path must not repeat
it, so key construction AND key validation live here, in one module both the API
upload route and the ingest activity use.

Layout: ``kb/<tenant_id>/<document_uid>/<filename>``

* ``tenant_id`` is taken from the authenticated principal, never from input.
* the filename is reduced to its basename and sanitised (no traversal, no
  dot-prefix, no separators, bounded length).
* validation is **prefix-exact**: a key that does not start with
  ``kb/<tenant_id>/`` is rejected — a prefix *match* (``kb/t1x/``) can never pass
  because the segment is compared whole.
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath

KB_PREFIX = "kb"
MAX_SEGMENT_LEN = 180
MAX_KEY_LEN = 900
_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class ObjectKeyError(ValueError):
    """An object key is malformed or does not belong to the tenant (fail-closed)."""


def safe_filename(filename: str, *, fallback: str = "document") -> str:
    """Basename of ``filename``, sanitised to a flat, traversal-free segment."""
    name = PurePosixPath((filename or "").replace("\\", "/")).name
    name = _SAFE_RE.sub("_", _CONTROL_RE.sub("", name)).strip("._")
    if not name or name in (".", ".."):
        name = fallback
    if len(name) > MAX_SEGMENT_LEN:
        stem, dot, ext = name.rpartition(".")
        keep = MAX_SEGMENT_LEN - (len(ext) + 1) if dot else MAX_SEGMENT_LEN
        name = f"{stem[:max(1, keep)]}{dot}{ext}" if dot else name[:MAX_SEGMENT_LEN]
    return name


def has_control_chars(text: str) -> bool:
    """True when ``text`` carries a control character (never valid in a name)."""
    return bool(_CONTROL_RE.search(text or ""))


def _check_segment(segment: str, *, key: str) -> None:
    if not segment or segment in (".", "..") or segment.startswith("."):
        raise ObjectKeyError(f"Đường dẫn tệp không hợp lệ: {key!r}")
    if _CONTROL_RE.search(segment) or "\\" in segment:
        raise ObjectKeyError(f"Đường dẫn tệp không hợp lệ: {key!r}")


def kb_object_key(tenant_id: str, document_uid: str, filename: str) -> str:
    """Build the canonical ``kb/<tenant>/<uid>/<file>`` key for an original."""
    if not tenant_id:
        raise ObjectKeyError("Thiếu tenant khi tạo khoá đối tượng (fail-closed).")
    # Round-trip guarantee: construction must produce a key that
    # ``validate_kb_object_key`` accepts for the SAME raw tenant_id, so a tenant id
    # that would be rewritten by sanitisation is refused here instead of silently
    # yielding a key that later fails validation.
    if safe_filename(tenant_id, fallback="") != tenant_id:
        raise ObjectKeyError(f"Tenant không hợp lệ cho khoá đối tượng: {tenant_id!r}")
    uid = safe_filename(document_uid, fallback="")
    if not uid:
        raise ObjectKeyError("Mã tài liệu không hợp lệ.")
    return f"{KB_PREFIX}/{tenant_id}/{uid}/{safe_filename(filename)}"


def validate_kb_object_key(object_key: str, tenant_id: str) -> str:
    """Return ``object_key`` when it provably belongs to ``tenant_id``, else raise.

    Rejects: empty keys, keys outside the ``kb/`` namespace, keys whose tenant
    segment differs from ``tenant_id``, absolute keys, backslashes, traversal
    (``..``), dot-prefixed segments, control characters and over-long keys.
    """
    if not tenant_id:
        raise ObjectKeyError("Thiếu tenant khi kiểm tra khoá đối tượng (fail-closed).")
    key = (object_key or "").strip()
    if not key:
        raise ObjectKeyError("Thiếu khoá đối tượng của tệp gốc.")
    if len(key) > MAX_KEY_LEN:
        raise ObjectKeyError(f"Khoá đối tượng quá dài ({len(key)} ký tự).")
    if key.startswith("/") or "\\" in key or _CONTROL_RE.search(key):
        raise ObjectKeyError(f"Khoá đối tượng không hợp lệ: {key!r}")
    parts = key.split("/")
    if len(parts) < 3 or parts[0] != KB_PREFIX:
        raise ObjectKeyError(
            f"Khoá đối tượng phải nằm trong {KB_PREFIX}/<tenant>/…: {key!r}"
        )
    for segment in parts:
        _check_segment(segment, key=key)
    if parts[1] != tenant_id:
        raise ObjectKeyError(
            f"Khoá đối tượng {key!r} không thuộc tenant {tenant_id!r} — từ chối."
        )
    return key


__all__ = [
    "KB_PREFIX", "ObjectKeyError", "has_control_chars", "kb_object_key", "safe_filename",
    "validate_kb_object_key",
]
