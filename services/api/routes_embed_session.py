"""``POST /embed/session`` — FRT Identity SSO token → Keycloak access token for the mobile
chat embed (spec kb-chat-mobile-embed §5.1–§5.4, T-4).

PUBLIC (pre-auth) like ``/auth/login``: the SSO token in the body IS the credential.
Flow: route-wide throttle → config (blank ⇒ feature off, 503) → ``embed_sso`` check
(signature, issuer, expiry, app allowlist, tenant → IdP alias) → per-``sub`` throttle →
Keycloak token exchange → on refusal, auto-link once (``embed_sso_link``) and retry →
token without the tenant group ⇒ ensure it on that user and exchange once more (#2605) →
``{access_token, token_type, expires_in}``. No refresh token, no other claim, never
Keycloak's error body.

Errors follow the repo envelope (``HTTPException`` ⇒ ``{"detail": {...}}``, same as
``/auth/login``'s ``login_misconfigured``): ``{"detail": {"error": "<code>"}}`` with codes
``invalid_sso_token`` 401 · ``client_not_allowed`` / ``tenant_not_allowed`` /
``account_conflict`` 403 · ``RATE_LIMITED`` 429 (+ ``Retry-After``) ·
``embed_misconfigured`` / ``sso_unreachable`` 503 · ``{"detail": "keycloak unreachable"}`` 503.

Sync handler on purpose: JWKS, Keycloak and the admin client are blocking I/O, so
FastAPI runs it in the threadpool (never on the event loop, #1547).
"""
from __future__ import annotations

import logging
import time

from fastapi import APIRouter, HTTPException, Request
from prometheus_client import Counter, Histogram
from pydantic import BaseModel, ConfigDict

from .auth_claims import single_tenant, tenant_of_group_path
from .auth_keycloak import KeycloakSubjectRejected, keycloak_token_exchange
from .config_infra import get_trust_proxy_hops
from .embed_sso import (
    EmbedConfig,
    EmbedSessionError,
    VerifiedSso,
    load_embed_config,
    misconfigured,
    verify_sso_token,
)
from .embed_sso_link import auto_link, ensure_tenant_group
from .rate_limit_redis import limiter
from .routes_auth import PUBLIC_ROUTE, client_ip_from_forwarded

logger = logging.getLogger("agentos.api.embed_session")

router = APIRouter(tags=["embed"])

#: Throttle (B 2026-11-28, OQ-6) on the ONE quota component. Per verified ``sub`` digest
#: (never the raw token); the route-wide ceiling is checked BEFORE the token is parsed so
#: garbage tokens cannot push unbounded JWKS / Keycloak load either.
_PER_SUB_RPM = 20
_ROUTE_RPM = 600

EMBED_SESSION_TOTAL = Counter(
    "agentos_embed_session_total",
    "Embed SSO → Keycloak session exchanges by outcome",
    ["outcome"],  # ok | ok_autolinked | <error code> | keycloak_unreachable
)
EMBED_SESSION_SECONDS = Histogram(
    "agentos_embed_session_seconds",
    "Embed SSO → Keycloak session exchange latency (seconds)",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0),
)

#: Audit event types (``audit_events``). Only VERIFIED identities get a row — an
#: unparseable token has no actor and is counted by the metric + log instead.
EVENT_OK = "embed_session"
EVENT_FAILED = "embed_session_failed"
EVENT_AUTOLINK = "embed_sso_autolink"
EVENT_TENANT_GROUP = "embed_sso_tenant_group"


def validate_embed_config() -> None:
    """Boot-time fail-loud: a PRESENT but malformed ``AGENTOS_EMBED_*`` raises here, at
    import (same contract as ``routes_auth.validate_auth_config``). Blank = feature off."""
    load_embed_config()


validate_embed_config()


class EmbedSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_token: str


