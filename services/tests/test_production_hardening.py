"""Tests for production hardening items: CORS env + JWT iss/aud validation."""
from __future__ import annotations

import os
import time
from unittest.mock import patch, MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient


# ── CORS tests ───────────────────────────────────────────────────────────────

def _make_app_with_cors(origins_env: str | None = None):
    """Import app fresh with given CORS env."""
    env = {}
    if origins_env is not None:
        env["AGENTOPS_CORS_ALLOWED_ORIGINS"] = origins_env
    with patch.dict(os.environ, env, clear=False):
        # Force reimport to pick up env
        import importlib
        import services.api.app as app_mod
        importlib.reload(app_mod)
        return app_mod.app


def test_cors_default_allows_localhost():
    """Without env var, CORS defaults to localhost origins."""
    app = _make_app_with_cors(None)
    client = TestClient(app)
    resp = client.options(
        "/health",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_cors_rejects_unlisted_origin():
    """With explicit env, unlisted origins are rejected."""
    app = _make_app_with_cors("https://agentops.prod.example.com")
    client = TestClient(app)
    resp = client.options(
        "/health",
        headers={"Origin": "https://evil.com", "Access-Control-Request-Method": "GET"},
    )
    # FastAPI CORS middleware does not set allow-origin for disallowed origins
    assert resp.headers.get("access-control-allow-origin") is None


def test_cors_allows_configured_origin():
    """With explicit env, listed origin is allowed."""
    app = _make_app_with_cors("https://agentops.prod.example.com")
    client = TestClient(app)
    resp = client.options(
        "/health",
        headers={"Origin": "https://agentops.prod.example.com", "Access-Control-Request-Method": "GET"},
    )
    assert resp.headers.get("access-control-allow-origin") == "https://agentops.prod.example.com"


# ── JWT iss/aud strict validation tests ──────────────────────────────────────

def _make_rs256_token(iss: str = "http://localhost:8080/realms/ho-agentops",
                      aud: str = "agentops-api",
                      sub: str = "testuser") -> tuple[str, str]:
    """Create an RS256 token + public key for testing."""
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    now = int(time.time())
    claims = {
        "iss": iss,
        "aud": aud,
        "sub": sub,
        "preferred_username": sub,
        "email": f"{sub}@test.local",
        "name": "Test User",
        "realm_access": {"roles": ["finance.operator"]},
        "groups": ["finance.operator"],
        "iat": now,
        "exp": now + 3600,
    }
    token = jwt.encode(claims, private_key, algorithm="RS256")
    pub_pem = public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return token, pub_pem


def test_jwt_rejects_wrong_issuer():
    """In prod mode, token with wrong issuer is rejected."""
    token, pub_pem = _make_rs256_token(iss="https://evil-issuer.com/realms/bad")

    mock_jwks_client = MagicMock()
    mock_key = MagicMock()
    mock_key.key = pub_pem
    mock_jwks_client.get_signing_key_from_jwt.return_value = mock_key

    with patch("services.api.auth._get_jwks_client", return_value=mock_jwks_client), \
         patch("services.api.auth.DEV_AUTH", False):
        from services.api.auth import _decode_keycloak
        with pytest.raises(jwt.InvalidIssuerError):
            _decode_keycloak(token)


def test_jwt_rejects_wrong_audience():
    """In prod mode, token with wrong audience is rejected."""
    token, pub_pem = _make_rs256_token(aud="wrong-audience")

    mock_jwks_client = MagicMock()
    mock_key = MagicMock()
    mock_key.key = pub_pem
    mock_jwks_client.get_signing_key_from_jwt.return_value = mock_key

    with patch("services.api.auth._get_jwks_client", return_value=mock_jwks_client), \
         patch("services.api.auth.DEV_AUTH", False):
        from services.api.auth import _decode_keycloak
        with pytest.raises(jwt.InvalidAudienceError):
            _decode_keycloak(token)


def test_jwt_accepts_valid_token():
    """In prod mode, token with correct iss+aud is accepted."""
    token, pub_pem = _make_rs256_token(
        iss="http://localhost:8080/realms/ho-agentops",
        aud="agentops-api",
    )

    mock_jwks_client = MagicMock()
    mock_key = MagicMock()
    mock_key.key = pub_pem
    mock_jwks_client.get_signing_key_from_jwt.return_value = mock_key

    with patch("services.api.auth._get_jwks_client", return_value=mock_jwks_client), \
         patch("services.api.auth.DEV_AUTH", False):
        from services.api.auth import _decode_keycloak
        claims = _decode_keycloak(token)
        assert claims["sub"] == "testuser"
        assert claims["iss"] == "http://localhost:8080/realms/ho-agentops"
