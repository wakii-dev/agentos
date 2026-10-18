"""Authentication.

When AGENTOS_DEV_AUTH=1 (default for tests/dev): issue HS256 dev tokens from
seeded users via POST /auth/login.

When AGENTOS_DEV_AUTH=0 (prod): validate Bearer JWT against Keycloak JWKS
(``settings.keycloak_jwks_url``), issuer (``settings.keycloak_issuer``).
"""
from __future__ import annotations

import re
import secrets
import time
from dataclasses import dataclass, field

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .auth_keycloak import keycloak_grant
from .config import (DEV_AUTH, JWT_DEV_SECRET, KEYCLOAK_AUDIENCE,
                     get_browser_worker_token, settings)


# Closed-set role inventory — ADR-0006 §Decision item 1.
# This MUST be the authoritative source: every role string accepted by
# ``require_role(...)`` is validated against this set at decorator-construction
# time. The Keycloak realm export (``infra/keycloak/realm-export.json``) MUST
# carry the exact same role list. Any FE permission check MUST use these exact
# strings (the legacy v2 FE's RBAC hooks did; that tree was deleted by TD-0407).
#
# Added in Wave 3 (Stream C, Option C2 — see
# ``docs/plans/rbac-sse-gap-closure-plan.html`` §2.4 + §3): ``workflow.publish``
# (cross-cutting publish permission), ``builder.finance`` /
# ``builder.tax`` (per-department template editing in Workflow Builder).
VALID_ROLES: frozenset[str] = frozenset({
    # Pre-existing closed set
    "platform.admin",
    "finance.tax_lead",
    "finance.operator",
    "finance.approver",
    "finance.auditor",
    # Wave-3 additions (Option C2)
    "workflow.publish",
    "builder.finance",
    "builder.tax",
    # SoT-migration B1 (RBAC drift reconcile): roles that exist in the Keycloak
    # realm export (``infra/keycloak/realm-export.json``) and/or are referenced
    # as a worker ``owner_role`` but were missing here — any ``require_role(...)``
    # naming one would have crashed the API at import. VALID_ROLES MUST be a
    # superset of the realm roles (the prod RBAC source of truth). See spec
    # ``docs/specs/config-sot-migration-program.html`` §2 B1.
    "hr.lead",
    "hr.operator",
    "hr.approver",
    "hr.auditor",
    # Referenced as a worker owner_role (bank_reconciliation personas) in
    # ``services/runtime/workers/bootstrap_enterprise.py``.
    "finance.bank_ops",
    # Domain-pack onboarding — LEGAL pack (spec
    # ``docs/specs/domain-pack-onboarding.html``). These are the CODE HALF of the
    # ``infra/domain_packs/legal.json`` pack: the role IDENTITIES stay in code (the
    # loader refuses to write a role to the RBAC matrix that is not here). They are
    # mirrored in BOTH Keycloak realm files (drift test asserts realm == VALID_ROLES).
    "legal.lead",
    "legal.operator",
    "legal.approver",
    "legal.auditor",
    # Domain-pack onboarding — ECOMMERCE pack (spec
    # ``docs/specs/ecommerce-domain-pack.html``). Code half of
    # ``services/runtime/domain_packs/builtin/ecommerce.json``; mirrored in BOTH
    # Keycloak realm files (drift test asserts realm == VALID_ROLES).
    "ecommerce.lead",
    "ecommerce.operator",
    "ecommerce.approver",
    "ecommerce.auditor",
    # Domain-pack onboarding — MARKETING pack (spec
    # ``docs/specs/teams-new-ai-native-redesign.html`` T-6.2). Code half of
    # ``services/runtime/domain_packs/builtin/marketing.json``; mirrored in BOTH
    # Keycloak realm files (drift test asserts realm == VALID_ROLES). These are the
    # owner_role identities of the W6 marketing personas (An Biên Tập / An Lịch Nội
    # Dung / An Đăng Bài / An Đo Tương Tác). ``marketing.publisher`` owns the
    # risky_action publish (An Đăng Bài) — the approver of the gated publish step.
    "marketing.lead",
    "marketing.editor",
    "marketing.planner",
    "marketing.publisher",
    "marketing.analyst",
})


