"""Domain / governance SoT API (config-sot P1, §3A + compliance decision).

Exposes the domain catalog + governance config (NIST profiles, per-domain redaction
policies, tenant↔domain bindings) that moved into Postgres as source of truth, so
the FE reads domains from the DB instead of a hardcoded enum and platform admins
can manage them.

  * ``GET  /domains``                         — active domains, any authed caller
  * ``GET  /admin/domains``                   — all domains incl. inactive (admin)
  * ``POST /admin/domains``                   — create a domain (admin)
  * ``PUT  /admin/domains/{slug}``            — patch a domain (admin)
  * ``GET  /admin/domains/{slug}/nist``       — read NIST profile + history (admin)
  * ``PUT  /admin/domains/{slug}/nist``       — edit NIST profile (admin, audited+versioned)
  * ``GET  /admin/domains/{slug}/redaction``  — list redaction policies for a domain
  * ``PUT  /admin/domains/{slug}/redaction``  — edit a redaction policy (admin, audited+versioned)
  * ``GET  /admin/tenant-domains``            — list a tenant's domain bindings (admin)
  * ``PUT  /admin/tenant-domains``            — enable/disable a domain per tenant (admin)

SECURITY (spec §4.1): the ``domains`` catalog + ``tenant_domains`` bindings are NOT
the security boundary — request→tenant binding stays the verified JWT ``chain``
claim (``auth.tenant_of``). ``GET /domains`` exposes catalog metadata only. Writes
are deny-by-default, gated to ``platform.admin``, and each emits an audit event from
the verified identity. NIST + redaction edits are compliance-sensitive: every edit
is audited AND versioned (a history row is written by the store).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission
from .errors import canonical_errors, workflow_problem
from ..runtime import (
    domain_redaction_store,
    domain_registry_store,
    nist_store,
    tenant_domains_store,
)
from ..runtime.domain_registry_store import (
    DomainConflictError, DomainNotFoundError, DomainValidationError,
)
from ..runtime.domain_redaction_store import (
    RedactionNotFoundError, RedactionValidationError,
)
from ..runtime.nist_store import NistNotFoundError, NistValidationError
from ..runtime.tenant_domains_store import TenantDomainValidationError

router = APIRouter(tags=["domains"])

# config-sot P4 (§3D): the admin gate moved into the DB-overridable RBAC matrix as
# the admin-class permission ``domains.admin`` (default = platform.admin, with
# platform.admin as an un-removable floor). The public GET /domains stays on
# ``current_principal``. Code default lives in ``permissions.PERMISSIONS``.


def _get_store():
    from .app import get_store
    return get_store()


# ── Request bodies ───────────────────────────────────────────────────────────

class CreateDomainBody(BaseModel):
    slug: str
    name: str
    vertical: str | None = None
    owner_role: str | None = None
    default_approver_role: str | None = None
    status: str | None = None
    template_ids: list[str] | None = None
    keywords: list[str] | None = None


class UpdateDomainBody(BaseModel):
    name: str | None = None
    vertical: str | None = None
    owner_role: str | None = None
    default_approver_role: str | None = None
    status: str | None = None
    template_ids: list[str] | None = None
    keywords: list[str] | None = None


class UpdateNistBody(BaseModel):
    name: str | None = None
    mandatory_controls: list[str] | None = None
    delegation_max: str | None = None
    confidence_threshold: float | None = None
    amount_threshold_vnd: int | None = None
    extra: dict[str, Any] | None = None


class UpdateRedactionBody(BaseModel):
    feature: str
    mask_identity: bool | None = None
    mask_sample_values: bool | None = None
    preserve_deidentified_amounts: bool | None = None
    extra: dict[str, Any] | None = None


class TenantDomainBody(BaseModel):
    tenant_id: str
    domain_id: str
    enabled: bool = True
    default_vertical: bool = False


# ── Public read (FE catalog) ─────────────────────────────────────────────────

@router.get("/domains")
async def list_domains(p: Principal = Depends(current_principal)) -> dict:
    """List ACTIVE domains (catalog metadata) for the FE. Any authenticated caller."""
    items = domain_registry_store.list_domains(active_only=True)
    return {"domains": items, "count": len(items)}


# ── Admin: domain CRUD ───────────────────────────────────────────────────────

@router.get("/admin/domains")
async def admin_list_domains(
    p: Principal = Depends(require_permission("domains.admin")),
) -> dict:
    """List ALL domains including inactive (platform admin only)."""
    items = domain_registry_store.list_domains(active_only=False)
    return {"domains": items, "count": len(items)}


@router.post("/admin/domains", status_code=201)
@canonical_errors("VALIDATION_ERROR", "DOMAIN_EXISTS")
async def admin_create_domain(
    body: CreateDomainBody, p: Principal = Depends(require_permission("domains.admin")),
) -> dict:
    """Create a domain (platform admin only). 409 on duplicate slug, 422 on a
    malformed slug / empty name."""
    try:
        created = domain_registry_store.create_domain(
            slug=body.slug, name=body.name,
            vertical=body.vertical or "general",
            owner_role=body.owner_role or "platform.admin",
            default_approver_role=body.default_approver_role or "platform.admin",
            status=body.status or "active",
            template_ids=body.template_ids, keywords=body.keywords,
        )
    except DomainValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra slug domain (chữ thường, số, dấu gạch dưới) và tên hiển thị.",
            resolution_en="Check the domain slug (lowercase, numbers, underscores) and display name.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Tạo domain", step_name_en="Create domain",
            step_task="Điền thông tin domain hợp lệ.",
            step_task_en="Fill in valid domain information.",
        )
    except DomainConflictError as exc:
        raise workflow_problem(
            "DOMAIN_EXISTS",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Chọn slug khác cho domain mới.",
            resolution_en="Choose a different slug for the new domain.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Tạo domain", step_name_en="Create domain",
            step_task="Đặt slug duy nhất cho domain.",
            step_task_en="Set a unique slug for the domain.",
            field="slug",
        )
    _bust_caches()
    _get_store().audit(
        event_type="admin.domain.created", actor=p.username,
        payload={"slug": created["slug"], "vertical": created["vertical"]},
    )
    return created


@router.put("/admin/domains/{slug}")
@canonical_errors("VALIDATION_ERROR", "DOMAIN_NOT_FOUND")
async def admin_update_domain(
    slug: str, body: UpdateDomainBody,
    p: Principal = Depends(require_permission("domains.admin")),
) -> dict:
    """Patch a domain (platform admin only). 404 if missing, 422 on bad input."""
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Không có trường nào để cập nhật.",
            detail_en="No fields to update.",
            resolution="Cung cấp ít nhất một trường để cập nhật.",
            resolution_en="Provide at least one field to update.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Cập nhật domain", step_name_en="Update domain",
            step_task="Điền thông tin cần thay đổi.",
            step_task_en="Fill in the fields to change.",
        )
    try:
        updated = domain_registry_store.update_domain(slug, **fields)
    except DomainValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra giá trị các trường cập nhật.",
            resolution_en="Check the updated field values.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Cập nhật domain", step_name_en="Update domain",
            step_task="Nhập giá trị hợp lệ.",
            step_task_en="Enter valid values.",
            resource_id=slug,
        )
    except DomainNotFoundError:
        raise workflow_problem(
            "DOMAIN_NOT_FOUND",
            detail=f"Domain '{slug}' không tìm thấy.",
            detail_en=f"Domain '{slug}' was not found.",
            resolution="Kiểm tra lại slug domain.",
            resolution_en="Check the domain slug.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Cập nhật domain", step_name_en="Update domain",
            step_task="Tìm domain cần cập nhật.",
            step_task_en="Find the domain to update.",
            resource_id=slug,
        )
    _bust_caches()
    _get_store().audit(
        event_type="admin.domain.updated", actor=p.username,
        payload={"slug": updated["slug"], "fields": sorted(fields.keys())},
    )
    return updated


# ── Admin: NIST profile (compliance — audited + versioned) ───────────────────

@router.get("/admin/domains/{slug}/nist")
async def admin_get_nist(
    slug: str, p: Principal = Depends(require_permission("domains.admin")),
) -> dict:
    """Read a domain's NIST profile (resolved by the domain's vertical) + history."""
    vertical = _vertical_for(slug)
    profile = nist_store.get_profile_row(vertical)
    if profile is None:
        raise workflow_problem(
            "DOMAIN_NOT_FOUND",
            detail=f"Không tìm thấy hồ sơ NIST cho vertical '{vertical}'.",
            detail_en=f"No NIST profile found for vertical '{vertical}'.",
            resolution="Kiểm tra lại slug domain và vertical tương ứng.",
            resolution_en="Check the domain slug and its corresponding vertical.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Xem hồ sơ NIST", step_name_en="View NIST profile",
            step_task="Tìm hồ sơ NIST của domain.",
            step_task_en="Find the domain's NIST profile.",
            resource_id=slug,
        )
    return {"vertical": vertical, "profile": profile,
            "history": nist_store.list_history(vertical)}


@router.put("/admin/domains/{slug}/nist")
async def admin_update_nist(
    slug: str, body: UpdateNistBody,
    p: Principal = Depends(require_permission("domains.admin")),
) -> dict:
    """Edit a domain's NIST profile (admin). Compliance-sensitive: the edit is
    AUDITED here and VERSIONED by the store (prior row appended to history)."""
    vertical = _vertical_for(slug)
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Không có trường nào để cập nhật.",
            detail_en="No fields to update.",
            resolution="Cung cấp ít nhất một trường để cập nhật hồ sơ NIST.",
            resolution_en="Provide at least one field to update the NIST profile.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Cập nhật NIST", step_name_en="Update NIST",
            step_task="Điền thông tin cần thay đổi.",
            step_task_en="Fill in the fields to change.",
        )
    try:
        updated = nist_store.update_profile(vertical, updated_by=p.username, **fields)
    except NistValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra giá trị các trường hồ sơ NIST.",
            resolution_en="Check the NIST profile field values.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Cập nhật NIST", step_name_en="Update NIST",
            step_task="Nhập giá trị hợp lệ.",
            step_task_en="Enter valid values.",
            resource_id=slug,
        )
    except NistNotFoundError:
        raise workflow_problem(
            "DOMAIN_NOT_FOUND",
            detail=f"Không tìm thấy hồ sơ NIST cho vertical '{vertical}'.",
            detail_en=f"No NIST profile found for vertical '{vertical}'.",
            resolution="Kiểm tra lại slug domain.",
            resolution_en="Check the domain slug.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Cập nhật NIST", step_name_en="Update NIST",
            step_task="Tìm hồ sơ NIST của domain.",
            step_task_en="Find the domain NIST profile.",
            resource_id=slug,
        )
    _bust_caches()
    _get_store().audit(
        event_type="admin.domain.nist.updated", actor=p.username,
        payload={"vertical": vertical, "version": updated["version"],
                 "fields": sorted(fields.keys())},
    )
    return {"vertical": vertical, "profile": updated}


# ── Admin: redaction policy (PII — audited + versioned) ──────────────────────

@router.get("/admin/domains/{slug}/redaction")
async def admin_list_redaction(
    slug: str, p: Principal = Depends(require_permission("domains.admin")),
) -> dict:
    """List the redaction policies for a domain (admin). The ``slug`` is matched
    against the policy ``domain`` field (finance / hr / …)."""
    domain = _redaction_domain_for(slug)
    items = [r for r in domain_redaction_store.list_policies()
             if r["domain"] == domain]
    return {"domain": domain, "policies": items, "count": len(items)}


@router.put("/admin/domains/{slug}/redaction")
async def admin_update_redaction(
    slug: str, body: UpdateRedactionBody,
    p: Principal = Depends(require_permission("domains.admin")),
) -> dict:
    """Edit a redaction policy for (domain, feature) (admin). PII-sensitive: the
    edit is AUDITED here and VERSIONED by the store (prior row → history)."""
    domain = _redaction_domain_for(slug)
    fields = body.model_dump(exclude_none=True)
    fields.pop("feature", None)
    if not fields:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Không có trường nào để cập nhật.",
            detail_en="No fields to update.",
            resolution="Cung cấp ít nhất một trường để cập nhật policy.",
            resolution_en="Provide at least one field to update the policy.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Cập nhật redaction", step_name_en="Update redaction",
            step_task="Điền thông tin cần thay đổi.",
            step_task_en="Fill in the fields to change.",
        )
    try:
        updated = domain_redaction_store.update_policy(
            domain, body.feature, updated_by=p.username, **fields)
    except RedactionValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra các trường của redaction policy.",
            resolution_en="Check the redaction policy fields.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Cập nhật redaction", step_name_en="Update redaction",
            step_task="Nhập giá trị hợp lệ.",
            step_task_en="Enter valid values.",
            resource_id=slug,
        )
    except RedactionNotFoundError:
        raise workflow_problem(
            "DOMAIN_NOT_FOUND",
            detail=f"Không tìm thấy redaction policy cho domain '{domain}' / feature '{body.feature}'.",
            detail_en=f"No redaction policy found for domain '{domain}' / feature '{body.feature}'.",
            resolution="Kiểm tra lại slug domain và tên feature.",
            resolution_en="Check the domain slug and feature name.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Cập nhật redaction", step_name_en="Update redaction",
            step_task="Tìm redaction policy cần cập nhật.",
            step_task_en="Find the redaction policy to update.",
            resource_id=slug,
        )
    _bust_caches()
    _get_store().audit(
        event_type="admin.domain.redaction.updated", actor=p.username,
        payload={"domain": domain, "feature": body.feature,
                 "version": updated["version"], "fields": sorted(fields.keys())},
    )
    return {"domain": domain, "policy": updated}


# ── Admin: tenant↔domain bindings ────────────────────────────────────────────

@router.get("/admin/tenant-domains")
async def admin_list_tenant_domains(
    tenant_id: str, p: Principal = Depends(require_permission("domains.admin")),
) -> dict:
    """List a tenant's domain bindings (admin). No rows → tenant may use any."""
    items = tenant_domains_store.list_for_tenant(tenant_id)
    return {"tenant_id": tenant_id, "bindings": items, "count": len(items)}


