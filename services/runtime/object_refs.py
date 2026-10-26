"""Object-store refs handed out by an MCP tool → bytes, through the ONE object-store door.

Factory S2b (spec digital-worker-factory R-8 / mcp-enabler R-2, P1 debt of S2a): an MCP
read tool may answer with a REF to a file it wrote into the platform object store
(``payroll.list_payroll_rows.rows_ref``, ``ssc.get_ticket.attachments[].ref``,
``data-warehouse.export_by_template.file_ref``, ``sharepoint.list_rows.cv_file_refs[]``…)
instead of inlining the rows. The ``read_ref`` operation turns such a ref into a table or a
document; this module is the part that is the same for both: parse + validate the ref and
read its bytes, size-capped, through ``activities._s3.download_bytes_from_s3`` (lazy boto3,
the metered shared client, fail-loud read path). No second S3 client (rules §13.1).

Ref shapes: ``minio://<bucket>/<key>`` or ``s3://<bucket>/<key>``. Fail closed when:

* the scheme is not one of those two, the key is empty / absolute / has an empty, ``.``
  or ``..`` segment, a backslash or a control character (path traversal, rules §6.5);
* the bucket is not the platform bucket (``get_s3_bucket``) — the platform never reads
  an object store it does not own on the word of a tool answer;
* the key is not under the CALLER's tenant prefix ``tenants/<tenant_id>/…`` — the ONE
  tenant key convention (``services.infra.object_key_scope``, TD-0198): a tool answer is a
  capability that could name another tenant's object (IDOR), so it is checked like any
  client-supplied key. An MCP server writes its refs under ``tenants/<tenant>/mcp/<server>/``
  (SDK ``agentos_mcp_sdk.refs``; the platform sends the tenant as ``X-AgentOS-Tenant``).
  No tenant known ⇒ refused.

A trial (``ctx.extra["trial"]``) never touches an object store: its synthetic objects
come from ``ctx.extra["ref_objects"]`` (``{ref: bytes}``), set by the contract-case runner.
Nothing here logs a ref's key or content (a key can carry an employee id): only sizes.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from services.runtime.operation_errors import OperationError

logger = logging.getLogger(__name__)

SCHEMES = ("minio://", "s3://")
#: The tenant a contract-case trial runs as (its synthetic refs live under it).
TRIAL_TENANT = "trial"
_KEY_MAX = 1024
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class RefError(OperationError):
    """A ref that cannot be read (malformed, foreign bucket, missing, too large)."""


def parse_ref(ref: Any, *, kind: str = "read_ref") -> tuple[str, str]:
    """``(bucket, key)`` of a ref string — or :class:`RefError` (fail closed)."""
    if not isinstance(ref, str) or not ref.strip():
        raise RefError("Tham chiếu tệp phải là một chuỗi minio://… hoặc s3://…", kind=kind)
    text = ref.strip()
    scheme = next((s for s in SCHEMES if text.startswith(s)), None)
    if scheme is None:
        raise RefError("Tham chiếu tệp không phải minio://… hoặc s3://…", kind=kind)
    bucket, _, key = text[len(scheme):].partition("/")
    segments = key.split("/")
    if (not bucket or not key or len(key) > _KEY_MAX or "\\" in key or _CONTROL.search(key)
            or any(seg in ("", ".", "..") for seg in segments)):
        raise RefError("Tham chiếu tệp có khoá không hợp lệ (rỗng, tuyệt đối hoặc '..')",
                       kind=kind)
    return bucket, key


def filename_of(ref: str) -> str:
    """The last key segment (a display/format hint only, never a path)."""
    return parse_ref(ref)[1].rsplit("/", 1)[-1]


def require_tenant_ref(ref: Any, tenant_id: Any, *, kind: str = "read_ref") -> tuple[str, str]:
    """``(bucket, key)`` when the ref's key is under ``tenants/<tenant_id>/`` (else refuse)."""
    from services.infra.object_key_scope import ObjectKeyScopeError, require_tenant_scoped_key

    bucket, key = parse_ref(ref, kind=kind)
    try:
        require_tenant_scoped_key(key, tenant_id)
    except ObjectKeyScopeError as exc:
        raise RefError("Tham chiếu tệp nằm ngoài vùng dữ liệu của đơn vị (tenant) đang chạy "
                       "— từ chối đọc", kind=kind) from exc
    return bucket, key


def read_ref_bytes(ref: Any, *, max_bytes: int, extra: dict | None = None,
                   kind: str = "read_ref") -> bytes:
    """The object's bytes, at most ``max_bytes`` — :class:`RefError` otherwise.

    The tenant is the RUN's (``extra["tenant_id"]`` / ``tenant_of``); a trial (no run
    tenant) is the synthetic tenant ``trial``."""
    extra = extra or {}
    tenant = extra.get("tenant_id") or extra.get("tenant_of") or (
        TRIAL_TENANT if extra.get("trial") else "")
    bucket, key = require_tenant_ref(ref, tenant, kind=kind)
    if extra.get("trial"):
        body = (extra.get("ref_objects") or {}).get(ref)
        if not isinstance(body, (bytes, bytearray)) or not body:
            raise RefError("Trial: không có tệp mẫu cho tham chiếu này", kind=kind)
        if len(body) > max_bytes:
            raise RefError(f"Tệp vượt giới hạn {max_bytes} byte", kind=kind)
        return bytes(body)
    from services.api.config import get_s3_bucket

    if bucket != get_s3_bucket():
        raise RefError("Tham chiếu tệp trỏ tới kho đối tượng ngoài nền tảng — từ chối đọc",
                       kind=kind)
    from services.runtime.activities._s3 import ObjectTooLargeError, download_bytes_from_s3

    try:
        body = download_bytes_from_s3(key, max_bytes=max_bytes)
    except ObjectTooLargeError as exc:
        raise RefError(f"Tệp vượt giới hạn {max_bytes} byte", kind=kind) from exc
    except Exception as exc:  # noqa: BLE001 — read path fails loud with OUR type (no key)
        raise RefError(f"Không đọc được tệp từ kho đối tượng ({type(exc).__name__})",
                       kind=kind) from exc
    logger.info("read_ref: read %d bytes from the platform object store", len(body))
    return body


__all__ = ["RefError", "SCHEMES", "TRIAL_TENANT", "filename_of", "parse_ref", "read_ref_bytes",
           "require_tenant_ref"]
