"""Admin per-tenant notify recipient policy API (spec teach-recorded-workflow-e2e R-15,
golden round 6 group F): the e-mail domains a tenant's FPT Chat notify steps may address
beyond the run owner (``services/runtime/notify_recipient_policy``).

  - ``GET /admin/notify-recipient-domains?tenant_id=<slug>`` — stored list + effective
  - ``PUT /admin/notify-recipient-domains``                  — replace the tenant's list

SECURITY MODEL (mirrors ``routes_admin_analyzer``): deny-by-default — both endpoints are
gated to the admin-class permission ``admin_flags.manage``; the admin is cross-tenant, so
the TARGET tenant comes from the request. Every entry is validated as a domain (an
invalid one → ``422`` naming it, nothing written); an empty list removes the override so
the default (the domains of the tenant's own users) applies again. The PUT emits an
``admin.notify_recipient_domains.set`` audit event (actor + tenant + domains — domains
are policy, not personal data). Storage is the shared ``tenant_config_store``.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from ..runtime import notify_recipient_policy as rp
from ._admin_helpers import normalize_tenant_slug_or_problem
from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

router = APIRouter(tags=["admin-flags"])


def _get_store():
    from .app import get_store
    return get_store()


class SetRecipientDomainsBody(BaseModel):
    tenant_id: str
    domains: list[str] = Field(max_length=rp.MAX_DOMAINS)


def _view(store, tenant_id: str) -> dict:
    stored = rp.stored_domains(store, tenant_id)
    effective = rp.for_tenant(store, tenant_id)
    return {"tenant_id": tenant_id, "domains": stored or [],
            "source": effective.source, "effective_domains": sorted(effective.domains)}


@router.get("/admin/notify-recipient-domains")
async def get_notify_recipient_domains(
    tenant_id: str = Query(..., description="Target tenant slug (admin is cross-tenant)"),
    p: Principal = Depends(require_permission("admin_flags.manage")),
) -> dict:
    """The tenant's stored list, the effective domains and where they come from
    (``tenant`` · ``tenant_users`` · ``unknown`` = no extra recipient allowed)."""
    return _view(_get_store(), normalize_tenant_slug_or_problem(tenant_id))


@router.put("/admin/notify-recipient-domains")
@canonical_errors("VALIDATION_ERROR")
async def set_notify_recipient_domains(
    body: SetRecipientDomainsBody,
    p: Principal = Depends(require_permission("admin_flags.manage")),
) -> dict:
    """Replace the tenant's allowed recipient domains (platform admin only)."""
    domains = [rp.normalize_domain(d) for d in body.domains]
    invalid = [raw for raw, d in zip(body.domains, domains) if d is None]
    if invalid:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=f"Miền email không hợp lệ: {', '.join(invalid)}.",
            detail_en=f"Invalid e-mail domain(s): {', '.join(invalid)}.",
            resolution="Nhập tên miền dạng ten-mien.vn, mỗi dòng một miền.",
            resolution_en="Enter domains like example.com, one per line.",
            scope="admin_flags", phase="admin",
            phase_label="Cấu hình thông báo", phase_label_en="Notification configuration",
            step_name="Đặt miền email được nhận", step_name_en="Set allowed recipient domains",
            step_task="Nhập các miền email hợp lệ.", step_task_en="Enter valid domains.",
            field="domains",
        )
    norm = normalize_tenant_slug_or_problem(body.tenant_id)
    clean = list(dict.fromkeys(d for d in domains if d))
    store = _get_store()
    rp.set_domains(store, norm, clean)
    store.audit(event_type="admin.notify_recipient_domains.set", actor=p.username,
                tenant_id=norm,  # tenant-scoped audit view lists it (review NE-10)
                payload={"tenant_id": norm, "domains": clean})
    return _view(store, norm)
