"""Personal PAT across tenants — one registration, one row per ticked tenant.

Spec ``cross-tenant-person-pat`` (R-1..R-3). Harness component (rules.md §0):
**Security** (each tenant's row and vault entry stay in THAT tenant — a run still reads
only its own tenant, ``mcp_person_pat.person_credential`` is unchanged) + **Governance**
(the person picks the tenants freely, decision D-2; every row leaves an audit event that
names the home tenant as ``acting_tenant``).

A registration that ticks several tenants writes one ordinary credential per tenant
through :func:`mcp_credentials.register_credential` — the ONE writer — tied by
``group_id``. Rotate / revoke act on the whole group (R-2); revoking one member alone is
the caller's ``only`` choice. Every tenant is checked BEFORE the first write, so a bad
tenant refuses the whole batch with nothing stored.

Spec ``cross-tenant-staff`` (ADR-0106) supersedes D-2 and R-8: a ticked tenant is no longer
proof of working there — :func:`works_in_tenant` reads the lead grants
(``workers.cross_tenant_staff``), existing groups were converted by
``workers.cross_tenant_staff_backfill``, and ``POST /mcp/credentials`` refuses ``tenants``
(R-13). Rotate / revoke of an existing group still work through this module.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Iterable
from uuid import uuid4

from .mcp_credentials import (
    CredentialRefused,
    register_credential,
    revoke_credential,
    rotate_credential,
)
from .mcp_credentials_ddl import TABLE_CREDENTIALS

GROUP_PREFIX = "mcpg_"


def active_tenants(conn) -> list[str]:
    """Every tenant a person may tick (spec OQ-1: all active tenants), by slug."""
    with conn.cursor() as cur:
        cur.execute("SELECT slug FROM tenants WHERE status = 'active' ORDER BY slug")
        return [str(r["slug"]) for r in cur.fetchall()]


def ordered_tenants(home: str, picked: Iterable[str]) -> list[str]:
    """Home first (always included), then the picked ones once each, in the given order."""
    out = [home]
    for t in picked:
        t = str(t or "").strip()
        if t and t not in out:
            out.append(t)
    return out


def check_tenants(conn, *, tenants: list[str], server_key: str) -> None:
    """Refuse (nothing written yet) when a tenant is unknown / inactive, or does not take
    a PAT for ``server_key`` there. The message names the tenant."""
    from .mcp_credentials_resolve import credential_headers, pat_server_keys

    known = set(active_tenants(conn))
    for tenant in tenants:
        if tenant not in known:
            raise CredentialRefused("unknown_tenant",
                                    f"Đơn vị {tenant!r} không tồn tại hoặc đã ngừng.")
        if server_key not in pat_server_keys(conn, tenant):
            raise CredentialRefused(
                "server_not_owner_secret",
                f"Đơn vị {tenant!r} chưa dùng hệ thống {server_key!r} theo mã cá nhân.")
        credential_headers(conn, tenant_id=tenant, server_key=server_key)  # fail early


def register_group(
    conn, vault: Any, *, home_tenant: str, tenants: list[str], owner_sub: str,
    server_key: str, secret: str, expires_at: datetime,
    consent_of: Callable[[str], str], label: str = "",
) -> list[dict[str, Any]]:
    """One credential per tenant of ``tenants`` (home first), sharing a fresh group id.

    ``consent_of(tenant)`` returns the consent version accepted IN that tenant (the route
    checks it per tenant: the auto-comment opt-in is offered only where a usage needs it).
    All tenants and consents are checked before the first write; a later failure revokes
    the rows already written, so the group is never half-registered."""
    order = ordered_tenants(home_tenant, tenants)
    check_tenants(conn, tenants=order, server_key=server_key)
    consents = {t: consent_of(t) for t in order}
    group_id = f"{GROUP_PREFIX}{uuid4().hex[:16]}"
    rows: list[dict[str, Any]] = []
    try:
        for tenant in order:
            rows.append(register_credential(
                conn, vault, tenant_id=tenant, owner_sub=owner_sub, server_key=server_key,
                secret=secret, expires_at=expires_at, label=label,
                consent_text_version=consents[tenant], actor=owner_sub,
                acting_tenant=home_tenant if tenant != home_tenant else None,
                group_id=group_id))
    except Exception:
        conn.rollback()
        for row in rows:
            revoke_credential(conn, vault, tenant_id=row["tenant_id"], credential_id=row["id"],
                              actor=owner_sub)
        raise
    return rows


def group_members(conn, *, tenant_id: str, credential_id: str) -> list[dict[str, Any]]:
    """``[{tenant_id, id, status}]`` of the credential's group, not yet revoked — the
    credential alone when it has no group (an ordinary row)."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT group_id FROM {TABLE_CREDENTIALS} WHERE tenant_id = %s "
                    "AND id = %s", (tenant_id, credential_id))
        row = cur.fetchone()
        if row is None:
            raise CredentialRefused("unknown_credential", "Không có kết nối này.")
        if not row["group_id"]:
            return [{"tenant_id": tenant_id, "id": credential_id}]
        cur.execute(f"SELECT tenant_id, id FROM {TABLE_CREDENTIALS} WHERE group_id = %s "
                    "AND status <> 'revoked' ORDER BY tenant_id", (row["group_id"],))
        return [dict(r) for r in cur.fetchall()]


