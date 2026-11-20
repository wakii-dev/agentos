"""Token-claim extraction — roles, tenant (chain), SSO departments and principal kind.

Carved out of ``auth.py`` (TD-0254: the module was over its 500-LOC budget). These are
pure functions over an already-VERIFIED claim dict; ``auth.principal_from_claims`` is
still the ONE claims→Principal mapping and the only caller that assembles them. They are
re-exported from ``auth`` so the historical import paths keep working.

Imports nothing from ``auth`` ⇒ no import cycle (``auth_keycloak`` uses
``_extract_roles`` for the login profile too).
"""
from __future__ import annotations

import re

from prometheus_client import Counter

from .config import DEV_AUTH, KEYCLOAK_AUDIENCE

#: Issuer of the HS256 dev token minted by ``auth.make_dev_token``.
_DEV_ISSUER = "agentos-dev"

# ── Implicit (server-derived) roles — spec v3-identity-access-layer R-1, D-1..D-3 ──
#: Baseline role of every human who belongs to exactly ONE tenant (``/chains/<t>``).
#: It IS a member of ``auth.VALID_ROLES`` (so the RBAC matrix + admin UI can grant /
#: revoke permissions to it through the ONE store) but is NEVER read from a token:
#: the server derives it from the verified chain group (:func:`_derive_baseline_roles`)
#: and strips any copy a client/realm put in the claims (:func:`_extract_roles`).
TENANT_MEMBER_ROLE = "tenant.member"
#: Every implicit role. Re-exported as ``auth.IMPLICIT_ROLES`` (the public contract):
#: excluded from ``_ALL_ROLES`` / open-to-all resolution (no over-grant, D-2), never
#: provisioned as a Keycloak client role, never placed on an admin-floor permission.
IMPLICIT_ROLES: frozenset[str] = frozenset({TENANT_MEMBER_ROLE})

#: Baseline-role derivation outcome per claims→Principal mapping (R-1 observability).
#: ``granted`` | ``no_chain`` | ``multi_chain`` | ``service``. No user labels.
BASELINE_ROLE_DERIVATIONS = Counter(
    "agentos_auth_baseline_role_total",
    "Implicit tenant.member derivation outcome per authenticated request",
    ["outcome"],
)


# ── Role + tenant-claim extraction (own-realm + shared ain-* realm ready) ─────
# Roles may arrive from THREE places depending on token source — we UNION all so
# the SAME code serves local dev, the legacy ho-agentos realm, AND the shared
# ain-* realm with zero per-env branching:
#   • dev token         → top-level ``roles``
#   • ho-agentos realm → ``realm_access.roles`` (legacy realm roles)
#   • ain-* shared realm → CLIENT roles under ``resource_access[<client>].roles``
#     (app roles are client-scoped in the shared realm, not realm roles — avoids
#      colliding with other apps' roles and polluting the shared realm).
def _extract_roles(claims: dict) -> list[str]:
    out: list[str] = []
    for src in (
        claims.get("roles"),
        (claims.get("realm_access") or {}).get("roles"),
        ((claims.get("resource_access") or {}).get(KEYCLOAK_AUDIENCE) or {}).get("roles"),
    ):
        if isinstance(src, list):
            out.extend(str(r) for r in src)
    seen: set[str] = set()
    # Implicit roles are server-derived ONLY (R-1): a token that CLAIMS one (dev
    # ``roles``, realm role, or a client role someone created by hand) gets nothing.
    return [r for r in out
            if r not in IMPLICIT_ROLES and not (r in seen or seen.add(r))]


#: Group path prefix that carries the tenant (chain) in the shared ain-* realm,
#: e.g. ``/chains/fptshop``. Provisioned by infra/keycloak/provision_ain_realm.py.
_CHAIN_GROUP_PREFIX = "/chains/"


def _is_dev_token(claims: dict) -> bool:
    """A dev token is honoured as such ONLY while DEV_AUTH is on (prod forces it off)."""
    return bool(DEV_AUTH) and claims.get("iss") == _DEV_ISSUER


def tenant_of_group_path(path: object) -> str:
    """THE ``/chains/<t>`` rule: the tenant a group path confers (first segment after
    ``/chains/``, so ``/chains/<t>/sub`` is ``t`` too); ``""`` when it is not a chain group.
    Login (:func:`_chain_groups`) and the user directory (``_admin_users_chain``) both read
    tenants through this one function, so they cannot drift (#2070)."""
    if not isinstance(path, str) or not path.startswith(_CHAIN_GROUP_PREFIX):
        return ""
    return path[len(_CHAIN_GROUP_PREFIX):].strip("/").split("/")[0]


