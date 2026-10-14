"""Domain-pack descriptor + validator (spec §Design — DomainPack descriptor).

A pack is a declarative JSON bundle (``infra/domain_packs/<slug>.json``). ``parse``
turns a raw dict into a validated, frozen ``DomainPack``; any structural problem
raises ``DomainPackError`` with a clear message (the registry catches it so one
bad file never crashes boot).

VALIDATION (the security-relevant invariants, checked HERE so a bad pack is
rejected before it ever reaches the DB):

  * ``slug`` is non-empty and matches the domain-store slug grammar.
  * every ``permission_grants`` key MUST exist in ``services.api.permissions``.
  * an ADMIN-FLOOR (admin-class) permission may NEVER be granted via a pack
    (fail-safe — a pack cannot hand itself admin-class powers).
  * every role named in ``permission_grants`` MUST be declared in the pack's own
    ``roles`` list (a pack only grants its OWN roles, never someone else's).

NOTE: this module is import-safe (it imports the permission registry, which is
itself import-safe — no DB). It does NOT validate roles against
``auth.VALID_ROLES`` here: a brand-new pack legitimately names roles that are not
yet in code (the code half is added separately), and the loader drops any such
role from the matrix at apply time so the DB never references an unknown role.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_SLUG_RE = re.compile(r"^[a-z0-9_-]{2,40}$")


class DomainPackError(Exception):
    """A domain-pack descriptor failed validation (bad input)."""


@dataclass(frozen=True)
class DomainPack:
    """A validated, immutable domain-pack descriptor."""

    slug: str
    name: str
    vertical: str
    keywords: tuple[str, ...] = ()
    owner_role: str = "platform.admin"
    default_approver_role: str = "platform.admin"
    nist: dict[str, Any] | None = None
    redaction: tuple[dict[str, Any], ...] = ()
    department: dict[str, Any] | None = None
    tenants: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    permission_grants: dict[str, tuple[str, ...]] = field(default_factory=dict)


def _require_str(raw: dict, key: str, *, required: bool = True,
                 default: str = "") -> str:
    val = raw.get(key, default)
    if val is None:
        val = default
    if not isinstance(val, str):
        raise DomainPackError(f"{key!r} must be a string, got {type(val).__name__}")
    val = val.strip()
    if required and not val:
        raise DomainPackError(f"{key!r} is required and must be non-empty")
    return val


def _str_list(raw: dict, key: str) -> tuple[str, ...]:
    val = raw.get(key) or []
    if not isinstance(val, list):
        raise DomainPackError(f"{key!r} must be a list")
    out: list[str] = []
    for item in val:
        if not isinstance(item, str) or not item.strip():
            raise DomainPackError(f"{key!r} entries must be non-empty strings")
        out.append(item.strip())
    return tuple(out)


def parse(raw: Any) -> DomainPack:
    """Validate a raw dict (a parsed pack JSON) into a ``DomainPack``.

    Raises ``DomainPackError`` on any structural / security problem."""
    if not isinstance(raw, dict):
        raise DomainPackError("pack must be a JSON object")

    slug = _require_str(raw, "slug")
    if not _SLUG_RE.fullmatch(slug):
        raise DomainPackError(
            f"invalid slug {slug!r}: must match ^[a-z0-9_-]{{2,40}}$")
    name = _require_str(raw, "name")
    vertical = _require_str(raw, "vertical", required=False, default=slug) or slug
    vertical = vertical.lower()

    keywords = _str_list(raw, "keywords")
    owner_role = _require_str(raw, "owner_role", required=False,
                              default="platform.admin") or "platform.admin"
    default_approver_role = _require_str(
        raw, "default_approver_role", required=False,
        default="platform.admin") or "platform.admin"

    nist = raw.get("nist")
    if nist is not None and not isinstance(nist, dict):
        raise DomainPackError("'nist' must be an object or null")

    redaction_raw = raw.get("redaction") or []
    if not isinstance(redaction_raw, list):
        raise DomainPackError("'redaction' must be a list")
    redaction: list[dict[str, Any]] = []
    for i, policy in enumerate(redaction_raw):
        if not isinstance(policy, dict):
            raise DomainPackError(f"redaction[{i}] must be an object")
        feature = policy.get("feature")
        if not isinstance(feature, str) or not feature.strip():
            raise DomainPackError(
                f"redaction[{i}] must carry a non-empty 'feature'")
        redaction.append(dict(policy))

    department = raw.get("department")
    if department is not None:
        if not isinstance(department, dict):
            raise DomainPackError("'department' must be an object or null")
        # Validate the required string fields up front so a bad type surfaces a
        # clear DomainPackError (not a downstream AttributeError on .strip()).
        _require_str(department, "slug")
        _require_str(department, "name")

    tenants = _str_list(raw, "tenants")
    roles = _str_list(raw, "roles")
    role_set = set(roles)

    grants_raw = raw.get("permission_grants") or {}
    if not isinstance(grants_raw, dict):
        raise DomainPackError("'permission_grants' must be an object")

    # Validate every grant against the permission registry (import-safe, no DB).
    from services.api.permissions import PERMISSIONS, is_admin_floor

    permission_grants: dict[str, tuple[str, ...]] = {}
    for perm_key, grant_roles in grants_raw.items():
        if perm_key not in PERMISSIONS:
            raise DomainPackError(
                f"permission_grants key {perm_key!r} is not a known permission "
                f"(must be one of {sorted(PERMISSIONS)})")
        if is_admin_floor(perm_key):
            raise DomainPackError(
                f"permission_grants key {perm_key!r} is an admin-class permission; "
                "a domain pack may not grant admin-floor permissions (fail-safe)")
        if not isinstance(grant_roles, list):
            raise DomainPackError(
                f"permission_grants[{perm_key!r}] must be a list of roles")
        cleaned: list[str] = []
        for r in grant_roles:
            if not isinstance(r, str) or not r.strip():
                raise DomainPackError(
                    f"permission_grants[{perm_key!r}] entries must be role strings")
            r = r.strip()
            # A pack may only grant its OWN declared roles.
            if r not in role_set:
                raise DomainPackError(
                    f"permission_grants[{perm_key!r}] references role {r!r} that is "
                    f"not in the pack's own 'roles' {sorted(role_set)}")
            if r not in cleaned:
                cleaned.append(r)
        permission_grants[perm_key] = tuple(cleaned)

    return DomainPack(
        slug=slug,
        name=name,
        vertical=vertical,
        keywords=keywords,
        owner_role=owner_role,
        default_approver_role=default_approver_role,
        nist=dict(nist) if nist else None,
        redaction=tuple(redaction),
        department=dict(department) if department else None,
        tenants=tenants,
        roles=roles,
        permission_grants=permission_grants,
    )
