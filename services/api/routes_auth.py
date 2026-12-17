"""Auth — /auth/login, /auth/refresh, /auth/providers, /auth/me routes.

Extracted from app.py (P7a, mechanical behavior-preserving move). The trivial
liveness probes /health + /healthz stay in app.py. The store is resolved lazily
via ``app.get_store`` so test monkeypatching of the singleton is honoured.
"""
from __future__ import annotations

import hashlib
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel

from . import auth as _auth
from .auth import Principal, bearer, current_principal, login, refresh
from .config import settings
from .config_infra import get_keycloak_idp_aliases, get_trust_proxy_hops
from .rate_limit_redis import limiter

#: Pre-auth throttle on the two credential-exchange routes (TD-0567), on the ONE shared
#: quota component (``rate_limit_redis``: Redis fixed window shared by every replica,
#: per-pod fallback when Redis is down). The "user" bucket is the guessed credential's
#: owner: per USERNAME on login (online password guessing against one account, from any
#: number of IPs), per refresh-token DIGEST on refresh (the raw token never becomes a
#: key). The "tenant" bucket is a route-wide ceiling that caps the ROPC load this API
#: can push onto Keycloak; it sits far above the legitimate peak (25k staff signing in
#: within an hour; the BFF renews each web session about every 4 minutes).
_LOGIN_PER_USERNAME_RPM = 10
_LOGIN_ROUTE_RPM = 6000
_REFRESH_PER_TOKEN_RPM = 10
_REFRESH_ROUTE_RPM = 60000

logger = logging.getLogger("agentos.api")

router = APIRouter(tags=["auth"])

#: OpenAPI "no security requirement" — the explicit marker that a route is PUBLIC
#: (pre-auth by definition). Every other route carries an auth dependency.
PUBLIC_ROUTE = {"security": []}


def validate_auth_config() -> None:
    """Boot-time fail-loud (spec v3-sso-login R-2/R-8): a malformed
    ``AGENTOS_KEYCLOAK_IDP_ALIASES`` raises HERE, at import, so the API never starts
    serving a login page from a silently-empty provider seed. Same for a malformed
    ``AGENTOS_TRUST_PROXY_HOPS`` (spec prod-istio-routing T-3): read per login inside the
    non-fatal audit block it would only drop audit rows, never stop the API."""
    get_keycloak_idp_aliases()
    get_trust_proxy_hops()


validate_auth_config()


def _get_store():
    from .app import get_store
    return get_store()


class LoginRequest(BaseModel):
    username: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


