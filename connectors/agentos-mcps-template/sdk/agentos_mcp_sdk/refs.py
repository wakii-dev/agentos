"""Object refs an MCP server answers with — ALWAYS under the calling tenant's prefix.

A tool that writes a file for the platform (a payroll export, a ticket attachment, a CV)
answers with a REF, never the bytes. The platform reads a ref only when its key sits
under the RUN's tenant prefix ``tenants/<tenant>/…`` (agentos ``object_refs`` +
``infra.object_key_scope``, factory S2b — anything else is refused as a cross-tenant
read). This module is the one way a server builds such a key:

    tenants/<tenant>/mcp/<server_key>/<part>/…   →   minio://<bucket>/<that key>

The tenant comes ONLY from the platform's ``X-AgentOS-Tenant`` request header (set by the
agentos client hub for every call) or, through Aegis (which drops it), from the reserved
argument _agentos_tenant the hub sets and server._call moves into that header before
the schema check (mail-worker AD-8). No header, or a header that is not one clean path
segment ⇒ :class:`~.contract.ToolFailure` ``invalid_arguments`` — the server never writes
an object it could not attribute to a tenant.
"""
from __future__ import annotations

from typing import Any

from .contract import ToolFailure

#: Same name as agentos ``services.infra.object_key_scope.TENANT_HEADER`` (lower-case:
#: the SDK hands handlers lower-cased header names).
TENANT_HEADER = "x-agentos-tenant"
TENANT_ARG = "_agentos_tenant"
TENANT_ROOT = "tenants"
MCP_SEGMENT = "mcp"


def _segment(value: Any, what: str) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text or "/" in text or "\\" in text or text in {".", ".."} or "\x00" in text:
        raise ToolFailure("invalid_arguments",
                          f"Thiếu hoặc sai {what} để ghi tệp cho nền tảng.")
    return text


def tenant_of(headers: Any) -> str:
    """The calling tenant from the request headers (fail closed)."""
    return _segment((headers or {}).get(TENANT_HEADER), "đơn vị (tenant)")


def object_key(headers: Any, server_key: str, *parts: str) -> str:
    """``tenants/<tenant>/mcp/<server_key>/<parts…>`` — every part one clean segment."""
    segments = [TENANT_ROOT, tenant_of(headers), MCP_SEGMENT, _segment(server_key, "server")]
    segments += [_segment(p, "tên tệp") for p in parts]
    if len(segments) < 5:
        raise ToolFailure("invalid_arguments", "Thiếu tên tệp để ghi cho nền tảng.")
    return "/".join(segments)


def object_ref(headers: Any, server_key: str, *parts: str, bucket: str) -> str:
    """``minio://<bucket>/<object_key(…)>`` — the ref a tool returns."""
    return f"minio://{_segment(bucket, 'bucket')}/{object_key(headers, server_key, *parts)}"


def render_tenant(value: Any, headers: Any) -> Any:
    """Mock mode: ``{tenant}`` in a catalog fixture ref → the calling tenant (no header ⇒
    unchanged, so the platform's read of that ref fails closed)."""
    try:
        tenant = tenant_of(headers)
    except ToolFailure:  # no / unclean tenant: leave the placeholder (fails closed later)
        return value
    if isinstance(value, str):
        return value.replace("{tenant}", tenant)
    if isinstance(value, list):
        return [render_tenant(v, headers) for v in value]
    if isinstance(value, dict):
        return {k: render_tenant(v, headers) for k, v in value.items()}
    return value


__all__ = ["MCP_SEGMENT", "TENANT_ARG", "TENANT_HEADER", "TENANT_ROOT", "object_key", "object_ref",
           "render_tenant", "tenant_of"]
