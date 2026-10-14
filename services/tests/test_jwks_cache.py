"""JWKS caching at the API (spec enterprise-scale-25k R-16 / T-10).

At 25k employees a Keycloak JWKS fetch PER request would hammer the IdP. The API
uses PyJWKClient with an explicit TTL cache (``_JWKS_CACHE_TTL_S``) + refresh-on-
kid-miss. These tests exercise the REAL client (not a mock of it — the production
hardening tests already cover that) and mock ONLY the network fetch, counting it, to
prove:

1. the JWK set is fetched ONCE and reused across many token verifications (no per-
   request Keycloak call);
2. a token signed with a NEW kid (key rotation) triggers exactly one refresh and
   then verifies — so a rotation is picked up immediately, between TTL expiries;
3. the client is actually configured with the explicit cache TTL.
"""
from __future__ import annotations

import json
import time
import urllib.request

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from services.api import auth


def _keypair():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _jwk(public_key, kid: str) -> dict:
    jwk = json.loads(RSAAlgorithm.to_jwk(public_key))
    jwk.update(kid=kid, use="sig", alg="RS256")
    return jwk


def _token(private_key, kid: str) -> str:
    now = int(time.time())
    claims = {
        "iss": auth.settings.keycloak_issuer,
        "aud": auth.KEYCLOAK_AUDIENCE,
        "sub": "u1", "preferred_username": "u1",
        "iat": now, "exp": now + 3600,
    }
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": kid})


class _FakeResp:
    """Minimal context-manager response that ``json.load(response)`` can read."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self, *a, **k) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a) -> bool:
        return False


@pytest.fixture
def jwks_net(monkeypatch):
    """Mock the JWKS network fetch + count calls; reset the client singleton.

    Yields a controller: ``.set(jwks_dict)`` swaps what the endpoint returns and
    ``.calls`` is the number of fetches made.
    """
    state = {"body": b"{}", "calls": 0}

    def fake_urlopen(req, *a, **k):
        state["calls"] += 1
        return _FakeResp(state["body"])

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(auth.settings, "keycloak_jwks_url", "https://kc.test/jwks")
    auth._jwks_client = None  # force a fresh client bound to the fake fetch

    class _Ctl:
        def set(self, jwks: dict) -> None:
            state["body"] = json.dumps(jwks).encode()

        @property
        def calls(self) -> int:
            return state["calls"]

    try:
        yield _Ctl()
    finally:
        auth._jwks_client = None  # never leak the fake-bound client to other tests


def test_jwk_set_fetched_once_across_many_verifications(jwks_net):
    """No Keycloak call per request — the set is cached after the first fetch."""
    key = _keypair()
    jwks_net.set({"keys": [_jwk(key.public_key(), "kid-1")]})
    token = _token(key, "kid-1")

    for _ in range(10):
        claims = auth._decode_keycloak(token)
        assert claims["sub"] == "u1"

    assert jwks_net.calls == 1, f"expected 1 JWKS fetch, got {jwks_net.calls}"


def test_kid_rotation_triggers_one_refresh_then_verifies(jwks_net):
    """A new kid (key rotation) is picked up via refresh-on-miss, not per-request."""
    key1 = _keypair()
    jwks_net.set({"keys": [_jwk(key1.public_key(), "kid-1")]})
    tok1 = _token(key1, "kid-1")
    auth._decode_keycloak(tok1)                 # fetch #1 (caches kid-1)
    auth._decode_keycloak(tok1)                 # cached — still 1
    assert jwks_net.calls == 1

    # Rotate: a brand-new key with kid-2; the endpoint now serves both.
    key2 = _keypair()
    jwks_net.set({"keys": [_jwk(key1.public_key(), "kid-1"),
                           _jwk(key2.public_key(), "kid-2")]})
    tok2 = _token(key2, "kid-2")
    claims = auth._decode_keycloak(tok2)        # miss → ONE refresh → verifies
    assert claims["sub"] == "u1"
    assert jwks_net.calls == 2, f"expected exactly 1 refresh, total 2 fetches, got {jwks_net.calls}"

    # The rotated key is now cached too — no further fetch.
    auth._decode_keycloak(tok2)
    assert jwks_net.calls == 2


def test_client_is_configured_with_explicit_cache_ttl(jwks_net):
    """The explicit TTL cache is wired (not left to a library default)."""
    client = auth._get_jwks_client()
    assert client.jwk_set_cache is not None, "JWK set cache must be enabled"
    assert client.jwk_set_cache.lifespan == auth._JWKS_CACHE_TTL_S
