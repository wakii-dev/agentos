"""The ONE permission evaluator (role-parameterization P0 §D-4 — approved
2026-06-10).

Every authorization decision flows through :func:`authorize` — the single door
that the MR-K guard-divergence lesson demands. It computes BOTH models on every
call:

  * **legacy** — ``principal.has_any(matrix_roles)`` over composite role strings
    from the JWT (today's behaviour, byte-identical).
  * **parameterized** — skill_type × domain-assignment: the matrix's composite
    values are derived to skill_types via ``legacy_role_map``; the principal's
    scope = REAL assignment rows (``user_domain_assignments``) ∪ VIRTUAL
    assignments translated from the JWT's composite roles (so a token-only user
    keeps exactly the scope their roles always meant; real rows only ADD scope).

Disagreements increment ``authz_shadow_discrepancy_total`` (the cutover gate
metric) + a structured warning log. Which verdict is ENFORCED is chosen by the
per-tenant ``rbac.parameterized`` flag (default legacy) — flipping the flag
changes enforcement only, so rollback is instant (spec R-04).

FAIL-CLOSED invariants (spec R-10): tenant comes only from the verified JWT;
missing assignment rows = no parameterized grants; an unreadable matrix
degrades to the in-code default (never broader); service principals bypass the
parameterized model entirely (they are scoped by worker↔session binding, not
domain assignment — both models return the same legacy verdict for them).

``domain_ctx`` semantics (§D-4): ``None`` = "any domain" (every check today —
behaviour-preserving); a domain id = scoped check (threaded per-resource at the
later phases — that is where real cross-domain isolation lands).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from .claims import IMPLICIT_ROLES
from .legacy_role_map import LEGACY_ROLE_MAP, virtual_assignments
from services.runtime._engine_stub import EngineRemovedClass
GLOBAL_ROLES = EngineRemovedClass
ROLE_SKILL_TYPES = EngineRemovedClass

logger = logging.getLogger("agentos.authz")

_ADMIN_ROLE = "platform.admin"


@dataclass(frozen=True)
class Decision:
    """One authorization verdict + enough context for the caller's 403 message
    and for owner-role stamping (no caller re-derives role logic)."""

    allow: bool
    enforced_model: str                      # "legacy" | "parameterized"
    allowed_roles: tuple[str, ...]           # matrix composite set (403 message parity)
    legacy_allow: bool = False
    parameterized_allow: bool = False
    shadow_mismatch: bool = False
    matched_role: str | None = None          # first composite role that satisfied legacy


def _matrix_roles(permission_key: str) -> tuple[str, ...]:
    """Allowed composite roles for a permission — DB override → code default
    (fail-safe DENY, identical to the pre-existing ``require_permission`` path)."""
    from services.runtime.rbac_permissions_store import get_roles

    return tuple(get_roles(permission_key))


def principal_pairs(p) -> set[tuple[str, str]]:
    """THE (domain, skill_type) scope of a principal: virtual assignments translated
    from the JWT's composite roles ∪ the real ``user_domain_assignments`` rows of its
    tenant (none without a tenant). The one source the evaluator and every caller that
    asks "which domains is this person in / a lead of" read (spec platform-feedback
    AD-32) — never a second role→domain table."""
    pairs = virtual_assignments(p.roles)
    tenant_id = getattr(p, "tenant_id", None)
    if tenant_id:
        from services.runtime.user_domain_assignments_store import assigned_pairs

        pairs = pairs | assigned_pairs(p.username, tenant_id)
    return pairs


def _parameterized_allow(p, allowed_roles: tuple[str, ...],
                         domain_ctx: str | None) -> bool:
    """The new-model verdict.

    The matrix's allowed set is read in BOTH vocabularies:

      * composite entries (``finance.operator``) → the EXACT (domain, skill_type)
        pair via the legacy map. A composite grant has always meant "operator OF
        finance" — deriving the skill_type without its domain would silently
        widen it to every domain (caught by the shadow parity tests:
        ``finance.bank_ops`` ↛ ``metrics.read``).
      * bare skill_type entries (``operator`` — the post-cutover P3 vocabulary)
        → domain-WILDCARD: any assignment at that rank passes (per-domain
        narrowing then comes from ``domain_ctx`` / per-domain overrides).

    One matrix, no second source of truth to drift."""
    # Global admin: allowed exactly when the matrix says so (admin-floor parity).
    if _ADMIN_ROLE in p.roles and _ADMIN_ROLE in allowed_roles:
        return True
    # Implicit roles (tenant.member, spec v3-identity-access-layer D-1) are
    # domain-less like the global admin: no (domain, skill_type) scope, allowed
    # exactly when the matrix names them — so the baseline never shadow-mismatches.
    if any(r in p.roles and r in allowed_roles for r in IMPLICIT_ROLES):
        return True

    allowed_pairs: set[tuple[str, str]] = set()
    allowed_skill_types: set[str] = set()
    for r in allowed_roles:
        pair = LEGACY_ROLE_MAP.get(r)
        if pair is not None:
            allowed_pairs.add(pair)
        elif r in ROLE_SKILL_TYPES:
            allowed_skill_types.add(r)
    if not allowed_pairs and not allowed_skill_types:
        return False  # admin-only permission and principal is not admin

    pairs = principal_pairs(p)

    def _matches(dom: str, arch: str) -> bool:
        return (dom, arch) in allowed_pairs or arch in allowed_skill_types

    if domain_ctx is None:
        return any(_matches(dom, arch) for dom, arch in pairs)
    return any(dom == domain_ctx and _matches(dom, arch) for dom, arch in pairs)


def authorize(p, permission_key: str, domain_ctx: str | None = None,
              *, _telemetry: bool = True) -> Decision:
    """Evaluate ``permission_key`` for principal ``p`` under BOTH models, emit
    shadow telemetry, and return the per-tenant-flag-enforced verdict.

    ``_telemetry=False`` is for AGGREGATION callers (``capabilities_for`` runs
    every permission per /auth/me poll) — without it each /me would add ~90
    decision increments and re-log every mismatch, drowning the shadow gate
    signal in capability sweeps instead of real enforcement decisions."""
    allowed = _matrix_roles(permission_key)
    legacy = p.has_any(list(allowed))
    matched = next((r for r in allowed if r in p.roles), None) if legacy else None

    # Service principals: worker↔session binding scopes them, not domain
    # assignments — the parameterized model mirrors legacy (never diverges).
    if getattr(p, "is_service", False):
        parameterized = legacy
    else:
        parameterized = _parameterized_allow(p, allowed, domain_ctx)

    tenant_id = getattr(p, "tenant_id", None)
    mismatch = parameterized != legacy
    if _telemetry:
        _emit_telemetry(p, permission_key, tenant_id, legacy, parameterized,
                        mismatch, domain_ctx)

    from services.api.config.flags import rbac_parameterized_enabled

    use_new = rbac_parameterized_enabled(tenant_id=tenant_id)
    return Decision(
        allow=parameterized if use_new else legacy,
        enforced_model="parameterized" if use_new else "legacy",
        allowed_roles=allowed,
        legacy_allow=legacy,
        parameterized_allow=parameterized,
        shadow_mismatch=mismatch,
        matched_role=matched,
    )


# One WARNING per distinct mismatch shape per process — repeats are counted by
# the metric, not re-logged (a steady-state assigned user would otherwise emit
# the same line on every request). Bounded so a pathological label spread can
# never grow memory unbounded; on overflow we just log every time again.
_LOGGED_MISMATCHES: set[tuple] = set()
_LOGGED_MISMATCHES_CAP = 4096


def _emit_telemetry(p, permission_key: str, tenant_id: str | None,
                    legacy: bool, parameterized: bool, mismatch: bool,
                    domain_ctx: str | None) -> None:
    """Metric + structured log — best-effort, never blocks the decision."""
    try:
        from .authz_metrics import AUTHZ_DECISIONS, AUTHZ_SHADOW_DISCREPANCY

        AUTHZ_DECISIONS.labels(permission=permission_key, model="legacy",
                               allow=str(legacy).lower()).inc()
        AUTHZ_DECISIONS.labels(permission=permission_key, model="parameterized",
                               allow=str(parameterized).lower()).inc()
        if mismatch:
            AUTHZ_SHADOW_DISCREPANCY.labels(
                permission=permission_key, tenant=tenant_id or "none",
                legacy_allow=str(legacy).lower()).inc()
    except Exception:  # noqa: BLE001 - telemetry must never break authz
        pass
    if mismatch:
        # Username goes to the LOG (triage), never to metric labels (cardinality).
        key = (getattr(p, "username", "?"), permission_key, domain_ctx,
               legacy, parameterized)
        if key not in _LOGGED_MISMATCHES:
            if len(_LOGGED_MISMATCHES) < _LOGGED_MISMATCHES_CAP:
                _LOGGED_MISMATCHES.add(key)
            logger.warning(
                "authz shadow mismatch: user=%s permission=%s domain_ctx=%s "
                "legacy=%s parameterized=%s roles=%s",
                getattr(p, "username", "?"), permission_key, domain_ctx,
                legacy, parameterized, list(getattr(p, "roles", [])))


def first_matching_role(p, priority: tuple[str, ...]) -> str | None:
    """Shared owner-role inference (P1 — replaces the duplicated priority loops
    in ``routes_inbox._inbox_owner_role`` / ``routes_builder._infer_owner_role``):
    the FIRST role in ``priority`` order the principal holds, else None. Pure
    role-membership lookup, no permission semantics."""
    return next((r for r in priority if r in p.roles), None)


def capabilities_for(p) -> list[str]:
    """Permission keys the principal currently holds under the ENFORCED model —
    powers ``GET /me`` ``capabilities`` so the FE asks ``can(permission)`` instead
    of matching role strings (spec R-07). Sorted for stable output."""
    from .permissions import PERMISSIONS

    # _telemetry=False: a capabilities sweep is not an enforcement decision —
    # it must not inflate the decision counters or re-log mismatches per poll.
    return sorted(k for k in PERMISSIONS
                  if authorize(p, k, _telemetry=False).allow)


# Roles that may never be silently dropped from telemetry comparisons: the map
# must translate every non-global VALID_ROLES member, or the parameterized model
# would deny scope the legacy model grants and flood the shadow metric. Asserted
# at import so a future role addition without a map entry fails the boot, not
# the dashboards.
def _assert_map_covers_valid_roles() -> None:
    from . import VALID_ROLES

    if isinstance(GLOBAL_ROLES, type):
        return  # engine stubbed (donor skeleton): registry absent, nothing to validate

    unmapped = [r for r in VALID_ROLES
                if r not in GLOBAL_ROLES and r not in LEGACY_ROLE_MAP]
    if unmapped:
        raise ValueError(
            "legacy_role_map must cover every non-global VALID_ROLES member; "
            f"missing: {unmapped}")


_assert_map_covers_valid_roles()
