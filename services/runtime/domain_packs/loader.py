"""Domain-pack loader (spec §Design — apply_pack / apply_all_packs).

``apply_pack`` is IDEMPOTENT + SEED-ONLY: each step seeds the DB SoT only when the
target row is MISSING, so re-running a pack is a no-op and an admin's later edit is
NEVER clobbered. Each step is wrapped in its own try/except (log + continue) so one
failing step doesn't abort the rest of the pack, and ``apply_all_packs`` wraps each
pack so one bad pack never breaks the others (or boot).

The RBAC step is the security-critical one: a pack role that is NOT yet in
``auth.VALID_ROLES`` (its code half hasn't been added) is DROPPED from the grant
with a warning, so the DB matrix NEVER references an unknown role. Admin-floor
permissions are never touched (the schema already rejects granting them).
"""
from __future__ import annotations

import logging
from typing import Any

from .schema import DomainPack

logger = logging.getLogger("agentops.domain_packs")

_UPDATED_BY_PREFIX = "domain_pack:"


def _updated_by(pack: DomainPack) -> str:
    return f"{_UPDATED_BY_PREFIX}{pack.slug}"


def _apply_domain(pack: DomainPack, summary: dict[str, Any]) -> None:
    from services.runtime import domain_registry_store as ds

    try:
        existing = ds.get_domain(pack.slug)
    except Exception as exc:  # noqa: BLE001 - fail-safe: treat as unknown, try create
        logger.warning("domain-pack %s: get_domain failed (%s); will attempt create",
                       pack.slug, exc)
        existing = None
    if existing is not None:
        summary["domain"] = "exists"
        return
    try:
        ds.create_domain(
            pack.slug, pack.name, vertical=pack.vertical,
            owner_role=pack.owner_role,
            default_approver_role=pack.default_approver_role,
            keywords=list(pack.keywords),
        )
        summary["domain"] = "created"
    except ds.DomainConflictError:
        summary["domain"] = "exists"
    except Exception as exc:  # noqa: BLE001 - one step must not abort the pack
        logger.error("domain-pack %s: create_domain failed: %s", pack.slug, exc)
        summary["domain"] = f"error: {exc}"


def _apply_nist(pack: DomainPack, summary: dict[str, Any]) -> None:
    if not pack.nist:
        summary["nist"] = "skip (none declared)"
        return
    from services.runtime import nist_store

    try:
        if nist_store.get_profile_row(pack.vertical) is not None:
            summary["nist"] = "exists"
            return
        nist_store.create_profile(pack.vertical, updated_by=_updated_by(pack),
                                  **pack.nist)
        summary["nist"] = "created"
    except Exception as exc:  # noqa: BLE001 - one step must not abort the pack
        logger.error("domain-pack %s: nist seed failed: %s", pack.slug, exc)
        summary["nist"] = f"error: {exc}"


def _apply_redaction(pack: DomainPack, summary: dict[str, Any]) -> None:
    from services.runtime import domain_redaction_store as rs

    applied: list[str] = []
    for policy in pack.redaction:
        feature = policy["feature"]
        fields = {k: v for k, v in policy.items() if k != "feature"}
        try:
            if rs.get_policy(pack.slug, feature) is not None:
                applied.append(f"{feature}:exists")
                continue
            rs.create_policy(pack.slug, feature, updated_by=_updated_by(pack),
                             **fields)
            applied.append(f"{feature}:created")
        except Exception as exc:  # noqa: BLE001 - one policy must not abort the pack
            logger.error("domain-pack %s: redaction seed %r failed: %s",
                         pack.slug, feature, exc)
            applied.append(f"{feature}:error")
    summary["redaction"] = applied


def _apply_department(pack: DomainPack, summary: dict[str, Any]) -> None:
    if not pack.department:
        summary["dept"] = "skip (none declared)"
        return
    from services.runtime import departments_store as deps

    dept = pack.department
    slug = str(dept.get("slug") or "").strip().lower()
    try:
        if deps.get_department(slug) is not None:
            summary["dept"] = "exists"
            return
        deps.create_department(
            slug, str(dept.get("name") or "").strip(),
            domain=str(dept.get("domain") or pack.vertical),
            icon=str(dept.get("icon") or ""),
            display_order=int(dept.get("display_order", 100)),
        )
        summary["dept"] = "created"
    except deps.DepartmentConflictError:
        summary["dept"] = "exists"
    except Exception as exc:  # noqa: BLE001 - one step must not abort the pack
        logger.error("domain-pack %s: create_department failed: %s", pack.slug, exc)
        summary["dept"] = f"error: {exc}"


