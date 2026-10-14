"""Cross-domain RBAC — composes per-domain roles for multi-domain workflows.

Additive on top of single-domain RBAC: does NOT bypass existing role checks.
Emits effective_roles_required set for the vertical_profile_gate.
"""
from __future__ import annotations

from typing import Any

from services.runtime.domain_registry import DomainSpec, registry


class InsufficientRolesError(Exception):
    """Raised when user lacks required roles for cross-domain workflow."""


class CrossDomainTenantError(Exception):
    """Raised (D3) when a requested domain is NOT provisioned for the caller's tenant
    — the cross-domain decision now provably depends on ``tenant_id`` (it was
    previously decorative). Maps to 403 ``CROSS_DOMAIN_TENANT_DENIED``."""


def _tenant_enabled_domains(tenant_id: str) -> set[str] | None:
    """The set of domain_ids provisioned for ``tenant_id`` via the ``tenant_domains``
    SoT, or ``None`` when the tenant has NO bindings / the store is unreachable.

    SECURITY BOUNDARY — FAIL-CLOSED: unlike the open-catalog ``list_for_tenant``
    (which treats empty as "may use any"), cross-domain is a high-privilege L5 surface
    gated behind a default-OFF feature flag, so the ABSENCE of an explicit binding must
    DENY, not widen. We return ``None`` for "no provable scope" and the caller denies
    every requested domain — covering both the no-rows and the store-error cases.

    A binding row whose ``enabled`` flag is False is NOT in scope (an explicitly
    DISABLED domain must DENY, never silently widen) — we count only ``enabled`` rows,
    mirroring ``tenant_domains_store.allowed_domains``."""
    tid = (tenant_id or "").strip()
    if not tid:
        return None
    try:
        from services.runtime.tenant_domains_store import list_for_tenant
        rows = list_for_tenant(tid)
    except Exception:  # noqa: BLE001 - fail-CLOSED for this security boundary
        return None
    enabled = {
        r.get("domain_id")
        for r in (rows or [])
        if r.get("domain_id") and r.get("enabled")
    }
    return enabled or None


def _domain_roles(domain_id: str) -> tuple[str, str] | None:
    """Resolve a domain's ``(owner_role, default_approver_role)``.

    Source of truth is the ``domains`` store (config-sot P1). FAIL-SAFE: if the
    store has no row for the domain (or errors), fall back to the in-memory
    ``DomainRegistry`` (which callers register at runtime, e.g. the cross-domain
    demo), then to ``None`` (unknown → strict platform_admin in the caller).
    Resolving roles never WIDENS access on a miss."""
    try:
        from services.runtime.domain_registry_store import get_domain_roles
        roles = get_domain_roles(domain_id)
        if roles is not None:
            return roles
    except Exception:  # noqa: BLE001 - fail-safe: store error → in-memory registry
        pass
    spec: DomainSpec | None = registry.lookup(domain_id)
    if spec:
        return spec.owner_role, spec.default_approver_role
    return None


def compute_effective_roles(domain_ids: list[str]) -> set[str]:
    """Compute the union of required roles across all domains in a workflow.

    Returns the set of roles a user must hold to execute the cross-domain workflow.
    Reads per-domain roles from the ``domains`` store (SoT) with a fail-safe
    fallback to the in-memory registry.
    """
    roles: set[str] = set()
    for domain_id in domain_ids:
        pair = _domain_roles(domain_id)
        if pair is not None:
            roles.add(pair[0])
            roles.add(pair[1])
        else:
            # Unknown domain — require platform_admin as fallback (fail-safe).
            roles.add("platform_admin")
    return roles


def check_cross_domain_access(
    domain_ids: list[str],
    user_roles: set[str],
    *,
    tenant_id: str = "",
) -> dict[str, Any]:
    """Check if user has sufficient roles for a cross-domain workflow.

    Returns dict with 'allowed', 'effective_roles_required', 'missing_roles',
    and 'not_enabled_domains'. Does NOT bypass single-domain checks — this is additive.

    D3: the decision now depends on ``tenant_id`` — a domain NOT provisioned for the
    caller's tenant (``tenant_domains`` SoT) is denied with ``not_enabled_domains``,
    so the SAME roles yield DIFFERENT results across tenants. Fail-closed: an empty
    ``tenant_id`` or an unreachable store denies every requested domain.
    """
    effective = compute_effective_roles(domain_ids)
    missing = effective - user_roles

    # D3 tenant scope: which requested domains are NOT provisioned for this tenant.
    requested = [d for d in domain_ids if d]
    enabled = _tenant_enabled_domains(tenant_id)
    if enabled is None:
        not_enabled = sorted(set(requested))  # no provable scope → deny all (fail-closed)
    else:
        not_enabled = sorted({d for d in requested if d not in enabled})

    return {
        "allowed": len(missing) == 0 and len(not_enabled) == 0,
        "effective_roles_required": sorted(effective),
        "missing_roles": sorted(missing),
        "not_enabled_domains": not_enabled,
        "domains_checked": domain_ids,
        "tenant_id": tenant_id,
    }


def enforce_cross_domain_access(
    domain_ids: list[str],
    user_roles: set[str],
    *,
    tenant_id: str = "",
) -> set[str]:
    """Enforce cross-domain RBAC. Raises if denied.

    Raises ``CrossDomainTenantError`` (403 CROSS_DOMAIN_TENANT_DENIED) when a requested
    domain is out of the caller's tenant scope (D3) — checked FIRST so a cross-tenant
    attempt is denied even by a role-holder. Otherwise raises ``InsufficientRolesError``
    when roles are missing. Returns effective_roles_required on success.
    """
    result = check_cross_domain_access(domain_ids, user_roles, tenant_id=tenant_id)
    if result["not_enabled_domains"]:
        raise CrossDomainTenantError(
            f"Domains not provisioned for tenant {tenant_id!r}: "
            f"{result['not_enabled_domains']}"
        )
    if not result["allowed"]:
        raise InsufficientRolesError(
            f"Missing roles for cross-domain workflow: {result['missing_roles']}. "
            f"Required: {result['effective_roles_required']}"
        )
    return set(result["effective_roles_required"])