def single_tenant(paths: object) -> str:
    """The one tenant of a set of group paths: exactly one ``/chains/<t>`` tenant ⇒ ``t``;
    zero or ≥ 2 ⇒ ``""`` (fail-closed — ambiguity never picks a tenant)."""
    tenants = {t for t in (tenant_of_group_path(p) for p in (paths or ())) if t}
    return next(iter(tenants)) if len(tenants) == 1 else ""


def _chain_groups(claims: dict) -> set[str]:
    return {t for t in (tenant_of_group_path(g) for g in claims.get("groups") or []) if t}


def _derive_chain(claims: dict) -> str | None:
    """Resolve the tenant (chain) — a HARD isolation boundary, server-authoritative,
    FAIL-CLOSED; there is NEVER a default tenant (TD-0628, mirrors v2 ``auth.py``).

    * HUMAN token: ONLY membership of EXACTLY ONE ``/chains/<name>`` group. The
      ``chain`` claim is IGNORED — it comes from a user attribute, and a user (or a
      brokered IdP) that can write its own attributes must not pick its tenant.
    * SERVICE token / dev token (DEV_AUTH on): the server-set ``chain`` claim wins,
      else exactly one chain group.

    Zero or more-than-one chain group → ``None`` (``tenant_of`` then 403s)."""
    from_group = single_tenant(claims.get("groups") or []) or None
    if _principal_kind(claims)[0] == "service" or _is_dev_token(claims):
        direct = claims.get("chain")
        if isinstance(direct, str) and direct.strip():
            return direct.strip()
    return from_group


def _derive_kb_level_roles(claims: dict) -> list[str]:
    """``kb.author`` / ``kb.lead`` earned from ``kb/<department>/<author|lead>`` groups
    (ADR-0097, ``knowledge.kb_claims``): a company IAM that grants KB levels ONLY by group
    must still pass the RBAC permission gate. WHICH department the level is for stays in
    the groups and is enforced by ``knowledge.department_access``."""
    from services.runtime.knowledge.kb_claims import derived_level_roles

    groups = claims.get("groups") or []
    return derived_level_roles(g for g in groups if isinstance(g, str))


def _derive_baseline_roles(claims: dict, kind: str) -> tuple[str, ...]:
    """The implicit roles this identity earns from its VERIFIED tenant membership
    (spec v3-identity-access-layer R-1 / D-3) — fail-closed, same group source as
    :func:`_derive_chain` (:func:`_chain_groups`).

    * ``kind == "human"`` AND exactly ONE ``/chains/<t>`` group ⇒ ``tenant.member``.
    * 0 or ≥ 2 chain groups ⇒ nothing (no tenant ⇒ no baseline; ambiguity never
      grants).
    * service tokens ⇒ nothing (scoped by worker↔session binding, not tenant).
    * the ``chain`` claim is NOT enough (a dev / attribute-sourced claim must not
      mint a role) — a dev token earns the baseline only when it carries a group.

    What the role may DO is data (RBAC matrix), not decided here."""
    if kind != "human":
        outcome, roles = "service", ()
    else:
        n = len(_chain_groups(claims))
        if n == 1:
            outcome, roles = "granted", (TENANT_MEMBER_ROLE,)
        else:
            outcome, roles = ("no_chain" if n == 0 else "multi_chain"), ()
    BASELINE_ROLE_DERIVATIONS.labels(outcome=outcome).inc()
    return roles


def _extract_departments(claims: dict) -> list[str]:
    """SSO department codes from the ``departments`` claim (ADR-0054 §3, D-20).

    Tolerant by design because the claim shape depends on the mapper the IdP
    broker is configured with: a list, or a comma/semicolon-separated string.
    Anything else yields an empty list — KB then simply has no business-unit hint
    (it never defaults a scope, so an absent claim degrades to "ask the user",
    not to a wrong answer)."""
    raw = claims.get("departments")
    if isinstance(raw, str):
        parts: list[str] = re.split(r"[,;]", raw)
    elif isinstance(raw, (list, tuple)):
        parts = [str(item) for item in raw]
    else:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        code = part.strip()
        if code and code not in seen:
            seen.add(code)
            out.append(code)
    return out


def _principal_kind(claims: dict) -> tuple[str, str | None]:
    """Classify a token as human vs service (R-03).

    The worker runtime authenticates via the Keycloak ``agentos-runtime``
    client-credentials grant; its token carries an ``worker_id`` claim (custom
    protocol mapper) and ``azp == 'agentos-runtime'``. Such tokens may only
    read sessions bound to that worker.
    """
    worker_id = claims.get("worker_id")
    azp = claims.get("azp") or claims.get("client_id") or ""
    # Stage 3I: the runtime authenticates via per-chain confidential clients
    # (agentos-runtime / agentos-runtime-<chain>) — all classified as service.
    if worker_id or azp == "agentos-runtime" or azp.startswith("agentos-runtime-"):
        return "service", worker_id
    return "human", None