@router.put("/admin/tenant-domains")
async def admin_set_tenant_domain(
    body: TenantDomainBody, p: Principal = Depends(require_permission("domains.admin")),
) -> dict:
    """Enable/disable a domain for a tenant (admin, upsert). Validates that the
    domain exists in the catalog before binding."""
    if domain_registry_store.get_domain(body.domain_id) is None:
        raise workflow_problem(
            "DOMAIN_NOT_FOUND",
            detail=f"Domain '{body.domain_id}' không tìm thấy trong catalog.",
            detail_en=f"Domain '{body.domain_id}' was not found in the catalog.",
            resolution="Kiểm tra lại ID domain từ danh sách domain.",
            resolution_en="Check the domain ID from the domain list.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Gán domain cho tenant", step_name_en="Assign domain to tenant",
            step_task="Tìm domain cần gán.",
            step_task_en="Find the domain to assign.",
            resource_id=body.domain_id,
        )
    try:
        binding = tenant_domains_store.set_binding(
            body.tenant_id, body.domain_id,
            enabled=body.enabled, default_vertical=body.default_vertical,
        )
    except TenantDomainValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra tenant_id và domain_id.",
            resolution_en="Check the tenant_id and domain_id.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Gán domain cho tenant", step_name_en="Assign domain to tenant",
            step_task="Nhập giá trị hợp lệ.",
            step_task_en="Enter valid values.",
        )
    _get_store().audit(
        event_type="admin.tenant_domain.set", actor=p.username,
        payload={"tenant_id": body.tenant_id, "domain_id": body.domain_id,
                 "enabled": body.enabled},
    )
    return binding


# ── Helpers ──────────────────────────────────────────────────────────────────

def _vertical_for(slug: str) -> str:
    """Resolve the governing vertical for a domain slug (its ``vertical`` column),
    falling back to the slug itself (a vertical slug like 'finance' is its own
    vertical) then 'general'."""
    try:
        row = domain_registry_store.get_domain(slug)
    except DomainValidationError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "message": str(exc)})
    if row is not None:
        return row.get("vertical") or "general"
    return slug.strip().lower() or "general"


def _redaction_domain_for(slug: str) -> str:
    """The redaction policies are keyed by the governing vertical/domain
    (finance / hr). Resolve via the domain's vertical, same as NIST."""
    return _vertical_for(slug)


def _bust_caches() -> None:
    """Invalidate the hot-path keyword cache after a domain/governance edit so the
    change is visible without waiting for the TTL. Best-effort."""
    try:
        from ..runtime.governance.vertical_detector import reset_cache
        reset_cache()
    except Exception:  # noqa: BLE001 - cache-bust is best-effort
        pass
