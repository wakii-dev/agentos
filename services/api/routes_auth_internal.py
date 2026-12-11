"""BFF login guard — ``/internal/bff/login/{check,audit}`` (TD-0801, B decision 2026-10-21).

Since fix/v3-login-single-client the BFF runs the password (ROPC) grant itself with its
own OIDC client, so core no longer sees password logins. Core stays the AUTHORITY for
the two things it owned on that path, through these two server-to-server calls:

* ``check``  — BEFORE the grant: the same per-username + route-wide throttle as core
  ``/auth/login`` (``routes_auth.throttle_login``: one bucket for both doors). 200
  ``{"allowed": true}`` or 429 + ``Retry-After``.
* ``audit``  — AFTER the grant: one ``login`` / ``login_failed`` row
  (``routes_auth.record_login``), with the end user's IP + User-Agent header as the BFF saw
  them and, on failure, a reason CLASS from a closed enum (no secret, no IdP text).
  A store fault is NOT swallowed here (500): the BFF refuses a login it could not audit.

Internal only: bearer ``AGENTOS_BFF_INTERNAL_TOKEN`` (``verify_bff_token``, fail closed),
denied at the public ingress (``agentos-api`` chart ``ingress-internal-deny.yaml``) and
never proxied by the BFF's ``/bff/api`` (``proxy.ts`` ``DENIED_CORE_PATHS``).

``session/refresh-token`` (#2207, spec ``item-actor-sso-token-refresh`` option A) — AFTER an
SSO sign-in the BFF hands core the access + refresh token of that sign-in. Core verifies the
access token on the SAME path as every bearer (``auth.current_principal``) and, for an SSO
sign-in of a tenant member, keeps the refresh token per (tenant, person) in the vault
(``mcp_actor_token_refresh.store_refresh_token``) so an ``item_actor_sso`` step can keep
that person's bearer fresh for as long as their SSO session lives. 204 either way (a
password sign-in stores nothing); a token value is never logged.

#3070 — the handoff is also the ONE moment a NEW company sign-in is known to core, so once
the refresh token IS stored it resumes that person's steps parked because the gateway could
not use their company sign-in (``wait_cause = broker_token``;
``routes_sessions_resume.resume_company_sign_in_waits``). Store first, resume after: the
resumed step mints its bearer from this sign-in. ``GET /auth/me`` no longer resumes those
waits (a Portal reload presents a bearer of the SAME session and only burned a login wait).
"""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from .auth import current_principal, verify_bff_token
from .routes_auth import record_login, throttle_login

logger = logging.getLogger("agentos.api.routes_auth_internal")

router = APIRouter(tags=["internal"])

#: Failure classes the BFF may report — mirrors the BFF's login responses
#: (``authRoutes.ts``). Closed enum: free text from the IdP never reaches the audit row.
LoginFailureReason = Literal[
    "invalid_credentials", "no_tenant", "login_misconfigured",
    "idp_unavailable", "profile_unavailable",
]

#: Upper bounds on attacker-influenced strings that land in an audit row.
_USERNAME_MAX = 256
_USER_AGENT_MAX = 512
_CLIENT_IP_MAX = 64


class LoginCheckBody(BaseModel):
    username: str = Field(min_length=1, max_length=_USERNAME_MAX)


class LoginAuditBody(BaseModel):
    username: str = Field(min_length=1, max_length=_USERNAME_MAX)
    outcome: Literal["success", "failure"]
    reason: LoginFailureReason | None = None
    client_ip: str = Field(default="", max_length=_CLIENT_IP_MAX)
    user_agent: str = Field(default="", max_length=_USER_AGENT_MAX)


@router.post("/internal/bff/login/check")
async def bff_login_check(body: LoginCheckBody,
                          _caller: dict = Depends(verify_bff_token)) -> dict:
    throttle_login(body.username)
    return {"allowed": True}


@router.post("/internal/bff/login/audit")
async def bff_login_audit(body: LoginAuditBody,
                          _caller: dict = Depends(verify_bff_token)) -> dict:
    if body.outcome == "failure" and body.reason is None:
        raise HTTPException(422, "reason is required when outcome=failure")
    record_login(body.username, client_ip=body.client_ip, user_agent=body.user_agent,
                 failure_reason=body.reason if body.outcome == "failure" else None)
    return {"recorded": True}


#: Upper bound of a JWT the BFF may hand over (a Keycloak token is ~1–3 KB).
_TOKEN_MAX = 16384


class RefreshTokenHandoffBody(BaseModel):
    access_token: str = Field(min_length=1, max_length=_TOKEN_MAX, repr=False)
    refresh_token: str = Field(min_length=1, max_length=_TOKEN_MAX, repr=False)


@router.post("/internal/bff/session/refresh-token", status_code=204)
async def bff_session_refresh_token(body: RefreshTokenHandoffBody, request: Request,
                                    _caller: dict = Depends(verify_bff_token)) -> Response:
    # The canonical bearer check (signature, issuer, audience, claims→Principal): an
    # invalid / expired access token is a 401 here, exactly as on every other route.
    principal = current_principal(
        request, HTTPAuthorizationCredentials(scheme="Bearer", credentials=body.access_token))
    if principal.is_service or not principal.identity_provider or not principal.tenant_id:
        return Response(status_code=204)  # password / service / no-tenant sign-in: nothing kept
    from ..runtime.tools.mcp_actor_subject import actor_subject
    from ..runtime.tools.mcp_actor_token_refresh import store_refresh_token
    from ..runtime.tools.mcp_client_hub import McpCallError
    from .routes_sessions import _get_vault

    try:
        person = actor_subject(principal.username)
    except McpCallError as exc:  # the directory could not answer (an email-shaped username)
        raise HTTPException(503, "directory unavailable") from exc
    try:
        stored = store_refresh_token(_get_vault(), tenant_id=principal.tenant_id,
                                     person=person, refresh_token=body.refresh_token)
    except ValueError as exc:
        raise HTTPException(422, "refresh token not storable") from exc
    if not stored:  # already expired: nothing kept, so nothing to resume with
        return Response(status_code=204)
    logger.info("refresh token kept for item_actor_sso (tenant=%s)", principal.tenant_id)
    # #3070: a new company sign-in is what a ``broker_token`` wait waits for. Best-effort —
    # the sign-in and the stored token stand whatever happens to the resume.
    from .routes_auth import _get_store
    from .routes_sessions_resume import resume_company_sign_in_waits
    try:
        await resume_company_sign_in_waits(
            _get_store(), tenant_id=principal.tenant_id, actor=person,
            token=body.access_token, refresh_token=body.refresh_token)
    except Exception as exc:  # noqa: BLE001 - never fail the handoff (the sign-in stands)
        logger.warning("company sign-in resume skipped (%s)", type(exc).__name__)
    return Response(status_code=204)
