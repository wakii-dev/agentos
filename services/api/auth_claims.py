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

from .config import DEV_AUTH, KEYCLOAK_AUDIENCE

#: Issuer of the HS256 dev token minted by ``auth.make_dev_token``.
_DEV_ISSUER = "agentos-dev"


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
    return [r for r in out if not (r in seen or seen.add(r))]


#: Group path prefix that carries the tenant (chain) in the shared ain-* realm,
#: e.g. ``/chains/fptshop``. Provisioned by infra/keycloak/provision_ain_realm.py.
_CHAIN_GROUP_PREFIX = "/chains/"


def _is_dev_token(claims: dict) -> bool:
    """A dev token is honoured as such ONLY while DEV_AUTH is on (prod forces it off)."""
    return bool(DEV_AUTH) and claims.get("iss") == _DEV_ISSUER


def _chain_groups(claims: dict) -> set[str]:
    chains: set[str] = set()
    for g in claims.get("groups") or []:
        if isinstance(g, str) and g.startswith(_CHAIN_GROUP_PREFIX):
            tail = g[len(_CHAIN_GROUP_PREFIX):].strip("/").split("/")[0]
            if tail:
                chains.add(tail)
    return chains


def _derive_chain(claims: dict) -> str | None:
    """Resolve the tenant (chain) — a HARD isolation boundary, server-authoritative,
    FAIL-CLOSED; there is NEVER a default tenant (TD-0628, mirrors v2 ``auth.py``).

    * HUMAN token: ONLY membership of EXACTLY ONE ``/chains/<name>`` group. The
      ``chain`` claim is IGNORED — it comes from a user attribute, and a user (or a
      brokered IdP) that can write its own attributes must not pick its tenant.
    * SERVICE token / dev token (DEV_AUTH on): the server-set ``chain`` claim wins,
      else exactly one chain group.

    Zero or more-than-one chain group → ``None`` (``tenant_of`` then 403s)."""
    groups = _chain_groups(claims)
    from_group = next(iter(groups)) if len(groups) == 1 else None
    if _principal_kind(claims)[0] == "service" or _is_dev_token(claims):
        direct = claims.get("chain")
        if isinstance(direct, str) and direct.strip():
            return direct.strip()
    return from_group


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
