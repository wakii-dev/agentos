"""Test doubles for the embed SSO check (spec kb-chat-mobile-embed §8): an RSA key
generated in-process, a fake JWKS served through ``PyJWKClient.fetch_data`` (so the
library's cache / kid lookup and our metered subclass still run), and a token minter.
Synthetic only — no real token, claim value or host."""
from __future__ import annotations

import json
import time
import uuid

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

ISSUER = "https://identity.example.test"
JWKS_URL = f"{ISSUER}/.well-known/openid-configuration/jwks"
KID = "kid-test-1"
CLIENT_ID = "app-allowed"
TENANT_LC = "11111111-1111-4111-8111-111111111111"
TENANT_SHOP = "22222222-2222-4222-8222-222222222222"
TENANTS = [
    {"tenantid": TENANT_LC, "idp_alias": "frt-identity-lc", "group": "/chains/long_chau"},
    {"tenantid": TENANT_SHOP, "idp_alias": "frt-identity", "group": "/chains/fptshop"},
]

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwks(kid: str = KID, key=PRIVATE_KEY) -> dict:
    jwk = json.loads(RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
    return {"keys": [jwk]}


def set_embed_env(monkeypatch, **overrides: str) -> None:
    env = {
        "AGENTOS_EMBED_SSO_ISSUER": ISSUER,
        "AGENTOS_EMBED_SSO_JWKS_URL": JWKS_URL,
        "AGENTOS_EMBED_SSO_CLIENT_IDS": json.dumps([CLIENT_ID]),
        "AGENTOS_EMBED_SSO_TENANTS": json.dumps(TENANTS),
        "AGENTOS_EMBED_KEYCLOAK_CLIENT_ID": "agentos-embed-test",
        "AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET": "test-only-not-a-secret",
    }
    env.update(overrides)
    for name, value in env.items():
        monkeypatch.setenv(name, value)


def serve_jwks(monkeypatch, key_set: dict | None = None) -> list[int]:
    """Patch the JWKS fetch; returns a list that grows by one per network fetch."""
    from services.api import embed_sso

    fetches: list[int] = []
    payload = key_set or jwks()

    def _fetch(self):
        fetches.append(1)
        if self.jwk_set_cache is not None:
            self.jwk_set_cache.put(payload)
        return payload

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", _fetch)
    monkeypatch.setattr(embed_sso, "_jwks_clients", {})
    return fetches


def claims(**overrides) -> dict:
    now = int(time.time())
    base = {
        "iss": ISSUER, "client_id": CLIENT_ID, "sub": str(uuid.uuid4()),
        "tenantid": TENANT_LC, "account_name": "Test.User", "email": "Test.User@example.test",
        "iat": now, "nbf": now, "exp": now + 3600, "aud": ["identity-api"],
    }
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not None}


def mint(*, key=PRIVATE_KEY, kid: str | None = KID, alg: str = "RS256", **claim_overrides) -> str:
    headers = {"kid": kid} if kid is not None else {}
    return jwt.encode(claims(**claim_overrides), key, algorithm=alg, headers=headers)
