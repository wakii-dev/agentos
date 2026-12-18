"""The ``item_actor_sso`` person's LIVE bearer, kept fresh from their refresh token (#2207,
spec ``item-actor-sso-token-refresh`` option A, ADR-0103).

Harness component (rules.md §0): **Security** (whose identity a call carries; tokens only
in the vault, never in a log) + **Governance** (a refresh the IdP refuses degrades to the
EXISTING resolvable sign-in wait of THAT person).

Why it exists
=============
Before this module the vault held only a SNAPSHOT of the person's 5-minute access token per
run (``mcp_user_token.store_actor_token``, filled at ``GET /auth/me``). A step that ran 5
minutes after the Monitor last opened the Portal read a dead token and asked them to sign
in again, although their company SSO session was still alive.

The fix keeps what Keycloak issues for that purpose — the refresh token of the person's SSO
sign-in — and mints a new access token from it when the step needs one:

* **store** — the BFF hands the refresh token of every SSO sign-in to core
  (``POST /internal/bff/session/refresh-token``), which calls :func:`store_refresh_token`.
  Key = (tenant, person), NOT the run: one sign-in serves every run naming that person.
  TTL = the refresh token's own ``exp`` (no ``exp`` ⇒ :data:`DEFAULT_REFRESH_TTL_S`).
* **read** — :func:`actor_access_token`: a cached access token still live ⇒ it; else the
  ``refresh_token`` grant at ``<AGENTOS_KEYCLOAK_INTERNAL_URL>/protocol/openid-connect/token``
  with the client that ISSUED the token (the BFF's — a refresh token is bound to its
  client), through the ONE outbound door ``http_gateway.fetch``. The new access token is
  cached until ``exp - CLOCK_SKEW_S`` and the new refresh token replaces the stored one.
* **refused** — ``invalid_grant`` (the SSO session ended: sign-out, idle, admin kill) ⇒ the
  stored token is dropped and ``None`` is returned (the caller's sign-in wait applies).
  Network / 5xx after the bounded retry ⇒ :class:`McpCallError` ``reason="timeout"``,
  ``retryable=True`` — an outage is never turned into "please sign in".

Both slots are machine-credential keys (``api_cred:``) of the ONE vault door
(``api_credentials``), bound to :data:`ITEM_ACTOR_SERVICE_ID` (same pattern as
``mcp_user_token.REQUESTER_SERVICE_ID``) and tenant-gated by the vault itself.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from prometheus_client import Counter, Histogram

from ..api_credentials import (
    _cache_kind,  # the ONE cache-key rule (a revoke must name the key a put wrote)
    api_secret_key,
    cache_access_token,
    load_cached_token,
    op_ref,
)
from .mcp_client_hub import McpCallError
from .mcp_person_session import CLOCK_SKEW_S, bearer_claims, bearer_expired

logger = logging.getLogger("agentos.runtime.tools.mcp_actor_token_refresh")

#: The service identity both slots are bound to and read as (a person's slot is not owned
#: by any digital worker: every run naming that person reads the same one).
ITEM_ACTOR_SERVICE_ID = "system-mcp-item-actor"
#: Pseudo-worker segment of the vault ``op_ref`` (``mcp_item_actor.<person>``).
TOKEN_OWNER = "mcp_item_actor"
REFRESH_VARIANT = "refresh"
ACCESS_VARIANT = "access"
#: TTL of a stored refresh token whose payload has no readable ``exp`` (opaque token).
DEFAULT_REFRESH_TTL_S = 12 * 60 * 60
#: TTL of a new access token whose payload has no readable ``exp`` and no ``expires_in``.
DEFAULT_ACCESS_TTL_S = 60
TOKEN_PATH = "/protocol/openid-connect/token"
#: Bounded retry of the grant (network / 5xx only), jittered exponential backoff.
TIMEOUT_S = 5.0
ATTEMPTS = 3
RETRY_BASE_DELAY_S = 0.5
RESPONSE_CAP_BYTES = 64 * 1024
OUTCOMES = ("cache_hit", "refreshed", "invalid_grant", "error", "not_configured")

TOKEN_REFRESH_TOTAL = Counter(
    "agentos_item_actor_token_refresh_total",
    "item_actor_sso bearer lookups by outcome (cache_hit/refreshed/invalid_grant/error/"
    "not_configured)",
    ["outcome"],
)
TOKEN_REFRESH_SECONDS = Histogram(
    "agentos_item_actor_token_refresh_seconds",
    "Latency of the item_actor_sso refresh_token grant at Keycloak (all attempts)",
    buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30],
)
for _outcome in OUTCOMES:  # every series exists from the first scrape
    TOKEN_REFRESH_TOTAL.labels(_outcome)

_warned_not_configured = False


def _ref(person: str) -> str:
    who = (person or "").strip()
    if not who:
        raise ValueError("a person is required to key the item actor's refresh token")
    return op_ref(TOKEN_OWNER, who)


def _seconds_left(token: str, *, default: int, skew: int = 0,
                  now: float | None = None) -> int:
    """Seconds until the UNVERIFIED ``exp`` of ``token`` minus ``skew`` (a TTL hint only —
    Keycloak verifies); ``default`` when the payload carries no readable ``exp``."""
    claims = bearer_claims(token)
    exp = claims.get("exp") if claims else None
    if not isinstance(exp, (int, float)) or isinstance(exp, bool):
        return default
    return int(float(exp) - (time.time() if now is None else now) - skew)


def _load(vault: Any, *, tenant_id: str, person: str, variant: str) -> str | None:
    try:
        return load_cached_token(vault, tenant_id=tenant_id, op_ref=_ref(person),
                                 variant=variant, caller_kind="service",
                                 caller_worker_id=ITEM_ACTOR_SERVICE_ID)
    except Exception as exc:  # guardrail-ignore: a vault outage is re-raised as transient
        TOKEN_REFRESH_TOTAL.labels("error").inc()
        raise McpCallError(f"Không đọc được kho phiên đăng nhập: {type(exc).__name__}",
                           reason="timeout", retryable=True) from None


def _forget(vault: Any, *, tenant_id: str, person: str, variant: str) -> None:
    """Drop one slot (the vault's soft-delete; a missing row is a no-op). Same key as
    :func:`~services.runtime.api_credentials.cache_access_token` writes."""
    key = api_secret_key(tenant_id, _ref(person), _cache_kind(variant))
    vault.revoke(key, actor=person, tenant_id=tenant_id)


def _put(vault: Any, *, tenant_id: str, person: str, token: str, ttl: int,
         variant: str) -> None:
    cache_access_token(vault, tenant_id=tenant_id, op_ref=_ref(person), token=token,
                       ttl_seconds=ttl, worker_id=ITEM_ACTOR_SERVICE_ID, actor=person,
                       variant=variant)


def _put_refresh(vault: Any, *, tenant_id: str, person: str, refresh_token: str) -> bool:
    ttl = _seconds_left(refresh_token, default=DEFAULT_REFRESH_TTL_S)
    if ttl <= 0:
        logger.info("item actor refresh token already expired — not stored")
        return False
    _put(vault, tenant_id=tenant_id, person=person, token=refresh_token, ttl=ttl,
         variant=REFRESH_VARIANT)
    return True


def store_refresh_token(vault: Any, *, tenant_id: str, person: str,
                        refresh_token: str) -> bool:
    """Keep ``person``'s refresh token for ``tenant_id`` (overwrites the previous one) and
    drop their cached access token, so the next step mints from THIS sign-in (a token of an
    ended session must not be served from the cache). Returns whether it was stored
    (``False`` = already expired: nothing written, the previous slot stands — #3070, the
    caller resumes a wait only on ``True``). Raises ``ValueError`` on an empty tenant /
    person / token; a vault fault propagates (the caller reports it)."""
    tenant, who = (tenant_id or "").strip(), (person or "").strip()
    if not tenant or not who:
        raise ValueError("tenant and person are required to store a refresh token")
    if not isinstance(refresh_token, str) or not refresh_token.strip():
        raise ValueError("refresh token must be a non-empty string")
    if not _put_refresh(vault, tenant_id=tenant, person=who,
                        refresh_token=refresh_token.strip()):
        return False
    _forget(vault, tenant_id=tenant, person=who, variant=ACCESS_VARIANT)
    return True


def forget_sign_in(vault: Any, *, tenant_id: str, person: str) -> None:
    """Drop ``person``'s stored sign-in for ``tenant_id``: the gateway could not use it, and
    they signed in again through a client that hands over no refresh token (#3310). The next
    step then reads the bearer of THAT sign-in from its run slot instead of minting one more
    from the old session."""
    for variant in (REFRESH_VARIANT, ACCESS_VARIANT):
        _forget(vault, tenant_id=tenant_id, person=person, variant=variant)


def _warn_not_configured() -> None:
    global _warned_not_configured  # noqa: PLW0603 - one warning per process
    if not _warned_not_configured:
        _warned_not_configured = True
        logger.warning("item_actor_sso token refresh is not configured (set "
                       "AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID/_SECRET and "
                       "AGENTOS_KEYCLOAK_INTERNAL_URL) — the person's sign-in wait applies")


def _settings() -> tuple[str, str, str] | None:
    from services.api.config_infra import (
        get_item_actor_oidc_client_id,
        get_item_actor_oidc_client_secret,
        get_keycloak_internal_url,
    )

    realm = get_keycloak_internal_url().strip().rstrip("/")
    client_id, secret = get_item_actor_oidc_client_id(), get_item_actor_oidc_client_secret()
    return (realm + TOKEN_PATH, client_id, secret) if realm and client_id and secret else None


def _transient(message: str) -> McpCallError:
    return McpCallError(message, reason="timeout", retryable=True)


async def _grant(url: str, form: dict[str, str]) -> tuple[int, dict]:
    """POST the grant through the ONE outbound door, retrying network faults and 5xx
    (jittered exponential backoff, :data:`ATTEMPTS` calls). Returns ``(status, json)``."""
    import httpx

    from services.runtime.activities.api_fetch import ApiFetchError
    from services.runtime.store_boot import jittered_delay

    from .http_gateway import HttpFetchPolicy, fetch

    host = httpx.URL(url).host
    policy = HttpFetchPolicy(redirect="reject", allowed_hosts=frozenset({host}),
                             trusted_hosts=frozenset({host}))
    delay, last = RETRY_BASE_DELAY_S, "unknown"
    async with httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT_S),
                                 follow_redirects=False) as client:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                result = await fetch(client, "POST", url, cap=RESPONSE_CAP_BYTES,
                                     policy=policy, data=form,
                                     headers={"Accept": "application/json"})
            except ApiFetchError as exc:
                if getattr(exc, "reason", "") in ("ssrf", "redirect", "oversize"):
                    raise McpCallError(f"Không gọi được máy chủ đăng nhập: {exc.reason}",
                                       reason="http") from None
                last = type(exc.__cause__ or exc).__name__
            else:
                if result.status_code < 500:
                    try:
                        body = json.loads(result.body or b"{}")
                    except ValueError:
                        body = {}
                    return result.status_code, body if isinstance(body, dict) else {}
                last = f"HTTP {result.status_code}"
            if attempt < ATTEMPTS:
                await asyncio.sleep(jittered_delay(delay))
                delay *= 2
    raise _transient(f"Máy chủ đăng nhập không trả lời khi làm mới phiên ({last}); "
                     "sẽ thử lại.")


def _run(url: str, form: dict[str, str]) -> tuple[int, dict]:
    """Run the async grant from this sync identity resolver (``asyncio.run`` cannot nest in
    a running loop, so then it runs on its own loop in a one-shot thread)."""
    from services.runtime.knowledge.rerank_adapters import _run_sync

    return _run_sync(lambda: _grant(url, form))


def actor_access_token(vault: Any, *, tenant_id: str, person: str) -> str | None:
    """``person``'s live access token for ``tenant_id``, refreshed when needed, or ``None``
    when there is nothing to present (no stored refresh token, refresh not configured, or
    the IdP ended the session) — the caller then falls back to its sign-in wait.

    Raises :class:`McpCallError` ``reason="timeout"`` (retryable) when Keycloak or the vault
    cannot answer, and ``reason="auth"`` when Keycloak rejects the PLATFORM's client (a
    deployment fault — never blamed on the person)."""
    tenant, who = (tenant_id or "").strip(), (person or "").strip()
    if vault is None or not tenant or not who:
        return None
    cached = _load(vault, tenant_id=tenant, person=who, variant=ACCESS_VARIANT)
    if cached and not bearer_expired(cached):
        TOKEN_REFRESH_TOTAL.labels("cache_hit").inc()
        return cached
    settings = _settings()
    if settings is None:
        _warn_not_configured()
        TOKEN_REFRESH_TOTAL.labels("not_configured").inc()
        return None
    refresh = _load(vault, tenant_id=tenant, person=who, variant=REFRESH_VARIANT)
    if not refresh:
        return None
    url, client_id, secret = settings
    started = time.perf_counter()
    try:
        status, body = _run(url, {"grant_type": "refresh_token", "refresh_token": refresh,
                                  "client_id": client_id, "client_secret": secret})
    except McpCallError:
        TOKEN_REFRESH_TOTAL.labels("error").inc()
        raise
    finally:
        TOKEN_REFRESH_SECONDS.observe(time.perf_counter() - started)
    return _settle(vault, tenant_id=tenant, person=who, status=status, body=body)


def _settle(vault: Any, *, tenant_id: str, person: str, status: int, body: dict) -> str | None:
    error = str(body.get("error") or "")
    if status in (400, 401) and error == "invalid_grant":
        _forget(vault, tenant_id=tenant_id, person=person, variant=REFRESH_VARIANT)
        _forget(vault, tenant_id=tenant_id, person=person, variant=ACCESS_VARIANT)
        TOKEN_REFRESH_TOTAL.labels("invalid_grant").inc()
        logger.info("item actor SSO session ended at the IdP (invalid_grant) — slot dropped")
        return None
    access = body.get("access_token")
    if status != 200 or not isinstance(access, str) or not access:
        TOKEN_REFRESH_TOTAL.labels("error").inc()
        logger.error("item actor token refresh refused: HTTP %s %s", status, error[:64])
        raise McpCallError(
            f"Máy chủ đăng nhập từ chối cấu hình làm mới phiên của nền tảng (HTTP {status} "
            f"{error[:64]}) — nhờ quản trị nền tảng kiểm tra client đăng nhập.",
            reason="auth")
    expires_in = body.get("expires_in")
    fallback = (int(expires_in) - CLOCK_SKEW_S
                if isinstance(expires_in, int) and not isinstance(expires_in, bool)
                else DEFAULT_ACCESS_TTL_S)
    new_refresh = body.get("refresh_token")
    if isinstance(new_refresh, str) and new_refresh.strip():
        _put_refresh(vault, tenant_id=tenant_id, person=person,
                     refresh_token=new_refresh.strip())
    ttl = _seconds_left(access, default=fallback, skew=CLOCK_SKEW_S)
    if ttl > 0:
        _put(vault, tenant_id=tenant_id, person=person, token=access, ttl=ttl,
             variant=ACCESS_VARIANT)
    TOKEN_REFRESH_TOTAL.labels("refreshed").inc()
    return access


__all__ = [
    "ACCESS_VARIANT",
    "DEFAULT_REFRESH_TTL_S",
    "ITEM_ACTOR_SERVICE_ID",
    "REFRESH_VARIANT",
    "TOKEN_REFRESH_SECONDS",
    "TOKEN_REFRESH_TOTAL",
    "actor_access_token",
    "forget_sign_in",
    "store_refresh_token",
]