def _ident_digest(value: str) -> str:
    """Fixed-size bucket id for a client-supplied credential half (username / refresh
    token). The raw value never becomes a quota key: an unbounded, attacker-chosen
    string would otherwise be written into Redis (or the per-pod fallback map) once
    per request — and a refresh token must not sit in a key at all."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]


def _throttle(route: str, ident: str, per_ident_rpm: int, route_rpm: int) -> None:
    """429 + ``Retry-After`` once ``ident`` (or the whole route) exceeds its window.

    Applies to the Keycloak (ROPC) authenticator only. Dev auth (refused outside the
    development tiers by ``config_environments.dev_auth_allowed``) signs seeded demo
    users whose passwords are public, so there is nothing to guess — and the test
    harness logs the same seed users in hundreds of times a minute.
    """
    if _auth.DEV_AUTH:
        return
    decision = limiter().check(
        f"__auth_{route}__", ident, user_rpm=per_ident_rpm, tenant_rpm=route_rpm,
    )
    if not decision.allowed:
        raise HTTPException(
            status_code=429,
            detail={"error": "RATE_LIMITED", "scope": decision.scope,
                    "retry_after": decision.retry_after},
            headers={"Retry-After": str(decision.retry_after)},
        )


def throttle_login(username: str) -> None:
    """The ONE per-username + route-wide password-login throttle (TD-0567). Shared by
    core ``/auth/login`` and the BFF's pre-grant check (``routes_auth_internal``,
    TD-0801), so a password guessed through either door draws on the same bucket."""
    _throttle("login", _ident_digest(username.strip().lower()),
              _LOGIN_PER_USERNAME_RPM, _LOGIN_ROUTE_RPM)


#: Audit event types of a password login. ``login`` predates TD-0801 (success only);
#: ``login_failed`` is written for the BFF's rejected attempts, carrying a reason CLASS
#: (never the password, never the IdP's error text).
LOGIN_EVENT_OK = "login"
LOGIN_EVENT_FAILED = "login_failed"


def record_login(actor: str, *, client_ip: str, user_agent: str,
                 failure_reason: str | None = None) -> None:
    """The ONE login audit row writer. Raises on a store fault — callers decide whether
    that is fatal (core ``/auth/login`` keeps it non-fatal; the BFF guard fails closed)."""
    payload: dict = {"client_ip": client_ip, "user_agent": user_agent}
    if failure_reason is not None:
        payload["reason"] = failure_reason
    _get_store().audit(actor=actor,
                       event_type=LOGIN_EVENT_OK if failure_reason is None else LOGIN_EVENT_FAILED,
                       payload=payload)


def client_ip_from_forwarded(xff: str, peer: str, hops: int | None) -> str:
    """Client IP of a request behind ``hops`` trusted reverse proxies — the SAME rule as
    the BFF's Fastify ``trustProxy`` hop function (``services/bff/src/clientIp.ts``).

    The chain is ``XFF entries… + peer`` (the socket address). Each trusted hop vouches
    for the address to its left; the client is the first untrusted one. So with ``hops``
    = N the answer is the N-th XFF entry from the right (an Envoy edge APPENDS, so a
    client-forged prefix is never reached); ``0`` = the peer; fewer entries than hops =
    the leftmost. ``None`` = legacy rule (leftmost entry, ingress-nginx overwrote XFF).
    """
    entries = [part.strip() for part in xff.split(",") if part.strip()]
    if hops is None:
        return entries[0] if entries else peer
    if hops == 0 or not entries:
        return peer
    return entries[max(len(entries) - hops, 0)]


@router.post("/auth/login")
async def auth_login(req: LoginRequest, request: Request) -> dict:
    throttle_login(req.username)
    result = login(req.username, req.password)
    # Outside the non-fatal block: config errors are boot errors (validate_auth_config).
    client_ip = client_ip_from_forwarded(
        request.headers.get("x-forwarded-for", ""),
        request.client.host if request.client else "",
        get_trust_proxy_hops())
    try:
        record_login(req.username, client_ip=client_ip,
                     user_agent=request.headers.get("user-agent", ""))
    except Exception:
        logger.exception("login audit insert failed (non-fatal)")
    return result


@router.post("/auth/refresh")
async def auth_refresh(req: RefreshRequest) -> dict:
    """Renew the access token of a web session (TD-0436 / O-6).

    Pre-auth like ``/auth/login`` on purpose: the refresh token IS the
    credential, and the access token it replaces may already be expired — so
    requiring a valid Bearer here would make the endpoint useless exactly when
    it is needed. Keycloak is the one that validates it (same client that
    issued it); a rejected token comes back as an opaque 401.

    Called ONLY by the BFF, server-to-server, with the refresh token kept in
    its session record — the browser never holds one (ADR-0068 §1), and the
    ``/api/*`` proxy refuses to forward this path (``proxy.ts``
    ``DENIED_CORE_PATHS``) so no token-bearing response can reach a browser.

    No audit row: at ~one renewal per 4 minutes per user it would bury the
    login trail this table exists for, and the ``login`` that started the chain
    is already audited.
    """
    _throttle("refresh", _ident_digest(req.refresh_token),
              _REFRESH_PER_TOKEN_RPM, _REFRESH_ROUTE_RPM)
    return refresh(req.refresh_token)


@router.get("/auth/providers", openapi_extra=PUBLIC_ROUTE)
async def auth_providers() -> dict:
    """PUBLIC — the login page needs it before any session exists (spec v3-sso-login
    R-2/R-8). ``providers`` = the ENABLED SSO identity providers, ordered, as
    ``{alias, label}``; the BFF uses the same list as its ``kc_idp_hint`` allow-list.
    ``authority`` = the realm issuer the API verifies (``iss``), so the BFF can check it
    talks to the same realm. Carries no secret: issuer and IdP aliases are public, and
    disabled entries / audit fields never leave ``sso_provider_store.enabled_providers``.
    ``tenant_hints`` = ``{alias: code}`` of enabled providers carrying the company IdP's
    tenant code (R-9): the BFF sends it as the ``tenantId`` cookie when that button is
    pressed. Not a secret — every visitor pressing the button receives it anyway. It sits
    at the ROOT, not in each ``providers[]`` item: released Cowork builds parse an item
    with ``deny_unknown_fields``."""
    from ..runtime.sso_provider_store import enabled_providers, enabled_tenant_hints

    store = _get_store()
    return {"authority": settings.keycloak_issuer,
            "providers": enabled_providers(store),
            "tenant_hints": enabled_tenant_hints(store)}


@router.get("/auth/me")
async def auth_me(p: Principal = Depends(current_principal),
                  creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    # role-parameterization P0 (spec R-07): `capabilities` = permission keys the
    # principal holds under the ENFORCED authz model, server-computed — the FE
    # migrates from matching role strings to can(permission). Fail-safe: an
    # evaluator fault degrades to an empty list (FE falls back to role checks
    # until P3), never a 500 on the login path.
    try:
        from .authz_evaluator import capabilities_for
        capabilities = capabilities_for(p)
    except Exception:  # noqa: BLE001 - /me must keep working during partial outages
        logger.exception("capabilities_for failed (non-fatal, returning [])")
        capabilities = []
    from .routes_admin_pack_tables import PACK_TABLE_EDIT_CAPABILITY, can_edit_pack_tables

    try:
        if "admin_flags.manage" in capabilities or can_edit_pack_tables(p):
            capabilities = sorted([*capabilities, PACK_TABLE_EDIT_CAPABILITY])
    except Exception:  # noqa: BLE001 - keep the RBAC capabilities during a table lookup outage
        logger.exception("pack table capability lookup failed")
    # spec v3-sso-login R-5: ``tenant_id`` = the server-derived tenant (None when the
    # identity has none — the BFF maps that to "chưa được gán đơn vị"); ``identity_provider``
    # = brokered IdP alias of this session (None for password sign-in).
    # mcp-aegis-jira-confluence P1-1: a sign-in (the BFF fetches this profile with the fresh
    # token) resumes the steps parked on THIS person's expired session. Never fatal.
    token = getattr(creds, "credentials", None)
    if token and p.tenant_id:
        from .routes_sessions_resume import resume_session_waits
        try:
            await resume_session_waits(_get_store(), tenant_id=p.tenant_id,
                                       actor=p.username, token=token)
        except Exception as exc:  # noqa: BLE001 - /me must keep working (see above)
            logger.warning("session-wait resume skipped (%s)", type(exc).__name__)
    return {"username": p.username, "email": p.email, "name": p.name,
            "roles": p.roles, "groups": p.groups, "capabilities": capabilities,
            "tenant_id": p.tenant_id, "identity_provider": p.identity_provider}


@router.post("/auth/company-sign-in")
async def company_sign_in(p: Principal = Depends(current_principal),
                          creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    """The caller JUST signed in with the company account through a client of their own (#3310).

    Runs of theirs that wait for a sign-in go on from the step that stopped.
    The Portal tells core the same through the BFF (``/internal/bff/session/refresh-token``);
    Cowork signs in with Keycloak directly, and a bearer does not say whether it comes from a
    new sign-in (no ``auth_time``, and the session id may be an old one). So the client says
    it, once, after the code exchange. It can only touch the caller's own waits, with the
    caller's own bearer. A password sign-in resumes nothing. No refresh token is accepted."""
    from ..runtime.tools.mcp_actor_subject import actor_subject
    from ..runtime.tools.mcp_client_hub import McpCallError
    from ..runtime.tools.mcp_person_session import bearer_claims
    from .routes_sessions_resume import resume_after_client_sign_in

    token = getattr(creds, "credentials", None)
    issued = (bearer_claims(token) or {}).get("iat")
    if (p.kind != "human" or not p.identity_provider or not p.tenant_id
            or isinstance(issued, bool) or not isinstance(issued, (int, float))):
        return {"resumed": 0}
    try:
        person = actor_subject(p.username)
    except McpCallError as exc:  # an email-shaped username the directory did not resolve
        if exc.retryable:
            raise HTTPException(503, "directory unavailable") from exc
        person = p.username  # nobody holds it: the name ``/auth/me`` resumes with
    runs = await resume_after_client_sign_in(
        _get_store(), tenant_id=p.tenant_id, actor=person, token=token,
        signed_in_at=float(issued))
    return {"resumed": len(runs)}
