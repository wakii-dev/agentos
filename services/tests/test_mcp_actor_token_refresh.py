"""#2207 — the ``item_actor_sso`` person's bearer refreshed from their SSO refresh token
(spec item-actor-sso-token-refresh, option A; ``mcp_actor_token_refresh``).

In-memory vault double (production access policy), the canonical outbound door
``http_gateway.fetch`` stubbed (no network). Red when reverted:
  * refresh grant + rotation      → ``test_refresh_mints_caches_and_rotates``
  * cache served while live       → ``test_live_cached_token_is_served_without_a_grant``
  * session ended at the IdP      → ``test_invalid_grant_drops_the_slot_and_returns_none``
  * outage is not "sign in"       → ``test_keycloak_down_is_a_retryable_timeout``
  * platform client refused       → ``test_rejected_platform_client_is_loud_and_keeps_the_token``
  * not configured                → ``test_not_configured_warns_once_and_returns_none``
  * TTL from ``exp`` / 12 h       → ``test_refresh_ttl_follows_exp_or_twelve_hours``
  * a new sign-in beats the cache → ``test_storing_a_new_sign_in_drops_the_cached_access_token``
  * tenant + person scoped        → ``test_slot_is_per_tenant_and_person``
  * no token in logs              → ``test_no_token_value_reaches_the_log``
"""
from __future__ import annotations

import base64
import json
import logging
import time

import pytest
from prometheus_client import REGISTRY

from services.runtime.api_credentials import _cache_kind, api_secret_key, op_ref
from services.runtime.tools import http_gateway
from services.runtime.tools import mcp_actor_token_refresh as refresh
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_client_hub import McpCallError

TENANT, OTHER_TENANT = "fptshop", "long_chau"
PERSON, OTHER = "monitor.sub", "someone.else"
REALM = "http://kc.test/realms/ain-dev"
CLIENT_ID = "agentos-bff"
CLIENT_SECRET = "test-client-secret-not-real"  # synthetic test value


def _jwt(exp: float | None, tag: str = "x") -> str:
    """A synthetic, unsigned JWT-shaped string (test-only, not a credential)."""
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    claims = {"sub": tag} if exp is None else {"exp": int(exp), "sub": tag}
    return f"{part({'alg': 'none'})}.{part(claims)}.sig"


# Minted at IMPORT: a full-suite run collects long before these tests run (the CI run took
# >5 min, so an AT living 300 s was already past ``exp - CLOCK_SKEW_S`` and never cached).
# Hours of life keep every assertion about them independent of the suite's wall clock.
RT1 = _jwt(time.time() + 6 * 3600, "rt1")
RT2 = _jwt(time.time() + 6 * 3600, "rt2")
AT1 = _jwt(time.time() + 3600, "at1")
AT2 = _jwt(time.time() + 3600, "at2")


@pytest.fixture
def vault():
    from services.tests._session_vault_double import TestSessionVault

    return TestSessionVault()


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("AGENTOS_KEYCLOAK_INTERNAL_URL", REALM + "/")
    monkeypatch.setenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setattr(refresh, "RETRY_BASE_DELAY_S", 0.0)
    monkeypatch.setattr(refresh, "_warned_not_configured", False)


class _Keycloak:
    """Stub of the ONE outbound door: answers queued responses, records each request."""

    def __init__(self, monkeypatch, *answers) -> None:
        self.calls: list[dict] = []
        self.answers = list(answers)

        async def fake_fetch(client, method, url, *, cap, policy, headers=None, params=None,
                             json_body=None, data=None, auth=None):
            self.calls.append({"method": method, "url": url, "data": dict(data or {}),
                               "trusted": policy.trusted_hosts})
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            if isinstance(answer, Exception):
                raise answer
            status, body = answer
            return HttpFetchResult(status_code=status, body=json.dumps(body).encode())

        monkeypatch.setattr(http_gateway, "fetch", fake_fetch)


def _ok(access: str = AT1, refresh_token: str | None = RT2) -> tuple[int, dict]:
    body = {"access_token": access, "expires_in": 300, "token_type": "Bearer"}
    if refresh_token:
        body["refresh_token"] = refresh_token
    return 200, body


def _count(outcome: str) -> float:
    return REGISTRY.get_sample_value("agentos_item_actor_token_refresh_total",
                                     {"outcome": outcome}) or 0.0


