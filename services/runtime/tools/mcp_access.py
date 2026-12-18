"""Who may be offered and run an MCP server's tools (spec kb-chat-intent-access R-11).

Harness mapping (rules G0): **Governance** — tool access is DATA
(``mcp_servers.allowed_roles``), never a per-tool ``if`` in code. :func:`tool_allowed` is
THE rule; the run door (``ai/mcp_tool_choice.check_tool_choice``) and the suggestion
door (``intent/context._tool_labels``) both call it, so what chat suggests and what it
may run cannot disagree.

* ``allowed_roles`` NULL or empty ⇒ open (the behaviour before the column existed:
  anyone who may chat in the tenant).
* A non-empty list ⇒ only a principal holding at least one of those roles, or an admin.

The role vocabulary has ONE source, ``services.api.auth.VALID_ROLES`` — imported lazily,
like ``workers.membership_store.validate_member``, so the runtime never imports the API
package at module load.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .mcp_schema_ddl import TABLE_SERVERS

#: Stable refusal code of the admin door (the route maps it to a canonical 422).
ERR_INVALID_ROLE = "invalid_role"
#: Upper bound on one server's list (a real list is a handful of HR roles).
MAX_ROLES = 32


class RoleValidationError(ValueError):
    """``allowed_roles`` carries a role outside ``auth.VALID_ROLES`` (route ⇒ 422)."""

    code = ERR_INVALID_ROLE


def tool_allowed(principal_roles: Iterable[str] | None, is_admin: bool,
                 allowed_roles: Iterable[str] | None) -> bool:
    """THE rule. NULL / empty ``allowed_roles`` ⇒ True; admin ⇒ True; else the
    principal must hold at least one listed role."""
    wanted = {str(r) for r in (allowed_roles or ()) if str(r).strip()}
    if not wanted or is_admin:
        return True
    return bool(wanted & {str(r) for r in (principal_roles or ())})


def principal_may_use(principal: Any, allowed_roles: Iterable[str] | None) -> bool:
    """:func:`tool_allowed` for a ``Principal`` (or any object with ``roles`` /
    ``is_admin``). A missing attribute counts as "no roles, not admin" (fail-closed
    for a restricted server, unchanged for an open one)."""
    return tool_allowed(getattr(principal, "roles", None) or (),
                        bool(getattr(principal, "is_admin", False)), allowed_roles)


def validate_roles(roles: Iterable[str] | None) -> list[str] | None:
    """Normalise an admin-entered list: strip, dedupe, sort. ``None`` / ``[]`` ⇒ ``None``
    (open — stored as NULL so "empty" never reads as "deny all"). A role outside
    ``auth.VALID_ROLES`` raises :class:`RoleValidationError` (a typo would otherwise
    lock everyone but admins out of the server)."""
    if roles is None:
        return None
    from services.api.auth import VALID_ROLES

    clean = sorted({str(r).strip() for r in roles if str(r).strip()})
    if len(clean) > MAX_ROLES:
        raise RoleValidationError(f"tối đa {MAX_ROLES} vai trò cho một máy chủ")
    unknown = [r for r in clean if r not in VALID_ROLES]
    if unknown:
        raise RoleValidationError(f"vai trò không tồn tại trong hệ thống: {', '.join(unknown)}")
    return clean or None


def _roles_of(value: Any) -> tuple[str, ...] | None:
    if not value:
        return None
    return tuple(str(r) for r in value)


def server_roles(conn: Any, tenant_id: str) -> dict[str, tuple[str, ...] | None]:
    """``{server_key: allowed_roles}`` for every server row of the tenant (NULL ⇒ None).
    A server absent from the result has no row, so ``mcp_policy`` refuses it anyway."""
    if conn is None or not tenant_id:
        return {}
    with conn.cursor() as cur:
        cur.execute(f"SELECT server_key, allowed_roles FROM {TABLE_SERVERS} "
                    "WHERE tenant_id = %s", (tenant_id,))
        rows = cur.fetchall()
    out: dict[str, tuple[str, ...] | None] = {}
    for row in rows:
        key, roles = ((row["server_key"], row["allowed_roles"]) if isinstance(row, Mapping)
                      else (row[0], row[1]))
        out[str(key)] = _roles_of(roles)
    return out


def set_allowed_roles(conn: Any, *, tenant_id: str, server_key: str,
                      roles: list[str] | None, actor: str) -> bool:
    """Write one server's ``allowed_roles`` (already validated). Does NOT commit — the
    caller owns the transaction. Returns ``False`` when the tenant has no such server."""
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {TABLE_SERVERS} SET allowed_roles = %s, updated_at = NOW(), "
            "updated_by = %s WHERE tenant_id = %s AND server_key = %s RETURNING server_key",
            (roles, actor, tenant_id, server_key))
        return cur.fetchone() is not None


__all__ = [
    "ERR_INVALID_ROLE", "MAX_ROLES", "RoleValidationError", "principal_may_use",
    "server_roles", "set_allowed_roles", "tool_allowed", "validate_roles",
]