def _apply_tenants(pack: DomainPack, summary: dict[str, Any]) -> None:
    from services.runtime import tenant_domains_store as tds

    bound: list[str] = []
    for tenant in pack.tenants:
        try:
            tds.set_binding(tenant, pack.slug, enabled=True)
            bound.append(tenant)
        except Exception as exc:  # noqa: BLE001 - one binding must not abort the pack
            logger.error("domain-pack %s: tenant binding %r failed: %s",
                         pack.slug, tenant, exc)
    summary["tenants"] = bound


def _apply_grants(pack: DomainPack, summary: dict[str, Any]) -> None:
    """Merge the pack's roles into the current allowed-role set of each granted
    permission — ADDITIVE + idempotent. Any role not yet in VALID_ROLES is DROPPED
    (logged) so the DB matrix never references an unknown role."""
    if not pack.permission_grants:
        summary["grants_applied"] = []
        summary["skipped_roles"] = []
        return
    from services.api.auth import VALID_ROLES
    from services.runtime import rbac_permissions_store as rbac

    applied: list[str] = []
    skipped: list[str] = []
    for perm_key, pack_roles in pack.permission_grants.items():
        try:
            current = rbac.get_roles(perm_key)
        except Exception as exc:  # noqa: BLE001 - skip this grant, keep going
            logger.error("domain-pack %s: get_roles(%r) failed: %s",
                         pack.slug, perm_key, exc)
            continue
        addable: list[str] = []
        for r in pack_roles:
            if r in VALID_ROLES:
                addable.append(r)
            else:
                logger.warning(
                    "domain-pack %s: role %r not in VALID_ROLES — add it in code "
                    "first; skipping grant on %r", pack.slug, r, perm_key)
                if r not in skipped:
                    skipped.append(r)
        new_roles = sorted(set(current) | set(addable))
        if new_roles == sorted(set(current)):
            continue  # already satisfied — idempotent no-op
        try:
            rbac.set_roles(perm_key, new_roles, updated_by=_updated_by(pack))
            applied.append(perm_key)
        except Exception as exc:  # noqa: BLE001 - one grant must not abort the pack
            logger.error("domain-pack %s: set_roles(%r) failed: %s",
                         pack.slug, perm_key, exc)
    summary["grants_applied"] = applied
    summary["skipped_roles"] = skipped


def apply_pack(pack: DomainPack) -> dict[str, Any]:
    """Idempotently apply ONE domain pack to the DB SoT. Seed-only (skip-if-exists);
    each step fail-safe (logged + continues). Returns a summary dict."""
    summary: dict[str, Any] = {"slug": pack.slug}
    _apply_domain(pack, summary)
    _apply_nist(pack, summary)
    _apply_redaction(pack, summary)
    _apply_department(pack, summary)
    _apply_tenants(pack, summary)
    _apply_grants(pack, summary)
    logger.info("domain-pack %s applied: %s", pack.slug, summary)
    return summary


def apply_all_packs(external_dir: str | None = None) -> list[dict[str, Any]]:
    """Apply built-in packs (shipped in the image) + any ops-mounted external
    packs. Each pack runs in its own try/except so a bad pack never breaks the
    others (or boot). Returns the per-pack summaries."""
    from .registry import load_all_packs

    if external_dir is None:
        try:
            from services.api.config import get_domain_packs_dir
            external_dir = get_domain_packs_dir() or None
        except Exception:  # noqa: BLE001 - config optional; built-ins still apply
            external_dir = None

    results: list[dict[str, Any]] = []
    for pack in load_all_packs(external_dir):
        try:
            results.append(apply_pack(pack))
        except Exception as exc:  # noqa: BLE001 - a bad pack must never break boot
            logger.error("domain-pack %s: apply_pack crashed (skipping): %s",
                         pack.slug, exc)
            results.append({"slug": pack.slug, "error": str(exc)})
    return results