def _slot(vault, variant: str, *, tenant: str = TENANT, person: str = PERSON) -> dict | None:
    key = api_secret_key(tenant, op_ref(refresh.TOKEN_OWNER, person), _cache_kind(variant))
    return vault._store.get(key)  # noqa: SLF001 - inspect the double's row


def _stored(vault, variant: str, **kw) -> str | None:
    from services.runtime.api_credentials import load_cached_token

    tenant, person = kw.get("tenant", TENANT), kw.get("person", PERSON)
    return load_cached_token(vault, tenant_id=tenant, op_ref=op_ref(refresh.TOKEN_OWNER, person),
                             variant=variant, caller_kind="service",
                             caller_worker_id=refresh.ITEM_ACTOR_SERVICE_ID)


def _token(vault, **kw) -> str | None:
    return refresh.actor_access_token(vault, tenant_id=kw.get("tenant", TENANT),
                                      person=kw.get("person", PERSON))


def test_refresh_mints_caches_and_rotates(vault, configured, monkeypatch):
    kc = _Keycloak(monkeypatch, _ok())
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)
    before = _count("refreshed")

    assert _token(vault) == AT1
    assert len(kc.calls) == 1
    call = kc.calls[0]
    assert call["method"] == "POST" and call["url"] == REALM + refresh.TOKEN_PATH
    assert call["data"] == {"grant_type": "refresh_token", "refresh_token": RT1,
                            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}
    assert call["trusted"] == frozenset({"kc.test"})
    assert _stored(vault, refresh.REFRESH_VARIANT) == RT2  # rotated: the NEW token is kept
    assert _stored(vault, refresh.ACCESS_VARIANT) == AT1
    assert _count("refreshed") == before + 1


def test_live_cached_token_is_served_without_a_grant(vault, configured, monkeypatch):
    kc = _Keycloak(monkeypatch, _ok())
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)
    assert _token(vault) == AT1
    before = _count("cache_hit")

    assert _token(vault) == AT1
    assert len(kc.calls) == 1
    assert _count("cache_hit") == before + 1


def test_cached_token_ttl_stops_before_exp(vault, configured, monkeypatch):
    _Keycloak(monkeypatch, _ok())
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)
    _token(vault)
    exp = json.loads(base64.urlsafe_b64decode(AT1.split(".")[1] + "=="))["exp"]
    row = _slot(vault, refresh.ACCESS_VARIANT)
    assert row is not None
    assert row["expires_at"] <= exp - refresh.CLOCK_SKEW_S + 1


def test_invalid_grant_drops_the_slot_and_returns_none(vault, configured, monkeypatch):
    kc = _Keycloak(monkeypatch, (400, {"error": "invalid_grant",
                                      "error_description": "Session not active"}))
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)
    before = _count("invalid_grant")

    assert _token(vault) is None
    assert _stored(vault, refresh.REFRESH_VARIANT) is None
    assert _count("invalid_grant") == before + 1
    assert _token(vault) is None  # nothing left to refresh: no second grant
    assert len(kc.calls) == 1


@pytest.mark.parametrize("failure", [
    (503, {"error": "unavailable"}),
    "network",
])
def test_keycloak_down_is_a_retryable_timeout(vault, configured, monkeypatch, failure):
    import httpx

    from services.runtime.activities.api_fetch import ApiFetchError

    if failure == "network":
        error = ApiFetchError("connect failed")
        error.__cause__ = httpx.ConnectError("refused")
        failure = error
    kc = _Keycloak(monkeypatch, failure)
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)
    before = _count("error")

    with pytest.raises(McpCallError) as caught:
        _token(vault)
    assert caught.value.reason == "timeout" and caught.value.retryable
    assert len(kc.calls) == refresh.ATTEMPTS
    assert _stored(vault, refresh.REFRESH_VARIANT) == RT1  # an outage never drops the token
    assert _count("error") == before + 1


def test_rejected_platform_client_is_loud_and_keeps_the_token(vault, configured, monkeypatch):
    _Keycloak(monkeypatch, (401, {"error": "invalid_client"}))
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)

    with pytest.raises(McpCallError) as caught:
        _token(vault)
    assert caught.value.reason == "auth" and not caught.value.retryable
    assert "invalid_client" in str(caught.value)
    assert _stored(vault, refresh.REFRESH_VARIANT) == RT1  # not the person's fault


