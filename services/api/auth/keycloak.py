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
import time

import httpx
import jwt
from fastapi import HTTPException, status

from .claims import _extract_roles
from services.api.config import get_keycloak_internal_url, settings
from services.api.config.infra import get_keycloak_ropc_client_id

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


def _post_token(form: dict[str, str], operation: str) -> httpx.Response:
    """POST ``form`` to the realm token endpoint — the ONE transport every grant shares
    (ROPC login, refresh, SSO token exchange): same URL, timeout, metric, error policy.

    SECURITY: ``form`` carries a password / refresh token / SSO token / client secret,
    so it is never logged. Transport failure ⇒ 503 ``KEYCLOAK_UNREACHABLE_DETAIL``.
    """
    from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY

    kc_internal = get_keycloak_internal_url(default=settings.keycloak_issuer)
    t0 = time.perf_counter()
    try:
        response = httpx.post(
            f"{kc_internal}/protocol/openid-connect/token",
            data=form,
            timeout=_TOKEN_TIMEOUT_S,
        )
    except httpx.HTTPError as exc:
        EXTERNAL_LATENCY.labels("keycloak", operation).observe(time.perf_counter() - t0)
        EXTERNAL_CALLS.labels("keycloak", operation, "error").inc()
        # Transport failure (connect/timeout/protocol). The detail stays in the server
        # log; the client gets a fixed message (TD-0559 — it named internal hosts).
        logger.warning("keycloak token endpoint unreachable: %s: %s",
                       type(exc).__name__, exc)
        raise HTTPException(503, KEYCLOAK_UNREACHABLE_DETAIL) from exc
    EXTERNAL_LATENCY.labels("keycloak", operation).observe(time.perf_counter() - t0)
    EXTERNAL_CALLS.labels("keycloak", operation,
                          "ok" if response.status_code == 200 else "error").inc()
    return response


def _unverified_claims(data: dict) -> dict:
    """Claims of the access token Keycloak returned in the call just made.

    SAFETY: this decode is intentionally UNVERIFIED — the token came from Keycloak
    in the call right above and is read ONLY to build a profile / audit row. Every
    subsequent API call verifies it via JWKS (``auth._decode_keycloak``). DO NOT copy
    this pattern for validation. No/malformed token ⇒ ``{}``.
    """
    try:
        return jwt.decode(data["access_token"], options={"verify_signature": False})
    except (KeyError, TypeError, jwt.PyJWTError):
        return {}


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
    # Login and refresh read the SAME setting — a refresh token is bound to its client.
    client_id = get_keycloak_ropc_client_id()
    response = _post_token({"client_id": client_id, **form}, "token_grant")
    if response.status_code != 200:
        _raise_for_rejection(response, client_id, denied)
    data = response.json()
    # No/malformed access token in an otherwise-200 response: an empty profile,
    # and the caller's ``data["access_token"]`` read then fails loud.
    return data, _unverified_claims(data)


def _oauth_error(response) -> str | None:
    """The RFC 6749 ``error`` code of a token-endpoint rejection, or ``None``."""
    try:
        body = response.json()
    except ValueError:
        return None
    code = body.get("error") if isinstance(body, dict) else None
    return code if isinstance(code, str) and code else None


def _raise_if_server_side(response, code: str | None) -> None:
    """Any 5xx, or ``server_error``/``temporarily_unavailable``, is Keycloak itself
    failing ⇒ 503 "unreachable" (retryable) — shared by every grant."""
    if response.status_code >= 500 or code in _SERVER_SIDE_ERRORS:
        logger.warning("keycloak token endpoint failed: status=%s oauth_error=%s",
                       response.status_code, code)
        raise HTTPException(503, KEYCLOAK_UNREACHABLE_DETAIL)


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
    _raise_if_server_side(response, code)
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


# ── SSO token exchange (spec kb-chat-mobile-embed §5.3) ──────────────────────