def group_tenants(conn, *, group_ids: Iterable[str]) -> dict[str, list[str]]:
    """``{group_id: [tenant, ...]}`` of the live members, for the list view."""
    ids = [g for g in dict.fromkeys(group_ids) if g]
    if not ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(f"SELECT group_id, tenant_id FROM {TABLE_CREDENTIALS} "
                    "WHERE group_id = ANY(%s) AND status <> 'revoked' "
                    "ORDER BY tenant_id", (ids,))
        out: dict[str, list[str]] = {}
        for r in cur.fetchall():
            out.setdefault(r["group_id"], []).append(r["tenant_id"])
    return out


def work_tenants(conn, *, sub: str) -> list[str]:
    """Tenants ``sub`` may work in besides home: a LIVE lead grant (spec cross-tenant-staff
    R-9, ``workers.cross_tenant_staff``) — a self-ticked group PAT no longer counts. The
    home tenant is NOT implied here — callers add it."""
    from ..workers.cross_tenant_staff import target_tenants

    return target_tenants(conn, person_sub=sub)


def works_in_tenant(conn, *, sub: str, tenant_id: str) -> bool:
    """Whether ``sub`` holds a live grant for ``tenant_id`` (R-9) — the ONE reading the
    approval assignment and the approval list / decide gate share."""
    from ..workers.cross_tenant_staff import access

    return bool(tenant_id) and access(conn, person_sub=sub, target_tenant=tenant_id).active


def rotate_group(conn, vault: Any, *, tenant_id: str, credential_id: str, secret: str,
                 expires_at: datetime, actor: str, home_tenant: str,
                 acting_tenant: str | None = None) -> dict[str, Any]:
    """Replace the value in every member (R-2); returns the requested row's metadata."""
    result: dict[str, Any] = {}
    for m in group_members(conn, tenant_id=tenant_id, credential_id=credential_id):
        row = rotate_credential(
            conn, vault, tenant_id=m["tenant_id"], credential_id=m["id"], secret=secret,
            expires_at=expires_at, actor=actor,
            acting_tenant=acting_tenant if m["id"] == credential_id
            else (home_tenant if m["tenant_id"] != home_tenant else None))
        if m["id"] == credential_id:
            result = row
    return result


def revoke_group(conn, vault: Any, *, tenant_id: str, credential_id: str, actor: str,
                 home_tenant: str, is_admin: bool = False, only: bool = False,
                 acting_tenant: str | None = None) -> list[dict[str, Any]]:
    """Revoke every member (R-2), or only this row when ``only``. Returns
    ``[{tenant_id, id, bindings_revoked}]``."""
    members = ([{"tenant_id": tenant_id, "id": credential_id}] if only
               else group_members(conn, tenant_id=tenant_id, credential_id=credential_id))
    out = []
    for m in members:
        acting = (acting_tenant if m["id"] == credential_id
                  else (home_tenant if m["tenant_id"] != home_tenant else None))
        unbound = revoke_credential(conn, vault, tenant_id=m["tenant_id"],
                                    credential_id=m["id"], actor=actor, is_admin=is_admin,
                                    acting_tenant=acting)
        out.append({**m, "bindings_revoked": unbound})
    return out


__all__ = ["GROUP_PREFIX", "active_tenants", "work_tenants", "works_in_tenant", "check_tenants", "group_members",
           "group_tenants", "ordered_tenants", "register_group", "revoke_group",
           "rotate_group"]