# Dev/seed user catalog lives in ``auth_seed_users`` (pure data, extracted for
# the auth.py LOC budget); re-exported here so the historical import path
# ``from services.api.auth import SEED_USERS`` keeps working.
from .auth_seed_users import SEED_USERS  # noqa: E402


@dataclass
class Principal:
    username: str
    email: str
    name: str
    roles: list[str]
    groups: list[str]
    # R-03: distinguish human (UI) vs service (worker runtime, client-credentials)
    # principals. Service tokens carry a worker_id/workflow_id claim and are the
    # only ones allowed to read sessions bound to that worker.
    kind: str = "human"
    worker_id: str | None = None
    # Stage 3H: the tenant (chain, e.g. fptshop / long_chau) this identity
    # belongs to — the HARD isolation boundary. Sourced ONLY from the verified
    # token's `chain` claim, never the username. None for service principals
    # (they are scoped by worker↔session binding, not tenant) and for human
    # tokens that carry no chain (rejected at tenant_of()).
    tenant_id: str | None = None
    # KB applicability scope (spec kb-policy-chatbot R-17/R-18, ADR-0054 §3): the
    # SSO department codes of this identity, from the verified token's
    # ``departments`` claim. OPTIONAL and additive — every existing construction
    # site keeps working, and an absent claim yields an empty list.
    #
    # NOT the global functional `departments` catalog (routes_departments.py):
    # these are raw SSO/Inside codes which `kb_scope.source_department_codes`
    # maps to a business unit. They are an informational hint only — KB never
    # defaults a question to the asker's own business unit (that would be the
    # guess ADR-0054 forbids).
    departments: list[str] = field(default_factory=list)

    def has_any(self, roles: list[str]) -> bool:
        return any(r in self.roles for r in roles)

    @property
    def is_service(self) -> bool:
        return self.kind == "service"

    @property
    def is_admin(self) -> bool:
        return "platform.admin" in self.roles


def tenant_of(p: "Principal") -> str:
    """Resolve the tenant (chain) for a human principal — fail-closed.

    Stage 3H: tenant is a security boundary, so it comes ONLY from the verified
    identity's chain claim. A human token with no chain is rejected (403) rather
    than silently falling back to the username (the old behaviour, which made
    cross-user/admin isolation incoherent). Service principals never call this —
    they read by worker↔session binding, not tenant scope."""
    tid = getattr(p, "tenant_id", None)
    if not tid:
        raise HTTPException(403, {"error": "NO_TENANT",
                                  "message": "identity has no chain/tenant claim"})
    return tid


bearer = HTTPBearer(auto_error=False)


#: Dev-token lifetime (s), also reported as ``expires_in`` so the BFF sees ONE
#: response shape from both branches of ``login``.
DEV_TOKEN_TTL_S = 8 * 3600


def make_dev_token(username: str) -> str:
    user = SEED_USERS.get(username)
    if not user:
        raise HTTPException(401, "unknown user")
    now = int(time.time())
    claims = {
        "iss": "agentos-dev",
        "aud": KEYCLOAK_AUDIENCE,
        "sub": username,
        "preferred_username": username,
        "email": user["email"],
        "name": user["name"],
        "roles": user["roles"],
        "groups": user["groups"],
        "chain": user.get("chain"),
        # KB applicability hint (ADR-0054 §3). Seed users declare none today, so
        # this is an empty list unless a test/dev user adds `departments`.
        "departments": list(user.get("departments") or []),
        "iat": now,
        "exp": now + DEV_TOKEN_TTL_S,
    }
    return jwt.encode(claims, JWT_DEV_SECRET, algorithm="HS256")