#: Response detail when the embed exchange cannot run because of OUR deployment (client
#: missing / no exchange permission / feature off / unknown subject issuer).
EMBED_MISCONFIGURED_DETAIL = {"error": "embed_misconfigured"}

#: OAuth codes that blame the CLIENT (our embed client), never the subject token.
_CLIENT_FAULT_ERRORS = frozenset(
    {"invalid_client", "unauthorized_client", "unsupported_grant_type"})

_TOKEN_EXCHANGE_GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
#: Subject AND requested token type. The subject is sent as ``access_token`` so Keycloak
#: validates it through the IdP userinfo endpoint: its ``jwt`` path (24.0.5
#: ``OIDCIdentityProvider.validateJwt``) also requires a payload ``typ`` claim in
#: {ID, Bearer, at+jwt}, which FRT Identity (IdentityServer) tokens never carry ⇒ 400
#: "token type not supported" (#2590). AgentOS has already verified the signature (§5.2).
_ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"


class KeycloakSubjectRejected(Exception):
    """Keycloak refused a subject token that AgentOS already verified (§5.3): the
    caller runs the auto-link step (§5.3a). ``code`` / ``description`` are Keycloak's
    OAuth error — server-log only, never returned to a client."""

    def __init__(self, code: str | None, description: str | None) -> None:
        super().__init__(code or "rejected")
        self.code = code
        self.description = description


def keycloak_token_exchange(subject_token: str, idp_alias: str, *,
                            client_id: str, client_secret: str) -> tuple[dict, dict]:
    """External→internal token exchange (Keycloak 24 V1, Securing Apps §7.4.2): the
    FRT Identity JWT ``subject_token`` (issuer = IdP ``idp_alias``) → a Keycloak access
    token for the confidential embed client. Returns ``(token_payload, claims)`` like
    ``keycloak_grant`` (claims unverified — audit only).

    Raises:
        HTTPException(503 ``KEYCLOAK_UNREACHABLE_DETAIL``): transport error / 5xx.
        HTTPException(503 ``EMBED_MISCONFIGURED_DETAIL``): Keycloak blames the client,
            or a 200 without an access token / positive ``expires_in``.
        KeycloakSubjectRejected: any other 4xx — Keycloak refused the subject.
    """
    response = _post_token({
        "grant_type": _TOKEN_EXCHANGE_GRANT,
        "client_id": client_id,
        "client_secret": client_secret,
        "subject_token": subject_token,
        "subject_issuer": idp_alias,
        "subject_token_type": _ACCESS_TOKEN_TYPE,
        "requested_token_type": _ACCESS_TOKEN_TYPE,
    }, "token_exchange")
    if response.status_code == 200:
        try:
            data = response.json()
        except ValueError:
            data = None
        expires_in = data.get("expires_in") if isinstance(data, dict) else None
        if (not isinstance(data, dict) or not isinstance(data.get("access_token"), str)
                or type(expires_in) is not int or expires_in <= 0):
            # The page needs both (§5.1 200 shape): fail loud, never a half session.
            logger.error("keycloak token exchange: 200 without an access_token / expires_in "
                         "(client_id=%s)", client_id)
            raise HTTPException(503, EMBED_MISCONFIGURED_DETAIL)
        return data, _unverified_claims(data)
    code = _oauth_error(response)
    _raise_if_server_side(response, code)
    if code not in _CLIENT_FAULT_ERRORS and 400 <= response.status_code < 500:
        raise KeycloakSubjectRejected(code, _oauth_error_description(response))
    logger.error(
        "keycloak token exchange misconfigured: client_id=%s oauth_error=%s status=%s "
        "(check the client secret, token-exchange feature and IdP exchange permission)",
        client_id, code, response.status_code,
    )
    raise HTTPException(503, EMBED_MISCONFIGURED_DETAIL)


def _oauth_error_description(response) -> str | None:
    """Keycloak's ``error_description`` (server-log only), capped."""
    try:
        body = response.json()
    except ValueError:
        return None
    text = body.get("error_description") if isinstance(body, dict) else None
    return text[:200] if isinstance(text, str) else None
