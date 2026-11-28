"""FRT Identity SSO token check for the mobile chat embed (spec kb-chat-mobile-embed §4.2, §5.2).

The embed page sends the host app's FRT Identity (IdentityServer) access token; this
module decides — BEFORE Keycloak sees it — whether AgentOS accepts it:

1. size ≤ 16 KiB, JWS compact form; 2. header ``alg`` = RS256 with a ``kid`` from the
configured JWKS; 3. signature, ``iss`` (exact), ``exp``/``nbf`` (30 s leeway);
4. ``client_id`` in the app allowlist (Keycloak V1 exchange does NOT check which app a
token was issued to — this is the trust boundary); 5. ``tenantid`` → IdP alias (+ tenant
group). The alias is chosen by TENANT, never by client: both IdPs share one issuer and
the same person has a different ``sub`` per IdP; 6. ``sub`` + ``account_name`` present.

Pure: no Keycloak, no store. Raises ``EmbedSessionError`` (HTTP status + public code).
The token carries PII (email, phone) — nothing from it is logged except ``client_id``,
``tenantid`` and a digest of ``sub``.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field

import jwt
from jwt import PyJWKClient

from .config_integrations import IDP_ALIAS_PATTERN, get_embed_sso_env

logger = logging.getLogger("agentos.api.embed_sso")

#: Largest subject token accepted (bytes of the compact JWS). Real tokens are ~2 KiB.
MAX_TOKEN_LEN = 16384
#: Clock skew tolerated on ``exp`` / ``nbf`` (seconds).
CLOCK_SKEW_S = 30
#: JWKS cache lifetime — same pin as ``auth._JWKS_CACHE_TTL_S`` (5 min).
_JWKS_CACHE_TTL_S = 300.0
#: The JWKS endpoint is on the request path: a slow IdP must fail the request.
_JWKS_TIMEOUT_S = 5.0
#: FRT Identity sits behind Cloudflare, which answers 403 (error 1010) to urllib's default
#: ``Python-urllib/x`` User-Agent (measured 2026-11-28) — every JWKS fetch names the API.
_JWKS_USER_AGENT = "agentos-api/1.0 (embed-sso)"
#: A tenant group the IdP mapper assigns: ``/chains/<tenant>`` (``auth_claims._derive_chain``).
_TENANT_GROUP_RE = re.compile(r"^/chains/[a-z0-9][a-z0-9_-]{0,63}$")
_REQUIRED_CLAIMS = ("exp", "iss", "sub")


class EmbedSessionError(Exception):
    """A refusal with a fixed public ``code`` (``{"error": code}``) and HTTP ``status``."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


def invalid_token() -> EmbedSessionError:
    return EmbedSessionError(401, "invalid_sso_token")


def misconfigured() -> EmbedSessionError:
    return EmbedSessionError(503, "embed_misconfigured")


@dataclass(frozen=True)
class EmbedTenant:
    tenantid: str
    idp_alias: str
    group: str


@dataclass(frozen=True)
class EmbedConfig:
    issuer: str
    jwks_url: str
    client_ids: frozenset[str]
    tenants: dict[str, EmbedTenant]
    keycloak_client_id: str
    keycloak_client_secret: str = field(repr=False)  # SECRET — never in a repr/log


@dataclass(frozen=True)
class VerifiedSso:
    """The checked identity. ``username`` = ``account_name`` lowercased (the IdP mapper's
    Keycloak username)."""

    sub: str
    username: str
    email: str
    client_id: str
    tenant: EmbedTenant

    @property
    def sub_digest(self) -> str:
        return sub_digest(self.sub)


def sub_digest(sub: str) -> str:
    """Fixed-size, non-reversible id of ``sub`` for logs and quota keys."""
    return hashlib.sha256(sub.encode("utf-8")).hexdigest()[:16]


# ── configuration ────────────────────────────────────────────────────────────

def _json_list(name: str, raw: str) -> list:
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError(f"AGENTOS_EMBED_{name} is not valid JSON: {exc}") from None
    if not isinstance(data, list):
        raise ValueError(f"AGENTOS_EMBED_{name} must be a JSON list")
    return data


def _parse_client_ids(raw: str) -> frozenset[str]:
    data = _json_list("SSO_CLIENT_IDS", raw)
    if not all(isinstance(c, str) and c.strip() for c in data):
        raise ValueError("AGENTOS_EMBED_SSO_CLIENT_IDS must be a list of non-empty strings")
    return frozenset(c.strip() for c in data)


def _parse_tenants(raw: str) -> dict[str, EmbedTenant]:
    out: dict[str, EmbedTenant] = {}
    for i, entry in enumerate(_json_list("SSO_TENANTS", raw)):
        fields = ("tenantid", "idp_alias", "group")
        if (not isinstance(entry, dict) or set(entry) != set(fields)
                or not all(isinstance(entry[f], str) and entry[f].strip() for f in fields)):
            raise ValueError(f"AGENTOS_EMBED_SSO_TENANTS[{i}] must be an object with exactly "
                             "the non-empty string fields tenantid, idp_alias, group")
        tenant = EmbedTenant(*(entry[f].strip() for f in fields))
        if not re.match(IDP_ALIAS_PATTERN, tenant.idp_alias):
            raise ValueError(f"AGENTOS_EMBED_SSO_TENANTS[{i}].idp_alias does not match "
                             f"{IDP_ALIAS_PATTERN}")
        if not _TENANT_GROUP_RE.match(tenant.group):
            raise ValueError(f"AGENTOS_EMBED_SSO_TENANTS[{i}].group must be /chains/<tenant>")
        if tenant.tenantid in out:
            raise ValueError(f"AGENTOS_EMBED_SSO_TENANTS has a duplicate tenantid at [{i}]")
        out[tenant.tenantid] = tenant
    return out


