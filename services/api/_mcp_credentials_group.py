"""API side of the personal PAT across tenants (spec ``cross-tenant-person-pat``).

Harness component (rules.md §0): **Governance** (the person ticks the tenants freely —
decision D-2; each tenant's consent is checked IN that tenant) + **Security** (the writes
go through ``runtime.tools.mcp_credentials_group`` → ``register_credential``, the ONE vault
door; nothing here reads or returns the value).

``routes_mcp_credentials`` stays the HTTP surface; this module holds the body parsing,
the per-tenant consent and the list enrichment so the route file keeps its size budget.
"""
from __future__ import annotations

from typing import Any

from . import _mcp_credentials_view as view

#: Most tenants one registration may tick (defence against a runaway body).
MAX_TENANTS = 20


def tenants_field(body: Any) -> list[str] | None:
    """``body["tenants"]`` as a clean list, ``None`` when absent (the ordinary path).
    Malformed ⇒ the canonical 422 (never echoes the body — it carries the PAT)."""
    raw = body.get("tenants") if isinstance(body, dict) else None
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) > MAX_TENANTS or not all(
            isinstance(t, str) and t.strip() for t in raw):
        raise view.input_problem("tenants", "Danh sách đơn vị không hợp lệ.")
    return [t.strip() for t in raw]


def register(conn, vault: Any, *, owner_sub: str, home: str, tenants: list[str],
             fields: dict[str, Any]) -> list[dict[str, Any]]:
    """Register ``fields`` (from ``view.secret_fields``) in the home tenant + ``tenants``.
    A refused tenant or consent ⇒ nothing stored (checked before the first write)."""
    from ..runtime.tools.mcp_credentials import CredentialRefused
    from ..runtime.tools.mcp_credentials_group import register_group
    from ..runtime.tools.mcp_credentials_resolve import CredentialUnavailable

    try:
        return register_group(
            conn, vault, home_tenant=home, tenants=tenants, owner_sub=owner_sub,
            server_key=fields["server_key"], secret=fields["secret"],
            expires_at=fields["expires_at"], label=fields["label"],
            consent_of=lambda tenant: view.check_consent(conn, tenant, fields))
    except CredentialRefused as exc:
        raise view.refusal_problem(exc) from exc
    except CredentialUnavailable as exc:
        raise view.unavailable_problem(exc) from exc


def revoke(conn, vault: Any, *, tenant_id: str, credential_id: str, actor: str, home: str,
           is_admin: bool, only: bool, acting: str | None) -> tuple[list[str], int]:
    """Revoke the credential's whole tenant group (R-2), or this row alone when ``only``.
    Returns ``(workflow ids to re-sync, bindings revoked)``; a refusal is the 4xx problem."""
    from ..runtime.tools.mcp_credentials import CredentialRefused
    from ..runtime.tools.mcp_credentials_group import group_members, revoke_group

    try:
        members = ([{"tenant_id": tenant_id, "id": credential_id}] if only else
                   group_members(conn, tenant_id=tenant_id, credential_id=credential_id))
        flows = [f for m in members for f in view.credential_workflows(
            conn, tenant_id=m["tenant_id"], credential_id=m["id"])]
        done = revoke_group(conn, vault, tenant_id=tenant_id, credential_id=credential_id,
                            actor=actor, home_tenant=home, is_admin=is_admin, only=only,
                            acting_tenant=acting)
    except CredentialRefused as exc:
        raise view.refusal_problem(exc) from exc
    return flows, sum(d["bindings_revoked"] for d in done)


def list_extras(conn, items: list[dict[str, Any]]) -> dict[str, Any]:
    """``tenants_selectable`` (every active tenant, OQ-1) + each item's ``group_tenants``
    (the tenants its registration covers; ``[]`` for an ordinary row)."""
    from ..runtime.tools.mcp_credentials_group import active_tenants, group_tenants

    groups = group_tenants(conn, group_ids=(i.get("group_id") for i in items))
    for item in items:
        item["group_tenants"] = groups.get(item.get("group_id") or "", [])
    return {"tenants_selectable": active_tenants(conn)}


__all__ = ["MAX_TENANTS", "list_extras", "register", "revoke", "tenants_field"]
