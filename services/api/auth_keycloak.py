"""Keycloak token endpoint — the ONE place this service runs an OAuth grant.

Extracted from ``auth.py`` (which owns ``login``/``refresh`` and the response
shape) for two reasons: the file is at its size ceiling (rules §6.2 — same
reason ``auth_seed_users`` was carved out), and the *transport* to Keycloak is
a separate concern from the *profile mapping* the API serves. Keeping it here
means there is exactly one function in the codebase that posts to
``/protocol/openid-connect/token`` — ROPC login and the refresh grant (TD-0436)
cannot drift apart on client id, timeout, or error policy.

Imports nothing from ``auth.py`` ⇒ no import cycle; claims→Principal/roles
mapping stays there.
"""
from __future__ import annotations

import jwt
from fastapi import HTTPException, status

from .config import get_keycloak_internal_url, settings

#: Public client BOTH web grants run through. They MUST share one client: a
#: refresh token is bound to the client that issued it, so a second identity
#: here = instant ``invalid_grant`` on the first renewal.
KEYCLOAK_WEB_CLIENT = "agentos-web"

#: Keycloak is in-cluster; a slow IdP must fail the request, not hang a worker.
_TOKEN_TIMEOUT_S = 10.0


def keycloak_grant(form: dict[str, str], denied: str) -> tuple[dict, dict]:
    """Run one grant and return ``(token_payload, access_token_claims)``.

    SECURITY: ``form`` carries a password or a refresh token, so it is never
    logged, and Keycloak's OAuth error body is never forwarded — it leaks
    whether a user exists and whether a token is merely expired vs revoked.
    Every rejection becomes an opaque 401 with ``denied`` as the message.

    Raises:
        HTTPException(503): Keycloak unreachable (infra fault, retryable).
        HTTPException(401): the grant was rejected (bad password / dead token).
    """
    import httpx
    kc_internal = get_keycloak_internal_url(default=settings.keycloak_issuer)
    try:
        response = httpx.post(
            f"{kc_internal}/protocol/openid-connect/token",
            data={"client_id": KEYCLOAK_WEB_CLIENT, **form},
            timeout=_TOKEN_TIMEOUT_S,
        )
    except Exception as exc:
        raise HTTPException(503, f"keycloak unreachable: {exc}")
    if response.status_code != 200:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, denied)
    data = response.json()
    # SAFETY: this decode is intentionally UNVERIFIED — the token came from
    # Keycloak in the call right above and is read ONLY to build the login
    # profile. Every subsequent API call verifies it via JWKS
    # (``auth._decode_keycloak``). DO NOT copy this pattern for validation.
    try:
        claims = jwt.decode(data["access_token"], options={"verify_signature": False})
    except Exception:
        claims = {}
    return data, claims
