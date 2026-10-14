"""Auth — /auth/login, /auth/me routes.

Extracted from app.py (P7a, mechanical behavior-preserving move). The trivial
liveness probes /health + /healthz stay in app.py. The store is resolved lazily
via ``app.get_store`` so test monkeypatching of the singleton is honoured.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from .auth import Principal, current_principal, login

logger = logging.getLogger("agentops.api")

router = APIRouter(tags=["auth"])


def _get_store():
    from .app import get_store
    return get_store()


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/auth/login")
async def auth_login(req: LoginRequest, request: Request) -> dict:
    result = login(req.username, req.password)
    try:
        xff = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        client_ip = xff or (request.client.host if request.client else "")
        _get_store().audit(actor=req.username, event_type="login",
                     payload={"client_ip": client_ip, "user_agent": request.headers.get("user-agent", "")})
    except Exception:
        logger.exception("login audit insert failed (non-fatal)")
    return result


@router.get("/auth/me")
async def auth_me(p: Principal = Depends(current_principal)) -> dict:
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
    return {"username": p.username, "email": p.email, "name": p.name,
            "roles": p.roles, "groups": p.groups, "capabilities": capabilities}
