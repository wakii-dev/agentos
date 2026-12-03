"""Authentication.

When AGENTOS_DEV_AUTH=1 (default for tests/dev): issue HS256 dev tokens from
seeded users via POST /auth/login.

When AGENTOS_DEV_AUTH=0 (prod): validate Bearer JWT against Keycloak JWKS
(``settings.keycloak_jwks_url``), issuer (``settings.keycloak_issuer``).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

# Claim extraction (TD-0254 carve-out) — re-exported: ``_extract_roles`` / ``_derive_chain``
# are imported from here by tests and the WebSocket authenticators.
from .auth_claims import (  # noqa: F401  (re-export — historical import path)
    _CHAIN_GROUP_PREFIX,
    IMPLICIT_ROLES,
    TENANT_MEMBER_ROLE,
    _derive_baseline_roles,
    _derive_chain,
    _derive_kb_level_roles,
    _extract_departments,
    _extract_roles,
    _principal_kind,
)
from .auth_keycloak import keycloak_profile_grant as _grant
from .config import DEV_AUTH, JWT_DEV_SECRET, KEYCLOAK_AUDIENCE, settings
from .errors import permission_denied


# Closed-set role inventory — ADR-0006 §Decision item 1.
# This MUST be the authoritative source: every role string accepted by
# every role in the permission defaults is validated against this set at import
# (``permissions._assert_defaults_valid``); permission keys are validated by
# ``require_permission``. The Keycloak realm export (``infra/keycloak/realm-export.json``) MUST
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
    # as a worker ``owner_role`` but were missing here — a permission default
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
    # ``marketing.approver`` decides marketing approvals that are not a publish — first
    # MKT-03 (pack mkt-m1-store-profile: MKT Ops confirms a store-profile change before
    # the L3 write). Same role as ``ams.approver`` for AMS (GitLab #2209).
    "marketing.approver",
    # Domain-pack onboarding — AMS pack (spec ``docs/specs/approver-executor-split.html``
    # R-7 / D-5). Code half of ``services/runtime/domain_packs/builtin/ams.json``;
    # mirrored in BOTH Keycloak realm files (drift test asserts realm == VALID_ROLES).
    # ``ams.approver`` decides AMS approvals; ``ams.lead`` owns the AMS workflows (the
    # executor account whose bound credentials run the gated steps).
    "ams.lead",
    "ams.operator",
    "ams.approver",
    "ams.auditor",
    # KB document / FAQ lifecycle (spec ``docs/specs/kb-doc-faq-lifecycle.html`` D-3/D-5):
    # the TWO approval levels every department's KB chain uses — level 1 "Nhân viên
    # soạn" and level 2 "Trưởng bộ phận". Department-agnostic on purpose: WHICH
    # department a holder acts for comes from the token (ADR-0097: ``kb/<dept>/<level>``
    # groups, else roles × the ``departments`` claim), never a role name.
    # ``hr.operator`` / ``hr.lead`` keep their KB rights (converged equivalently).
    # Mirrored in BOTH Keycloak realm files (drift test asserts realm == VALID_ROLES).
    "kb.author",
    "kb.lead",
}) | IMPLICIT_ROLES
# ``IMPLICIT_ROLES`` (``tenant.member``, spec v3-identity-access-layer D-1) are role
# IDENTITIES like the rest — the matrix grants permissions to them through the same
# store — but they are server-derived (never a Keycloak role, never read from a
# token) and excluded from ``_ALL_ROLES`` / open-to-all (D-2). Realm files carry
# ``VALID_ROLES − IMPLICIT_ROLES``. Defined in ``auth_claims`` (no import cycle) and
# re-exported here: ``services.api.auth.IMPLICIT_ROLES`` is the public contract.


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
    # Alias of the brokered IdP this session signed in through (spec v3-sso-login R-5):
    # the Keycloak session note ``identity_provider`` mapped into the access token.
    # None for password / service / dev tokens. Never an authz input; its one gate use is
    # readiness — a run that forwards the bearer to a company system needs an SSO sign-in
    # (``runtime/tools/mcp_requester_identity``), refused with the fix named.
    identity_provider: str | None = None
    # OAuth scopes of the verified token (``scope`` claim, space-separated). Never a role;
    # read only by doors that admit an optional client scope (kb-learning-loop R-3 replay).
    scopes: tuple[str, ...] = ()
    # Company employee code of this person (``employee_code`` claim: the realm's IdP mapper
    # imports it from the company SSO at each login). Never an authz input; read only to
    # stamp the run's server-owned ``_initiator_employee_code`` (spec hr-07-fptshop AD-22).
    # None when absent (local / service / dev tokens).
    employee_code: str | None = None

    def has_any(self, roles: list[str]) -> bool:
        return any(r in self.roles for r in roles)

    @property
    def is_service(self) -> bool:
        return self.kind == "service"

    @property
    def is_admin(self) -> bool:
        return "platform.admin" in self.roles

    @property
    def kb_claims(self):
        """This identity's token claims for the KB lifecycle doors (ADR-0097): iterates as
        ``roles`` and carries ``groups`` + ``departments`` to ``department_access``."""
        from services.runtime.knowledge.kb_claims import claims_of

        return claims_of(self)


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


# ``_grant`` (Keycloak grant → the ONE login/refresh response shape) lives in
# ``auth_keycloak.keycloak_profile_grant`` next to the transport it wraps (TD-0254).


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


def _refuse_reserved_username(username: str) -> None:
    """``seed:<name>`` is the in-process KB seed actor (``department_access.is_system_actor``
    skips department scope) and ``kb-replay:<tenant>`` the regression-replay actor (never
    filed as unanswered) — an IdP identity may never carry either: 401, fail closed."""
    from services.runtime.knowledge.department_access import SYSTEM_ACTOR_PREFIX
    from services.runtime.knowledge.kb_regression_identity import REPLAY_ACTOR_PREFIX

    if username.startswith((SYSTEM_ACTOR_PREFIX, REPLAY_ACTOR_PREFIX)):
        raise HTTPException(401, "reserved username")


def principal_from_claims(claims: dict) -> "Principal":
    """The ONE canonical claims→Principal mapping — used by EVERY auth entry point
    (HTTP ``current_principal`` / ``current_principal_or_token`` + all WebSocket
    authenticators). Centralizes the shared-realm role + tenant + kind extraction so
    a realm/role-model change is made in exactly ONE place. (The ho-agentos→ain-dev
    migration originally broke recording precisely because this logic was duplicated
    across 3 sites and only 1 was updated — see docs/_handoff/keycloak-ain-realm-migration.md §9.)"""
    kind, worker_id = _principal_kind(claims)
    # Explicit app roles from the token (implicit ones stripped) + the server-derived
    # baseline (R-1): tenant.member iff human with exactly one /chains/<t> group.
    roles = _extract_roles(claims)
    roles += [r for r in _derive_baseline_roles(claims, kind) if r not in roles]
    roles += [r for r in _derive_kb_level_roles(claims) if r not in roles]   # ADR-0097
    username = claims.get("preferred_username") or claims.get("sub", "unknown")
    _refuse_reserved_username(str(username))
    return Principal(
        username=username,
        email=claims.get("email", ""),
        name=claims.get("name", ""),
        roles=roles,
        groups=list(claims.get("groups", []) or []),
        kind=kind,
        worker_id=worker_id,
        tenant_id=_derive_chain(claims),
        departments=_extract_departments(claims),
        identity_provider=(claims.get("identity_provider") or None)
        if isinstance(claims.get("identity_provider"), str) else None,
        scopes=tuple(str(claims.get("scope") or "").split()),
        employee_code=(str(claims["employee_code"]).strip() or None)
        if isinstance(claims.get("employee_code"), (str, int)) else None,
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
    the whole API boot rather than silently 403-ing in prod.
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
        # (DB override → code default, fail-safe DENY) and the same 403 problem.
        from .authz_evaluator import authorize
        decision = authorize(p, permission_key)
        if not decision.allow:
            # Canonical PERMISSION_DENIED problem + ``permission`` (T-5b) — no role list.
            raise permission_denied(permission_key)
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


# Internal shared-secret doors (browser-worker callbacks, Edge Gateway) — carved out for
# TD-0254 and split per caller for TD-0521. Re-exported: routes import them from here.
from .auth_internal import (  # noqa: E402,F401
    verify_bff_token,
    verify_edge_token,
    verify_internal_token,
)