def _grant(form: dict[str, str], denied: str) -> dict:
    """Keycloak grant → the ONE login/refresh response shape.

    ``refresh_token`` + ``expires_in`` pass THROUGH so the BFF can renew before
    expiry (TD-0436: without them a web session outlived its 5-minute token and
    ``/bff/auth/session`` said "signed in" while every data call 401'd). Both
    stay server-to-server and never reach a browser (ADR-0068 §1).
    """
    data, claims = keycloak_grant(form, denied)
    fallback = form.get("username", "")
    return {
        "access_token": data["access_token"],
        **{k: data[k] for k in ("refresh_token", "expires_in") if data.get(k)},
        "user": {
            "username": claims.get("preferred_username", fallback),
            "email": claims.get("email", ""),
            "name": claims.get("name", fallback),
            "roles": _extract_roles(claims),
            "groups": claims.get("groups", []),
        },
    }


def login(username: str, password: str) -> dict:
    # When Keycloak is configured, proxy login via ROPC so the UI gets a real
    # Keycloak token (RS256, with kid) that the API can verify via JWKS.
    if not DEV_AUTH:
        return _grant({"grant_type": "password", "username": username,
                       "password": password}, "invalid credentials")
    user = SEED_USERS.get(username)
    if not user or user["password"] != password:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid credentials")
    token = make_dev_token(username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": DEV_TOKEN_TTL_S,
        "user": {
            "username": username,
            "email": user["email"],
            "name": user["name"],
            "roles": user["roles"],
            "groups": user["groups"],
        },
    }


def refresh(refresh_token: str) -> dict:
    """Renew an access token from a refresh token (TD-0436) — same client that
    issued it, so Keycloak keeps owning the session's real lifetime.

    Dev auth has no authorization server to refresh against (its token already
    lives as long as a BFF session), so it refuses LOUDLY rather than mint a
    second kind of credential nobody validates.
    """
    if DEV_AUTH:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "refresh unsupported for dev auth")
    return _grant({"grant_type": "refresh_token",
                   "refresh_token": refresh_token}, "invalid refresh token")


def _decode_dev(token: str) -> dict:
    return jwt.decode(token, JWT_DEV_SECRET, algorithms=["HS256"],
                      audience=KEYCLOAK_AUDIENCE, options={"verify_aud": True})


# Module-level JWKS client cache (R-16 — SSO under load). PyJWKClient keeps a TTL
# cache of the whole JWK set AND refreshes it on a kid-miss, so the API does NOT
# call Keycloak per request (at 25k employees that would hammer the IdP) and a key
# rotation is still picked up immediately — between TTL expiries. We set these
# params EXPLICITLY rather than lean on library defaults so the behaviour is pinned
# and visible in code (verified against PyJWT 2.12: ``PyJWKClient.__init__`` defaults
# ``cache_jwk_set=True``/``lifespan=300`` and ``get_signing_key`` refreshes the set +
# retries once when a kid is absent). This is the ONE canonical JWKS path — no
# second/bespoke cache is layered on top (rules §13).
_JWKS_CACHE_TTL_S = 300.0  # refresh the cached JWK set at most this often (seconds)
_jwks_client = None


def _get_jwks_client():
    global _jwks_client
    if _jwks_client is None:
        from jwt import PyJWKClient
        _jwks_client = PyJWKClient(
            settings.keycloak_jwks_url,
            cache_jwk_set=True,          # cache the JWK set → no Keycloak call per request
            lifespan=_JWKS_CACHE_TTL_S,  # ... refreshed at most every 5 min
        )
    return _jwks_client