def test_not_configured_warns_once_and_returns_none(vault, monkeypatch, caplog):
    monkeypatch.delenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID", raising=False)
    monkeypatch.delenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("AGENTOS_KEYCLOAK_INTERNAL_URL", REALM)
    monkeypatch.setattr(refresh, "_warned_not_configured", False)
    kc = _Keycloak(monkeypatch, _ok())
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)
    before = _count("not_configured")

    with caplog.at_level(logging.WARNING, logger=refresh.logger.name):
        assert _token(vault) is None
        assert _token(vault) is None
    assert kc.calls == []
    assert _count("not_configured") == before + 2
    warnings = [r for r in caplog.records if "not configured" in r.getMessage()]
    assert len(warnings) == 1


def test_client_id_is_configurable_and_defaults_to_the_bff_client(monkeypatch):
    """Red when the getter returns "" for an unset env (the local lane would lose refresh)
    or ignores the env (dev EKS runs the BFF under another client id)."""
    from services.api.config_infra import get_item_actor_oidc_client_id

    monkeypatch.delenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID", raising=False)
    assert get_item_actor_oidc_client_id() == "agentos-bff"
    monkeypatch.setenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID", "  ")
    assert get_item_actor_oidc_client_id() == "agentos-bff"
    monkeypatch.setenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID", " ain-dev-bff ")
    assert get_item_actor_oidc_client_id() == "ain-dev-bff"


def test_refresh_ttl_follows_exp_or_twelve_hours(vault):
    exp = time.time() + 7200
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON,
                                refresh_token=_jwt(exp, "rt-exp"))
    assert abs(_slot(vault, refresh.REFRESH_VARIANT)["expires_at"] - exp) <= 2

    refresh.store_refresh_token(vault, tenant_id=TENANT, person=OTHER,
                                refresh_token="opaque-refresh-token-value")
    row = _slot(vault, refresh.REFRESH_VARIANT, person=OTHER)
    assert abs(row["expires_at"] - (time.time() + refresh.DEFAULT_REFRESH_TTL_S)) <= 5

    refresh.store_refresh_token(vault, tenant_id=OTHER_TENANT, person=PERSON,
                                refresh_token=_jwt(time.time() - 10, "rt-dead"))
    assert _slot(vault, refresh.REFRESH_VARIANT, tenant=OTHER_TENANT) is None


def test_storing_a_new_sign_in_drops_the_cached_access_token(vault, configured, monkeypatch):
    kc = _Keycloak(monkeypatch, _ok(AT1, RT2), _ok(AT2, None))
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)
    assert _token(vault) == AT1

    # the person signs in again (e.g. after the gateway refused the old session)
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)
    assert _token(vault) == AT2
    assert [c["data"]["refresh_token"] for c in kc.calls] == [RT1, RT1]
    assert _stored(vault, refresh.REFRESH_VARIANT) == RT1  # no rotation offered: kept


def test_slot_is_per_tenant_and_person(vault, configured, monkeypatch):
    kc = _Keycloak(monkeypatch, _ok())
    refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)

    assert _token(vault, tenant=OTHER_TENANT) is None
    assert _token(vault, person=OTHER) is None
    assert kc.calls == []


@pytest.mark.parametrize("kwargs", [
    {"tenant_id": "", "person": PERSON, "refresh_token": RT1},
    {"tenant_id": TENANT, "person": " ", "refresh_token": RT1},
    {"tenant_id": TENANT, "person": PERSON, "refresh_token": ""},
])
def test_store_rejects_empty_input(vault, kwargs):
    with pytest.raises(ValueError):
        refresh.store_refresh_token(vault, **kwargs)


def test_no_token_value_reaches_the_log(vault, configured, monkeypatch, caplog):
    _Keycloak(monkeypatch, _ok(), (400, {"error": "invalid_grant"}))
    with caplog.at_level(logging.DEBUG):
        refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT1)
        assert _token(vault) == AT1
        refresh.store_refresh_token(vault, tenant_id=TENANT, person=PERSON, refresh_token=RT2)
        assert _token(vault) is None
    for secret in (RT1, RT2, AT1, CLIENT_SECRET):
        assert secret not in caplog.text
