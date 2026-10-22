"""Head-Office cross-tenant READ policy (T-23, spec R-19 · ADR-0062).

The holding company (tenant ``frt`` — :data:`HO_TENANT`) exists so BOD/group functions can read and
aggregate across the two retail chains. Everything about that is deliberately
narrow:

* **Read-only.** A cross-tenant grant NEVER authorises a write. ``WITH CHECK``
  keeps the home tenant (B's decision 2026-10-14): a HO identity may look at
  ``fptshop``/``long_chau`` rows but may only ever WRITE rows whose
  ``tenant_id`` is its own. :func:`assert_read_only` is the one gate that says so,
  and every mutation route calls :func:`writable_tenant` instead of trusting the
  read scope.
* **The wall between the two chains stays closed.** ``fptshop`` can never read
  ``long_chau`` and vice-versa. That is an invariant in CODE, not a row — no
  policy data can open it (:func:`allowed_read_tenants` filters the resolved
  grants through :data:`_CHAIN_WALL`).
* **Policy is DATA.** Which org-unit scopes HO may read is a row in
  ``cross_tenant_policies``, resolved per (tenant, source tenant). The in-code
  :data:`DEFAULT_POLICY` is the fallback, exactly like ``api/permissions.py``:
  DB override → code default, and a DB fault degrades to the code default, which
  is **never broader** than what is written here (fail-safe DENY).
* **Every cross-tenant access is audited.** :func:`audit_cross_tenant_read`
  writes one ``cross_tenant.read`` event through the canonical writer
  (``Store.audit``) carrying the source tenant, the scopes and the actor — R-19's
  "audit ghi tenant nguồn".

Live cross-tenant reads are additionally gated by
:data:`CROSS_TENANT_READ_ENABLED`: B's decision records that live cross-reads land
only **after RLS is enforced for real**. Until the flag is turned on, the policy
resolves, is audited and is testable, but :func:`allowed_read_tenants` returns the
caller's own tenant only — so no data crosses the wall on the strength of an
unfinished isolation layer.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Sequence

logger = logging.getLogger("agentos.workers.ho_access")

#: The head-office (holding-company) tenant slug. B's decision 2026-10-22 (TD-1208):
#: ``frt`` and the T-23 ``ho`` are ONE head office and the canonical slug is ``frt`` —
#: there is no ``ho`` tenant anywhere. The ONE owner of this literal: ``org_seed`` and
#: ``tenant_stamp`` import it (the ETL's ``etl_v2.spec.DEFAULT_TENANT`` names the same
#: tenant for the v2 carry).
HO_TENANT = "frt"

#: The two operating chains. The wall between them is closed — forever.
OPERATING_TENANTS = ("fptshop", "long_chau")

#: Who may read ACROSS tenants at all. Only the holding company; a chain tenant is
#: never a cross-tenant reader. Consulted before any policy row is even loaded.
_CHAIN_WALL: dict[str, tuple[str, ...]] = {
    HO_TENANT: OPERATING_TENANTS,
    "fptshop": (),
    "long_chau": (),
}

#: B's decision (2026-10-14): "đọc chéo live chỉ sau khi RLS enforce thật".
#: Flipping this on is a deliberate, reviewable change — not a config knob, so it
#: cannot be turned on by an env var in an environment where RLS is still absent.
#: TD-0437 — "RLS enforced for real" is NOT met yet: e.g. the intent-gateway tables
#: (``migrations/intent_gateway.py``) only ENABLE row level security, without
#: ``FORCE``, while the app connects as the table owner — so those policies are
#: declarative only. Precondition for flipping this: a non-owner runtime role +
#: ``FORCE ROW LEVEL SECURITY`` on every tenant table a cross-read can touch.
CROSS_TENANT_READ_ENABLED = False


@dataclass(frozen=True)
class CrossTenantGrant:
    """One resolved grant: what ``tenant`` may read from ``source_tenant``.

    ``org_unit_scopes`` is the curated list of org-unit slugs the grant covers;
    the sentinel ``("*",)`` means "every unit of the source tenant". ``mode`` is
    always ``"read"`` — the dataclass carries it so an audit row records the
    intent explicitly rather than implying it.
    """

    tenant: str
    source_tenant: str
    org_unit_scopes: tuple[str, ...] = field(default=("*",))
    mode: str = "read"

    def covers(self, org_unit_slug: str | None) -> bool:
        """Whether this grant covers a given org unit (``None`` → tenant-wide)."""
        if "*" in self.org_unit_scopes:
            return True
        return bool(org_unit_slug) and org_unit_slug in self.org_unit_scopes


#: The CODE DEFAULT policy — the fallback when the DB has no override and the
#: ceiling a DB override can never exceed. HO reads group-relevant scopes of both
#: chains; nothing else may read across tenants.
DEFAULT_POLICY: tuple[CrossTenantGrant, ...] = tuple(
    CrossTenantGrant(
        tenant=HO_TENANT,
        source_tenant=src,
        org_unit_scopes=("finance", "finance-accounting", "finance-tax",
                         "finance-reconciliation", "finance-reporting"),
    )
    for src in OPERATING_TENANTS
)


class CrossTenantWriteDenied(PermissionError):
    """A cross-tenant WRITE was attempted (route → 403). Never downgraded."""


def _default_grants(tenant: str) -> tuple[CrossTenantGrant, ...]:
    return tuple(g for g in DEFAULT_POLICY if g.tenant == tenant)


def resolve_grants(store: Any, tenant: str) -> tuple[CrossTenantGrant, ...]:
    """Grants for ``tenant`` — DB override → code default, FAIL-SAFE DENY.

    The DB row may only NARROW the code default: a resolved grant is dropped when
    the code default has no grant for that source tenant, and its scopes are
    intersected with the default's. So a (compromised or fat-fingered) policy row
    can never widen access beyond what is reviewed in :data:`DEFAULT_POLICY`.

    A missing table / unreadable row / malformed payload degrades to the code
    default (logged), which is the same posture as
    ``rbac_permissions_store.get_roles``.
    """
    defaults = _default_grants(tenant)
    if not defaults:
        return ()
    try:
        rows = _load_policy_rows(store, tenant)
    except Exception as exc:  # noqa: BLE001 — fail-safe: DB fault → code default
        logger.warning(
            "ho_access: cross-tenant policy read failed (%s); using the in-code "
            "default for tenant %r", exc, tenant)
        return defaults
    if not rows:
        return defaults
    by_source = {g.source_tenant: g for g in defaults}
    out: list[CrossTenantGrant] = []
    for row in rows:
        src = str(row.get("source_tenant") or "")
        base = by_source.get(src)
        if base is None:
            logger.warning(
                "ho_access: ignoring policy row %r→%r — no in-code default grants "
                "it (a DB row may only narrow, never widen)", tenant, src)
            continue
        if str(row.get("mode") or "read") != "read":
            logger.warning(
                "ho_access: ignoring policy row %r→%r with mode %r — cross-tenant "
                "access is read-only", tenant, src, row.get("mode"))
            continue
        scopes = row.get("org_unit_scopes") or []
        if isinstance(scopes, str):  # a JSONB text payload
            scopes = [scopes]
        narrowed = _intersect_scopes(base.org_unit_scopes, tuple(str(s) for s in scopes))
        if not narrowed:
            continue
        out.append(CrossTenantGrant(tenant=tenant, source_tenant=src,
                                    org_unit_scopes=narrowed))
    return tuple(out)


def _intersect_scopes(default: tuple[str, ...], override: tuple[str, ...]
                      ) -> tuple[str, ...]:
    """Scope intersection where ``("*",)`` means "all" — result ⊆ ``default``."""
    if not override:
        return default
    if "*" in default:
        return override
    if "*" in override:
        return default
    return tuple(s for s in override if s in default)


def _load_policy_rows(store: Any, tenant: str) -> list[dict[str, Any]]:
    """Read the policy override rows. Raises when the table is absent (caller
    degrades to the code default) — the INTEGRATION REQUEST ships the DDL."""
    with store._conn() as c:  # noqa: SLF001 — canonical store connection helper
        rows = store._fetchall(  # noqa: SLF001
            c,
            "SELECT tenant_id, source_tenant, org_unit_scopes, mode "
            "FROM cross_tenant_policies "
            "WHERE tenant_id = %s AND enabled = TRUE",
            (tenant,))
    return [dict(r) for r in rows]


def allowed_read_tenants(store: Any, tenant: str) -> tuple[str, ...]:
    """Tenants ``tenant`` may READ, own tenant first.

    Always contains the caller's own tenant. Cross-tenant entries are added only
    when (a) :data:`_CHAIN_WALL` allows that direction at all, (b) a grant
    resolves, and (c) :data:`CROSS_TENANT_READ_ENABLED` is on.
    """
    own = (tenant,)
    permitted = _CHAIN_WALL.get(tenant, ())
    if not permitted or not CROSS_TENANT_READ_ENABLED:
        return own
    extra = tuple(g.source_tenant for g in resolve_grants(store, tenant)
                  if g.source_tenant in permitted and g.source_tenant != tenant)
    return own + tuple(dict.fromkeys(extra))


def writable_tenant(tenant: str) -> str:
    """The ONLY tenant this caller may write to — its own (``WITH CHECK`` home).

    Mutation routes resolve the write tenant through here instead of reusing the
    read scope, so a widened read scope can never become a write scope.
    """
    return tenant


def assert_read_only(tenant: str, target_tenant: str) -> None:
    """Raise :class:`CrossTenantWriteDenied` on any write outside the home tenant."""
    if (target_tenant or "") != (tenant or ""):
        raise CrossTenantWriteDenied(
            f"tenant {tenant!r} may only read tenant {target_tenant!r}; "
            "cross-tenant access is read-only (R-19)")


def audit_cross_tenant_read(store: Any, *, tenant: str, source_tenants: Sequence[str],
                            actor: str, resource: str,
                            org_unit: str | None = None) -> None:
    """Audit ONE cross-tenant read (R-19: "audit ghi tenant nguồn").

    No-op when nothing crossed a tenant boundary (``source_tenants`` holds only
    the caller's own tenant) so the audit log stays signal, not noise.
    Best-effort: an audit fault never fails the read the caller already passed
    policy for — it is logged, and the metric below makes the gap visible.
    """
    crossed = [t for t in source_tenants if t and t != tenant]
    if not crossed:
        return
    try:
        store.audit(
            event_type="cross_tenant.read",
            actor=actor,
            tenant_id=tenant,
            payload={"source_tenants": crossed, "resource": resource,
                     "org_unit": org_unit, "mode": "read"},
        )
    except Exception as exc:  # noqa: BLE001 — audit must not break a lawful read
        logger.warning("ho_access: cross-tenant audit write failed (%s)", exc)
        _count_audit_failure()


def _count_audit_failure() -> None:
    """Increment the audit-gap counter (best-effort, never raises)."""
    try:
        from prometheus_client import Counter

        global _AUDIT_FAILURES
        if _AUDIT_FAILURES is None:
            _AUDIT_FAILURES = Counter(
                "agentos_cross_tenant_audit_failures_total",
                "Cross-tenant reads whose audit row could not be written")
        _AUDIT_FAILURES.inc()
    except Exception:  # noqa: BLE001 — metrics are never load-bearing
        pass


_AUDIT_FAILURES: Any = None


__all__ = [
    "CROSS_TENANT_READ_ENABLED", "CrossTenantGrant", "CrossTenantWriteDenied",
    "DEFAULT_POLICY", "HO_TENANT", "OPERATING_TENANTS", "allowed_read_tenants",
    "assert_read_only", "audit_cross_tenant_read", "resolve_grants",
    "writable_tenant",
]
