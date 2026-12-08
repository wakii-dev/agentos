"""``write_ref`` operation — content a step holds (text or base64) → an object-store REF.

Spec ams-w7-mail-send T-2 / R-5 (B OQ-1: generic tier). The reverse of ``read_ref``: a
later step that only takes ``minio://<platform bucket>/tenants/<tenant>/…`` refs (the
shared mail flow's ``body_ref`` / ``attachments[]``, any file-taking tool) can be fed
content an earlier step produced inline (a derived text column, a file a read tool
answered as ``{filename, mime_type, base64 | text}``). Harness: **Context** (the next step
gets a ref it can use) · **Security** (name sanitized, size / content-type / zip-bomb
guards of the ingest door, tenant prefix, platform bucket only, no content in logs) ·
**Observability** (metric + audit per object).

Params (all optional)::

    {"name_field": "filename",          # row column holding the file name
     "filename": str,                   # name used when the row has none
     "text_field": "text",              # row column holding text content (UTF-8)
     "base64_field": "base64",          # row column holding base64 content (wins over text)
     "content_type_field": "mime_type", # row column holding the content type
     "content_type": str,               # type used when the row has none
     "max_files": int}                  # ≤ MAX_FILES_CEILING rows

Input (``input_ref``): a records frame, a list of row objects, or one row object.
Output: a table, one row per input row: ``{name, ref, size_bytes, content_type}`` —
the content columns are NOT carried (raw base64 never travels further).

Every boundary fails loud (:class:`OperationError`): a row without content, a bad name,
base64 that does not decode, a decoded size over ``INGEST_MAX_BYTES``, a content type
outside ``ALLOWED_CONTENT_TYPES``, a broken / bomb zip container, no tenant, a store
failure — never an empty or guessed ref. Key layout:
``tenants/<tenant>/refs/<run>/<sha256[:16]>/<name>``.

A trial (``ctx.extra["trial"]``) never touches the object store: it returns the
deterministic ref ``minio://trial/tenants/trial/refs/trial/<sha256[:16]>/<name>``
(the same key layout, tenant ``trial`` — what ``read_ref`` accepts in a trial).
"""
from __future__ import annotations

import hashlib
import logging
import mimetypes
import re
from pathlib import PurePosixPath
from typing import Any

import pandas as pd
from prometheus_client import Counter, Histogram

from .base import OpContext, OperationError, register

logger = logging.getLogger(__name__)

KIND = "write_ref"
AUDIT_EVENT = "object.ref.written"
#: The key area under the tenant prefix (``tenants/<tenant>/refs/…``).
KEY_AREA = "refs"
TRIAL_BUCKET = "trial"
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")

REF_WRITES = Counter("agentos_ref_write_total",
                     "Contents written into the platform object store as a ref", ["outcome"])
REF_WRITE_BYTES = Histogram("agentos_ref_write_bytes", "Size of a content written as a ref",
                            buckets=(1e3, 1e4, 1e5, 1e6, 3e6))


def _fail(message: str) -> OperationError:
    REF_WRITES.labels(outcome="refused").inc()
    return OperationError(f"write_ref: {message}", kind=KIND)


def _rows(data: Any) -> list[dict]:
    if isinstance(data, pd.DataFrame):
        data = data.to_dict("records")
    rows = data if isinstance(data, list) else [data]
    if not rows or not all(isinstance(r, dict) for r in rows):
        raise _fail("đầu vào phải là bảng hoặc danh sách đối tượng (mỗi dòng một tệp)")
    return rows


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def safe_name(raw: Any) -> str:
    """The stored file name: basename only; empty / dot-prefixed / ``..`` ⇒ refuse."""
    if not isinstance(raw, str) or not raw.strip():
        raise _fail("thiếu tên tệp")
    base = PurePosixPath(raw.strip().replace("\\", "/")).name
    if not base or base.startswith(".") or ".." in base:
        raise _fail("tên tệp không hợp lệ (rỗng, bắt đầu bằng '.' hoặc chứa '..')")
    name = _SAFE.sub("-", base).strip("-")[:120]
    if not name or name.startswith("."):
        raise _fail("tên tệp không hợp lệ")
    return name


def _content(row: dict, params: dict) -> bytes:
    from services.runtime.tools.mcp_file_ingest import INGEST_MAX_BYTES, _decode_bounded

    b64 = _text(row.get(params.get("base64_field") or "base64"))
    if b64 is not None:
        try:
            return _decode_bounded(b64, KIND)
        except Exception as exc:  # noqa: BLE001 — the ingest guard's error, as OUR type
            raise _fail(str(exc).removeprefix(f"{KIND}: ")) from exc
    text = row.get(params.get("text_field") or "text")
    if not isinstance(text, str) or not text:
        raise _fail("dòng không có nội dung (base64 hoặc text)")
    body = text.encode("utf-8")
    if len(body) > INGEST_MAX_BYTES:
        raise _fail(f"nội dung vượt giới hạn {INGEST_MAX_BYTES} byte")
    return body