def _throttle(bucket: str, ident: str, per_ident_rpm: int) -> None:
    decision = limiter().check(f"__embed_{bucket}__", ident,
                               user_rpm=per_ident_rpm, tenant_rpm=_ROUTE_RPM)
    if not decision.allowed:
        raise HTTPException(
            status_code=429,
            detail={"error": "RATE_LIMITED", "scope": decision.scope,
                    "retry_after": decision.retry_after},
            headers={"Retry-After": str(decision.retry_after)},
        )


def _get_store():
    from .app import get_store
    return get_store()


def _audit(event_type: str, actor: str, sso: VerifiedSso, client_ip: str,
           outcome: str) -> None:
    """Non-fatal audit row (like ``/auth/login``): a store fault never blocks a session."""
    try:
        _get_store().audit(actor=actor, event_type=event_type, payload={
            "client_id": sso.client_id, "tenantid": sso.tenant.tenantid,
            "idp_alias": sso.tenant.idp_alias, "client_ip": client_ip, "outcome": outcome,
        })
    except Exception:  # noqa: BLE001 - audit is best-effort here, logged loudly
        logger.exception("embed session audit insert failed (non-fatal): %s", event_type)


def _kwargs(cfg: EmbedConfig) -> dict:
    return {"client_id": cfg.keycloak_client_id, "client_secret": cfg.keycloak_client_secret}


def _tenant_groups(cfg: EmbedConfig) -> frozenset[str]:
    return frozenset(t.group for t in cfg.tenants.values())


def _has_tenant_group(claims: dict, sso: VerifiedSso) -> bool:
    """The token resolves to EXACTLY the SSO token's tenant (``auth_claims.single_tenant``,
    the rule the API applies): missing, or alongside another tenant group (#2614) ⇒ no."""
    tenant = single_tenant(claims.get("groups") or [])
    return bool(tenant) and tenant == tenant_of_group_path(sso.tenant.group)


def _exchange(token: str, sso: VerifiedSso, cfg: EmbedConfig, client_ip: str) -> tuple:
    """Exchange (auto-linking once on refusal), then make sure the session carries the
    tenant group of the verified SSO token — and no other tenant group: a token without it,
    or with two, is refused by every API call (403 NO_TENANT), so the group is set on the
    exchanged user (other tenant groups removed) and the exchange run ONCE more (#2605,
    #2614). Returns ``(token_payload, claims, linked)``."""
    data, claims, linked = _exchange_linking(token, sso, cfg, client_ip)
    if _has_tenant_group(claims, sso):
        return data, claims, linked
    user_id = claims.get("sub")
    if not isinstance(user_id, str) or not user_id:
        logger.error("embed exchange: token without the tenant group and without sub "
                     "(tenantid=%s sub=%s)", sso.tenant.tenantid, sso.sub_digest)
        raise misconfigured()
    removed = ensure_tenant_group(sso, user_id, _tenant_groups(cfg))
    _audit(EVENT_TENANT_GROUP, str(claims.get("preferred_username") or sso.username), sso,
           client_ip, "set" + ("; removed " + ",".join(removed) if removed else ""))
    try:
        data, claims = keycloak_token_exchange(token, sso.tenant.idp_alias, **_kwargs(cfg))
    except KeycloakSubjectRejected as exc:
        logger.error("embed exchange refused after the tenant group was ensured: "
                     "oauth_error=%s tenantid=%s sub=%s", exc.code, sso.tenant.tenantid,
                     sso.sub_digest)
        raise misconfigured() from None
    if not _has_tenant_group(claims, sso):
        # A mapper strips the group on every exchange (an IdP group mapper in FORCE mode whose
        # claim the SSO userinfo does not return, #2605): fail loud — a tenant-less session
        # is never handed out.
        logger.error("embed exchange: token still not on exactly tenant group %s after it "
                     "was set — check the SSO userinfo returns the claim the group mappers "
                     "of IdP %s match on (tenantid), and the user has no unconfigured "
                     "/chains/ group (tenantid=%s sub=%s)",
                     sso.tenant.group, sso.tenant.idp_alias, sso.tenant.tenantid,
                     sso.sub_digest)
        raise misconfigured()
    return data, claims, linked