def load_embed_config() -> EmbedConfig | None:
    """The embed SSO configuration, or ``None`` when the feature is OFF (any setting
    blank ⇒ the route answers 503 ``embed_misconfigured``; the API still boots).
    A setting that IS present but malformed ⇒ ``ValueError`` (fail loud; called at
    import by ``routes_embed_session`` so a bad deploy does not start)."""
    env = get_embed_sso_env()
    # Parse what is present first, so a malformed value fails loud even when another
    # setting is still missing.
    client_ids = _parse_client_ids(env["SSO_CLIENT_IDS"]) if env["SSO_CLIENT_IDS"] else None
    tenants = _parse_tenants(env["SSO_TENANTS"]) if env["SSO_TENANTS"] else None
    for key in ("SSO_ISSUER", "SSO_JWKS_URL"):
        if env[key] and not env[key].startswith("https://"):
            raise ValueError(f"AGENTOS_EMBED_{key} must be an https:// URL")
    if not (all(env.values()) and client_ids and tenants):
        return None
    return EmbedConfig(
        issuer=env["SSO_ISSUER"], jwks_url=env["SSO_JWKS_URL"], client_ids=client_ids,
        tenants=tenants, keycloak_client_id=env["KEYCLOAK_CLIENT_ID"],
        keycloak_client_secret=env["KEYCLOAK_CLIENT_SECRET"],
    )


# ── JWKS (one cached, metered client per URL) ────────────────────────────────

class _MeteredJWKClient(PyJWKClient):
    """``PyJWKClient`` whose network fetch records ``agentos_external_*{service="frt_identity"}``.
    Caching / kid-miss refresh (with its cooldown) stay the library's."""

    def fetch_data(self):  # noqa: ANN201 - library signature
        from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY

        t0 = time.perf_counter()
        try:
            data = super().fetch_data()
        except jwt.PyJWTError:
            EXTERNAL_LATENCY.labels("frt_identity", "jwks").observe(time.perf_counter() - t0)
            EXTERNAL_CALLS.labels("frt_identity", "jwks", "error").inc()
            raise
        EXTERNAL_LATENCY.labels("frt_identity", "jwks").observe(time.perf_counter() - t0)
        EXTERNAL_CALLS.labels("frt_identity", "jwks", "ok").inc()
        return data


_jwks_clients: dict[str, PyJWKClient] = {}
_jwks_lock = threading.Lock()


def _jwks_client(url: str) -> PyJWKClient:
    with _jwks_lock:
        client = _jwks_clients.get(url)
        if client is None:
            client = _MeteredJWKClient(url, cache_jwk_set=True, lifespan=_JWKS_CACHE_TTL_S,
                                       timeout=_JWKS_TIMEOUT_S,
                                       headers={"User-Agent": _JWKS_USER_AGENT})
            _jwks_clients[url] = client
        return client


# ── the check ────────────────────────────────────────────────────────────────

def _signing_key(token: str, cfg: EmbedConfig):
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        raise invalid_token() from None
    kid = header.get("kid")
    if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
        raise invalid_token()
    try:
        return _jwks_client(cfg.jwks_url).get_signing_key(kid).key
    except jwt.PyJWKClientConnectionError as exc:
        logger.warning("embed sso: JWKS unreachable: %s", type(exc).__name__)
        raise EmbedSessionError(503, "sso_unreachable") from None
    except (jwt.PyJWKClientError, jwt.PyJWKSetError):
        # Unknown kid after the library's refresh — or an unusable key set.
        raise invalid_token() from None


def _str_claim(claims: dict, name: str) -> str:
    value = claims.get(name)
    return value.strip() if isinstance(value, str) else ""


def verify_sso_token(token: str, cfg: EmbedConfig) -> VerifiedSso:
    """§5.2 steps 1–6. Raises ``EmbedSessionError`` 401/403 (or 503 when the JWKS
    endpoint cannot be reached)."""
    if not isinstance(token, str) or len(token) > MAX_TOKEN_LEN or token.count(".") != 2:
        raise invalid_token()
    key = _signing_key(token, cfg)
    try:
        claims = jwt.decode(
            token, key, algorithms=["RS256"], issuer=cfg.issuer, leeway=CLOCK_SKEW_S,
            # No audience check: identity-beta issues no AgentOS resource (OQ-4) —
            # the client_id allowlist below is the app boundary.
            options={"require": list(_REQUIRED_CLAIMS), "verify_aud": False},
        )
    except jwt.PyJWTError:
        raise invalid_token() from None
    client_id = _str_claim(claims, "client_id")
    tenantid = _str_claim(claims, "tenantid")
    digest = sub_digest(_str_claim(claims, "sub"))
    if client_id not in cfg.client_ids:
        logger.info("embed sso refused: client_not_allowed client_id=%s tenantid=%s sub=%s",
                    client_id[:64], tenantid[:64], digest)
        raise EmbedSessionError(403, "client_not_allowed")
    tenant = cfg.tenants.get(tenantid)
    if tenant is None:
        logger.info("embed sso refused: tenant_not_allowed client_id=%s tenantid=%s sub=%s",
                    client_id, tenantid[:64], digest)
        raise EmbedSessionError(403, "tenant_not_allowed")
    sub = _str_claim(claims, "sub")
    account_name = _str_claim(claims, "account_name")
    if not sub or not account_name:
        raise invalid_token()
    return VerifiedSso(sub=sub, username=account_name.lower(),
                       email=_str_claim(claims, "email"), client_id=client_id, tenant=tenant)