#: Types a workflow may WRITE as a ref: what the hub may ingest, plus ``text/html`` — a body
#: the platform itself renders (a mail body, spec ams-w7-mail-send R-5). The ingest list stays
#: unchanged: a file handed in by an outside system still may not be HTML.
EXTRA_WRITE_TYPES = frozenset({"text/html"})


def _content_type(row: dict, params: dict, name: str) -> str:
    from services.runtime.tools.mcp_file_ingest import ALLOWED_CONTENT_TYPES

    given = (_text(row.get(params.get("content_type_field") or "mime_type"))
             or _text(params.get("content_type")) or mimetypes.guess_type(name)[0] or "")
    ctype = given.split(";", 1)[0].strip().lower()
    if ctype not in ALLOWED_CONTENT_TYPES | EXTRA_WRITE_TYPES:
        raise _fail(f"loại nội dung {ctype or '(không rõ)'!r} không được phép")
    return ctype


def _check_container(body: bytes, ctype: str) -> None:
    from services.runtime.tools.mcp_file_ingest import _ZIP_TYPES, _check_zip

    if ctype in _ZIP_TYPES:
        try:
            _check_zip(body, KIND)
        except Exception as exc:  # noqa: BLE001 — the ingest guard's error, as OUR type
            raise _fail(str(exc).removeprefix(f"{KIND}: ")) from exc


def _tenant(extra: dict) -> str:
    from services.runtime.object_refs import TRIAL_TENANT

    tenant = extra.get("tenant_id") or extra.get("tenant_of") or (
        TRIAL_TENANT if extra.get("trial") else "")
    if not tenant:
        raise _fail("thiếu tenant của lượt chạy — không ghi tệp (fail-closed)")
    return str(tenant)


def _store(tenant: str, run: str, name: str, body: bytes, ctype: str, trial: bool) -> str:
    from services.infra.object_key_scope import tenant_key_prefix

    digest = hashlib.sha256(body).hexdigest()
    key = f"{tenant_key_prefix(tenant, KEY_AREA)}{run}/{digest[:16]}/{name}"
    if trial:
        return f"minio://{TRIAL_BUCKET}/{key}"
    from services.api.config import get_s3_bucket
    from services.infra.s3_client import get_s3_client

    bucket = get_s3_bucket()
    try:
        get_s3_client().put_object(Bucket=bucket, Key=key, Body=body, ContentType=ctype)
    except Exception as exc:  # noqa: BLE001 — fail loud with OUR type (no key in the text)
        REF_WRITES.labels(outcome="error").inc()
        raise OperationError(f"write_ref: không lưu được tệp vào kho đối tượng "
                             f"({type(exc).__name__})", kind=KIND) from exc
    return f"minio://{bucket}/{key}"


def _audit(extra: dict, *, tenant: str, size: int, ctype: str, digest: str) -> None:
    store = extra.get("store")
    if store is not None and hasattr(store, "audit"):
        store.audit(event_type=AUDIT_EVENT, tenant_id=tenant, run_id=extra.get("run_id"),
                    actor="system:write_ref",
                    payload={"size_bytes": size, "content_type": ctype, "sha256": digest})


def write_refs(data: Any, params: dict, extra: dict) -> pd.DataFrame:
    """One ``{name, ref, size_bytes, content_type}`` row per input row. Public for tests."""
    from ._ref_document import MAX_FILES_CEILING, MAX_FILES_DEFAULT

    max_files = params.get("max_files", MAX_FILES_DEFAULT)
    if isinstance(max_files, bool) or not isinstance(max_files, int) or not (
            1 <= max_files <= MAX_FILES_CEILING):
        raise _fail(f"'max_files' phải là số nguyên 1..{MAX_FILES_CEILING}")
    rows = _rows(data)
    if len(rows) > max_files:
        raise _fail(f"{len(rows)} tệp, vượt giới hạn {max_files}")
    trial = bool(extra.get("trial"))
    tenant = _tenant(extra)
    run = _SAFE.sub("-", str(extra.get("run_id") or ("trial" if trial else "unscoped")))[:80]
    out = []
    for row in rows:
        name = safe_name(row.get(params.get("name_field") or "filename")
                         or params.get("filename"))
        body = _content(row, params)
        ctype = _content_type(row, params, name)
        _check_container(body, ctype)
        ref = _store(tenant, run, name, body, ctype, trial)
        if not trial:
            _audit(extra, tenant=tenant, size=len(body), ctype=ctype,
                   digest=hashlib.sha256(body).hexdigest())
        REF_WRITES.labels(outcome="trial" if trial else "stored").inc()
        REF_WRITE_BYTES.observe(len(body))
        out.append({"name": name, "ref": ref, "size_bytes": len(body), "content_type": ctype})
    logger.info("write_ref: %d object(s), %d byte(s)%s", len(out),
                sum(r["size_bytes"] for r in out), " (trial)" if trial else "")
    return pd.DataFrame(out, columns=["name", "ref", "size_bytes", "content_type"])


@register(KIND, accepted_content_kinds=frozenset({"table"}))
async def execute(params: dict, data: Any, ctx: OpContext) -> Any:
    return write_refs(data, params or {}, ctx.extra)


__all__ = ["AUDIT_EVENT", "KEY_AREA", "TRIAL_BUCKET", "execute", "safe_name", "write_refs"]
