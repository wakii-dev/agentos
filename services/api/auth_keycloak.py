"""Keycloak token endpoint — the ONE place this service runs an OAuth grant.

Extracted from ``auth.py`` (which owns ``login``/``refresh`` and the response
shape) for two reasons: the file is at its size ceiling (rules §6.2 — same
reason ``auth_seed_users`` was carved out), and the *transport* to Keycloak is
a separate concern from the *profile mapping* the API serves. Keeping it here
means there is exactly one function in the codebase that posts to
``/protocol/openid-connect/token`` — ROPC login and the refresh grant (TD-0436)
cannot drift apart on client id, timeout, or error policy.

Imports nothing from ``auth.py`` ⇒ no import cycle; claims→Principal mapping stays
there. The login/refresh PROFILE shape (``keycloak_profile_grant``) moved here from
``auth._grant`` (TD-0254) and uses ``auth_claims._extract_roles`` for the role union.
"""
from __future__ import annotations

import logging

import httpx
import jwt
from fastapi import HTTPException, status

from .auth_claims import _extract_roles
from .config import get_keycloak_internal_url, settings
from .config_infra import get_keycloak_ropc_client_id

logger = logging.getLogger("agentos.api.auth_keycloak")

#: The ONLY text a client sees when the IdP cannot be reached (TD-0559). The transport
#: error (host, port, resolver output) is logged server-side, never returned.
KEYCLOAK_UNREACHABLE_DETAIL = "keycloak unreachable"

#: Response detail when Keycloak refuses the CLIENT or the GRANT TYPE (not the user):
#: a deployment fault (client missing on the realm, "Direct access grants" off, wrong
#: secret). 503 + this code ⇒ the BFF/UI say "contact an administrator" instead of
#: "wrong password" — the CI ``ain-dev`` incident (2026-10-21) was exactly that lie.
LOGIN_MISCONFIGURED_DETAIL = {"error": "login_misconfigured"}

#: The ONE OAuth error that means "this user's credential is wrong / this token is
#: dead". Every other OAuth error code is OUR configuration (RFC 6749 §5.2).
_USER_CREDENTIAL_ERROR = "invalid_grant"

#: OAuth codes that mean "the server is failing", not "our config is wrong". Together
#: with ANY HTTP 5xx they map to 503 "keycloak unreachable" (retryable) — saying
#: "contact an administrator" for a Keycloak outage names the wrong cause.
_SERVER_SIDE_ERRORS = frozenset({"server_error", "temporarily_unavailable"})

#: Keycloak is in-cluster; a slow IdP must fail the request, not hang a worker.
_TOKEN_TIMEOUT_S = 10.0


def keycloak_grant(form: dict[str, str], denied: str) -> tuple[dict, dict]:
    """Run one grant and return ``(token_payload, access_token_claims)``.

    SECURITY: ``form`` carries a password or a refresh token, so it is never
    logged, and Keycloak's OAuth error body is never forwarded — it leaks
    whether a user exists and whether a token is merely expired vs revoked.
    Only ``invalid_grant`` becomes an opaque 401 with ``denied`` as the message.

    Raises:
        HTTPException(503): Keycloak unreachable (infra fault, retryable), or the
            client/grant is misconfigured (``LOGIN_MISCONFIGURED_DETAIL``).
        HTTPException(401): ONLY ``invalid_grant`` — bad password / dead token.
    """
    kc_internal = get_keycloak_internal_url(default=settings.keycloak_issuer)
    # Login and refresh read the SAME setting — a refresh token is bound to its client.
    client_id = get_keycloak_ropc_client_id()
    try:
        response = httpx.post(
            f"{kc_internal}/protocol/openid-connect/token",
            data={"client_id": client_id, **form},
            timeout=_TOKEN_TIMEOUT_S,
        )
    except httpx.HTTPError as exc:
        # Transport failure (connect/timeout/protocol). The detail stays in the server
        # log; the client gets a fixed message (TD-0559 — it named internal hosts).
        logger.warning("keycloak token endpoint unreachable: %s: %s",
                       type(exc).__name__, exc)
        raise HTTPException(503, KEYCLOAK_UNREACHABLE_DETAIL) from exc
    if response.status_code != 200:
        _raise_for_rejection(response, client_id, denied)
    data = response.json()
    # SAFETY: this decode is intentionally UNVERIFIED — the token came from
    # Keycloak in the call right above and is read ONLY to build the login
    # profile. Every subsequent API call verifies it via JWKS
    # (``auth._decode_keycloak``). DO NOT copy this pattern for validation.
    try:
        claims = jwt.decode(data["access_token"], options={"verify_signature": False})
    except (KeyError, TypeError, jwt.PyJWTError):
        # No/malformed access token in an otherwise-200 response: an empty profile,
        # and the caller's ``data["access_token"]`` read then fails loud.
        claims = {}
    return data, claims


def _oauth_error(response) -> str | None:
    """The RFC 6749 ``error`` code of a token-endpoint rejection, or ``None``."""
    try:
        body = response.json()
    except ValueError:
        return None
    code = body.get("error") if isinstance(body, dict) else None
    return code if isinstance(code, str) and code else None


def _raise_for_rejection(response, client_id: str, denied: str) -> None:
    """Map a non-200 token response: user fault (401) vs OUR fault (503), fail-loud.

    Only ``invalid_grant`` is the user's credential. Any other OAuth error
    (``invalid_client``, ``unauthorized_client``, ``unsupported_grant_type``…) is a
    deployment fault, logged at ERROR with the client id + code — never the form.
    Any 5xx, or ``server_error``/``temporarily_unavailable``, is Keycloak itself
    failing ⇒ "unreachable" (retryable), not a configuration fault.
    """
    code = _oauth_error(response)
    if code == _USER_CREDENTIAL_ERROR:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, denied)
    if response.status_code >= 500 or code in _SERVER_SIDE_ERRORS:
        logger.warning("keycloak token endpoint failed: status=%s oauth_error=%s",
                       response.status_code, code)
        raise HTTPException(503, KEYCLOAK_UNREACHABLE_DETAIL)
    logger.error(
        "keycloak login misconfigured: client_id=%s oauth_error=%s status=%s "
        "(check the client exists on the realm and has Direct access grants enabled)",
        client_id, code, response.status_code,
    )
    raise HTTPException(503, LOGIN_MISCONFIGURED_DETAIL)


def keycloak_profile_grant(form: dict[str, str], denied: str) -> dict:
    """Keycloak grant → the ONE login/refresh response shape (was ``auth._grant``).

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
