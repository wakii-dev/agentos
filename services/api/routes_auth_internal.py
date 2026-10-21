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
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import verify_bff_token
from .routes_auth import record_login, throttle_login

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