def _decode_keycloak(token: str) -> dict:
    client = _get_jwks_client()
    signing_key = client.get_signing_key_from_jwt(token).key
    return jwt.decode(
        token, signing_key, algorithms=["RS256"],
        audience=KEYCLOAK_AUDIENCE,
        issuer=settings.keycloak_issuer,
        options={"verify_aud": True, "verify_iss": True},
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
    return [r for r in out if not (r in seen or seen.add(r))]


#: Group path prefix that carries the tenant (chain) in the shared ain-* realm,
#: e.g. ``/chains/fptshop``. Provisioned by infra/keycloak/provision_ain_realm.py.
_CHAIN_GROUP_PREFIX = "/chains/"


def _derive_chain(claims: dict) -> str | None:
    """Resolve the tenant (chain) — a HARD isolation boundary, server-authoritative,
    FAIL-CLOSED. Order: an explicit ``chain`` claim (dev token / attribute mapper on
    the legacy realm) wins; otherwise membership of EXACTLY ONE ``/chains/<name>``
    group (shared ain-* realm). Zero or more-than-one chain → ``None`` (deny). There
    is NEVER a default tenant."""
    direct = claims.get("chain")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    chains: set[str] = set()
    for g in claims.get("groups") or []:
        if isinstance(g, str) and g.startswith(_CHAIN_GROUP_PREFIX):
            tail = g[len(_CHAIN_GROUP_PREFIX):].strip("/").split("/")[0]
            if tail:
                chains.add(tail)
    return next(iter(chains)) if len(chains) == 1 else None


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


def principal_from_claims(claims: dict) -> "Principal":
    """The ONE canonical claims→Principal mapping — used by EVERY auth entry point
    (HTTP ``current_principal`` / ``current_principal_or_token`` + all WebSocket
    authenticators). Centralizes the shared-realm role + tenant + kind extraction so
    a realm/role-model change is made in exactly ONE place. (The ho-agentos→ain-dev
    migration originally broke recording precisely because this logic was duplicated
    across 3 sites and only 1 was updated — see docs/_handoff/keycloak-ain-realm-migration.md §9.)"""
    kind, worker_id = _principal_kind(claims)
    return Principal(
        username=claims.get("preferred_username") or claims.get("sub", "unknown"),
        email=claims.get("email", ""),
        name=claims.get("name", ""),
        roles=_extract_roles(claims),
        groups=list(claims.get("groups", []) or []),
        kind=kind,
        worker_id=worker_id,
        tenant_id=_derive_chain(claims),
        departments=_extract_departments(claims),
    )


def current_principal(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> Principal:
    if creds is None:
        raise HTTPException(401, "missing bearer token")
    token = creds.credentials
    try:
        claims = _decode_dev(token) if DEV_AUTH else _decode_keycloak(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(401, f"invalid token: {exc}")

    return principal_from_claims(claims)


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


def current_principal_or_token(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> Principal:
    """Like ``current_principal`` but also accepts the JWT via ``?t=<token>`` query
    parameter. Use ONLY for GET endpoints that browsers may hit via direct
    ``<a href>`` clicks (downloads), where the SPA's localStorage Bearer token
    cannot be attached as an HTTP header.

    Tradeoff: token appears in URL → may be logged in nginx access log. Acceptable
    because: (1) limited to GET-only download endpoints, (2) same JWT TTL as
    Bearer (no extra exposure window), (3) presigned URLs already leak the
    object key + signature in the redirect URL so the path is not secret.
    """
    if creds is None:
        token = request.query_params.get("t")
        if not token:
            raise HTTPException(401, "missing bearer token")
    else:
        token = creds.credentials
    try:
        claims = _decode_dev(token) if DEV_AUTH else _decode_keycloak(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(401, f"invalid token: {exc}")

    return principal_from_claims(claims)


def require_role(*allowed: str):
    # Closed-set enforcement: any string passed here MUST be in VALID_ROLES.
    # Caught at decorator-construction time (module import) so a typo or a
    # legacy role name fails the whole API boot rather than silently 403-ing
    # in prod. See ADR-0006 §Decision item 1 + Wave-3 Stream-C.
    unknown = [r for r in allowed if r not in VALID_ROLES]
    if unknown:
        raise ValueError(
            f"require_role: unknown role(s) {unknown}; must be in VALID_ROLES "
            f"({sorted(VALID_ROLES)})"
        )

    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if not p.has_any(list(allowed)):
            raise HTTPException(403, f"requires one of roles: {list(allowed)}")
        return p
    return dep


def require_permission(permission_key: str):
    """FastAPI dependency: gate on a NAMED permission (config-sot P4, §3D).

    The allowed-role set is resolved at REQUEST time from the RBAC matrix
    (``rbac_permissions_store.get_roles`` → **DB override → code default**), so a
    ``platform.admin`` can re-map a permission to a different role set WITHOUT a
    redeploy — while the role IDENTITIES stay in code (``VALID_ROLES``).

    FAIL-SAFE DENY: if the DB is unavailable / the row is missing, the resolver
    returns the in-code DEFAULT tuple (``permissions.default_roles``) — never
    broader — so a DB outage degrades to exactly the originally-intended gate, and
    ``has_any`` still rejects everyone outside it (deny-by-default holds).

    The ``permission_key`` is validated against the in-code ``PERMISSIONS``
    registry HERE, at decorator-construction time (module import) — a typo fails
    the whole API boot rather than silently 403-ing in prod, mirroring
    ``require_role``'s fail-on-boot validation.
    """
    from .permissions import PERMISSIONS  # local import avoids auth↔permissions cycle
    if permission_key not in PERMISSIONS:
        raise ValueError(
            f"require_permission: unknown permission {permission_key!r}; must be "
            f"in PERMISSIONS ({sorted(PERMISSIONS)})"
        )

    def dep(p: Principal = Depends(current_principal)) -> Principal:
        # role-parameterization P0: the decision flows through the ONE dual-read
        # evaluator (legacy enforced until the per-tenant cutover flag flips; the
        # parameterized model runs in shadow + metric). Same matrix resolution
        # (DB override → code default, fail-safe DENY) and same 403 message.
        from .authz_evaluator import authorize
        decision = authorize(p, permission_key)
        if not decision.allow:
            raise HTTPException(
                403, f"requires one of roles for {permission_key!r}: "
                     f"{list(decision.allowed_roles)}")
        return p
    return dep


def require_service_principal(p: Principal = Depends(current_principal)) -> Principal:
    """FastAPI dependency: only the worker-runtime service principal (R-03).

    A service principal is a Keycloak client-credentials token from the
    ``agentos-runtime`` client (``azp == 'agentos-runtime'`` →
    ``Principal.kind == 'service'``). Human tokens are rejected.
    """
    if not p.is_service:
        raise HTTPException(403, "requires the agentos-runtime service principal")
    return p


def verify_internal_token(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict:
    """FastAPI dependency for internal callback endpoints.

    Validates ``Authorization: Bearer <token>`` against
    ``BROWSER_WORKER_INTERNAL_TOKEN`` env var. Used for browser-worker (and
    future internal worker) callbacks that must not be hit by browser
    sessions/users.

    Returns:
        dict with worker identity (``{"worker": "internal"}`` for now —
        extend if multiple internal callers ever need to be distinguished).

    Raises:
        HTTPException(401): when env var is unset/empty, or when supplied
        token does not match.
    """
    expected = get_browser_worker_token()
    if not expected:
        raise HTTPException(401, "internal token not configured")
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(401, "missing bearer token")
    # Constant-time compare (gating MR2 item A): a plain ``!=`` short-circuits on
    # the first differing byte, leaking token length/prefix via response timing.
    # ``secrets.compare_digest`` compares in time independent of the contents (it
    # also tolerates differing lengths without early-exit). Behavior is otherwise
    # identical — any mismatch (length or content) → 401.
    if not secrets.compare_digest(creds.credentials, expected):
        raise HTTPException(401, "invalid internal token")
    return {"worker": "internal"}
