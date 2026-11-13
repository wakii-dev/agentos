"""API side of the personal PAT across tenants (spec ``cross-tenant-person-pat``).

Harness component (rules.md §0): **Governance** + **Security** (the writes go through
``runtime.tools.mcp_credentials_group`` → the ONE vault door; nothing here reads or returns
the value).

Spec ``cross-tenant-staff`` R-13 / ADR-0106 decision 10 closed the self-tick path: a
registration may no longer name other tenants (``tenants``) — the home lead grants "làm việc
ở đơn vị khác" on "Nhân sự của phòng" and the home PAT then serves those runs. Groups that
already exist keep working: rotate / revoke act on the whole group, and the list still shows
``group_tenants``.

``routes_mcp_credentials`` stays the HTTP surface; this module holds the body parsing and the
list enrichment so the route file keeps its size budget.
"""
from __future__ import annotations

from typing import Any

from . import _mcp_credentials_view as view

#: Most tenants a (refused) body may carry before it is a malformed one.
MAX_TENANTS = 20
#: R-13: why a registration naming other tenants is refused (never echoes the body).
TENANTS_CLOSED = ("Từ nay không đăng ký PAT cho đơn vị khác nữa: lead đơn vị gốc cấp quyền "
                  "làm việc ở đơn vị khác tại Nhân sự của phòng, và PAT ở đơn vị gốc được dùng "
                  "cho các đơn vị đó.")


def tenants_field(body: Any) -> None:
    """``body["tenants"]``: absent or ``[]`` ⇒ ``None`` (the ordinary path). Anything else ⇒
    the canonical 422 — a malformed list, and (R-13) ANY non-empty list, because only the
    home lead decides where a person works. The 422 never echoes the body (it carries the
    PAT)."""
    raw = body.get("tenants") if isinstance(body, dict) else None
    if raw is None or raw == []:
        return None
    if not isinstance(raw, list) or len(raw) > MAX_TENANTS or not all(
            isinstance(t, str) and t.strip() for t in raw):
        raise view.input_problem("tenants", "Danh sách đơn vị không hợp lệ.")
    raise view.input_problem("tenants", TENANTS_CLOSED)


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
    """Each item's ``group_tenants`` (the tenants an OLD grouped registration covers; ``[]``
    for an ordinary row). No ``tenants_selectable`` any more (R-13: nothing to tick)."""
    from ..runtime.tools.mcp_credentials_group import group_tenants

    groups = group_tenants(conn, group_ids=(i.get("group_id") for i in items))
    for item in items:
        item["group_tenants"] = groups.get(item.get("group_id") or "", [])
    return {}


__all__ = ["MAX_TENANTS", "TENANTS_CLOSED", "list_extras", "revoke", "tenants_field"]