def _exchange_linking(token: str, sso: VerifiedSso, cfg: EmbedConfig,
                      client_ip: str) -> tuple:
    """Exchange, auto-linking once on refusal. Returns ``(token_payload, claims, linked)``."""
    kwargs = _kwargs(cfg)
    try:
        return (*keycloak_token_exchange(token, sso.tenant.idp_alias, **kwargs), False)
    except KeycloakSubjectRejected as exc:
        logger.info("embed exchange refused by keycloak: oauth_error=%s description=%s "
                    "client_id=%s tenantid=%s sub=%s", exc.code, exc.description,
                    sso.client_id, sso.tenant.tenantid, sso.sub_digest)
    username = auto_link(sso, _tenant_groups(cfg))
    _audit(EVENT_AUTOLINK, username, sso, client_ip, "linked")
    try:
        return (*keycloak_token_exchange(token, sso.tenant.idp_alias, **kwargs), True)
    except KeycloakSubjectRejected as exc:
        logger.error("embed exchange still refused after auto-link: oauth_error=%s "
                     "description=%s tenantid=%s sub=%s", exc.code, exc.description,
                     sso.tenant.tenantid, sso.sub_digest)
        raise misconfigured() from None


def _session(token: str, client_ip: str) -> tuple[dict, str]:
    _throttle("session", "route", _ROUTE_RPM)
    cfg = load_embed_config()
    if cfg is None:
        logger.error("embed session refused: AGENTOS_EMBED_* not configured (feature off)")
        raise misconfigured()
    sso = verify_sso_token(token, cfg)
    _throttle("session_sub", sso.sub_digest, _PER_SUB_RPM)
    try:
        data, claims, linked = _exchange(token, sso, cfg, client_ip)
    except (EmbedSessionError, HTTPException) as exc:
        code = exc.code if isinstance(exc, EmbedSessionError) else _outcome_of(exc)
        _audit(EVENT_FAILED, sso.username, sso, client_ip, code)
        raise
    actor = str(claims.get("preferred_username") or sso.username)
    _audit(EVENT_OK, actor, sso, client_ip, "ok")
    # Shape checked by ``keycloak_token_exchange``; the refresh token is dropped.
    body = {"access_token": data["access_token"], "token_type": "Bearer",
            "expires_in": data["expires_in"]}
    return body, "ok_autolinked" if linked else "ok"


def _outcome_of(exc: HTTPException) -> str:
    detail = exc.detail
    if isinstance(detail, dict) and isinstance(detail.get("error"), str):
        return detail["error"]
    return "keycloak_unreachable" if exc.status_code == 503 else f"http_{exc.status_code}"


@router.post("/embed/session", openapi_extra=PUBLIC_ROUTE)
def embed_session(req: EmbedSessionRequest, request: Request) -> dict:
    """PUBLIC. Body ``{"subject_token": "<FRT Identity JWT>"}`` (JSON only) → 200
    ``{"access_token", "token_type": "Bearer", "expires_in"}``. Errors: module docstring.
    """
    client_ip = client_ip_from_forwarded(
        request.headers.get("x-forwarded-for", ""),
        request.client.host if request.client else "", get_trust_proxy_hops())
    t0 = time.perf_counter()
    outcome = "error"
    try:
        body, outcome = _session(req.subject_token, client_ip)
        return body
    except EmbedSessionError as exc:
        outcome = exc.code
        raise HTTPException(exc.status, {"error": exc.code}) from None
    except HTTPException as exc:
        outcome = _outcome_of(exc)
        raise
    finally:
        EMBED_SESSION_TOTAL.labels(outcome).inc()
        EMBED_SESSION_SECONDS.observe(time.perf_counter() - t0)
