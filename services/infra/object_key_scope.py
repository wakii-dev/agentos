"""Tenant scope of a CLIENT-SUPPLIED object key — the ONE check (TD-0198).

Every object the platform writes on a tenant's behalf from a request lives under
``tenants/{tenant_id}/…`` (uploads, team-session samples, recording test-runs, browser
downloads). A key that reaches us from a client (a run-form file input, a test-run
download reference) is a capability the client could forge, so before any byte is read
it must sit under the CALLER's tenant prefix — otherwise tenant A can name
``tenants/B/uploads/…`` and read B's workbook (IDOR).

Fail-closed: a missing tenant, a non-string/empty key, a traversal / empty / dot segment,
or any other prefix is refused. Callers translate :class:`ObjectKeyScopeError` into their
boundary's error (HTTP 403/409 on the API, ``OperationError`` on the worker). Keys the
platform minted itself for a run (``runs/{run_id}/…``, ``edge/…``) never come through here.
"""
from __future__ import annotations

from typing import Any

TENANT_KEY_ROOT = "tenants"
#: The header that tells an MCP server WHICH tenant a call runs for, so it writes the
#: objects it answers with (refs) under ``tenants/{tenant}/mcp/{server}/`` (factory S2b).
#: Set by the platform client hub only — a credential header may never take this name.
TENANT_HEADER = "X-AgentOS-Tenant"
TENANT_ARG = "_agentos_tenant"
#: D-4: the platform run a call belongs to (opaque id, no personal data), sent beside the
#: tenant by the client hub so a system log / the mock attributes calls to ONE run (and a
#: detached hand-off child to its own run). A credential header may never take this name.
RUN_HEADER = "X-AgentOS-Run"


class ObjectKeyScopeError(ValueError):
    """The key is not inside the caller's tenant scope (or the scope is unknown)."""


def _clean_segment(value: Any, what: str) -> str:
    text = str(value or "").strip() if not isinstance(value, bool) else ""
    if not text or "/" in text or "\\" in text or text in {".", ".."} or "\x00" in text:
        raise ObjectKeyScopeError(f"invalid {what} for an object-key scope: {value!r}")
    return text


def tenant_key_prefix(tenant_id: Any, *subpath: Any) -> str:
    """``tenants/{tenant_id}/[sub/…/]`` — the scope a tenant-owned key must start with."""
    parts = [TENANT_KEY_ROOT, _clean_segment(tenant_id, "tenant id")]
    parts.extend(_clean_segment(part, "scope segment") for part in subpath)
    return "/".join(parts) + "/"


def require_tenant_scoped_key(key: Any, tenant_id: Any, *subpath: Any) -> str:
    """Return ``key`` when it lives under the caller's tenant (and optional sub-scope).

    Raises :class:`ObjectKeyScopeError` otherwise — never reads, never guesses."""
    if not tenant_id:
        raise ObjectKeyScopeError("no tenant known for this caller — object key refused")
    prefix = tenant_key_prefix(tenant_id, *subpath)
    if not isinstance(key, str) or not key:
        raise ObjectKeyScopeError("object key must be a non-empty string")
    if "\\" in key or "\x00" in key:
        raise ObjectKeyScopeError(f"object key {key!r} contains a forbidden character")
    segments = key.split("/")
    if any(seg in {"", ".", ".."} for seg in segments):
        raise ObjectKeyScopeError(f"object key {key!r} has an empty or dot segment")
    if not key.startswith(prefix) or len(key) == len(prefix):
        raise ObjectKeyScopeError(f"object key {key!r} is outside the caller's tenant scope")
    return key


def is_tenant_scoped_key(key: Any, tenant_id: Any, *subpath: Any) -> bool:
    try:
        require_tenant_scoped_key(key, tenant_id, *subpath)
    except ObjectKeyScopeError:
        return False
    return True


__all__ = [
    "ObjectKeyScopeError",
    "RUN_HEADER",
    "TENANT_ARG",
    "TENANT_HEADER",
    "TENANT_KEY_ROOT",
    "is_tenant_scoped_key",
    "require_tenant_scoped_key",
    "tenant_key_prefix",
]
