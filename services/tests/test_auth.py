"""Auth/login tests."""
from __future__ import annotations

import jwt
import pytest

from services.api.auth import login, JWT_DEV_SECRET, KEYCLOAK_AUDIENCE
from fastapi import HTTPException


def test_login_seeded_user():
    r = login("finance.lead", "demo")
    assert "access_token" in r
    claims = jwt.decode(r["access_token"], JWT_DEV_SECRET, algorithms=["HS256"],
                        audience=KEYCLOAK_AUDIENCE)
    assert "finance.tax_lead" in claims["roles"]


def test_login_keycloak_branch_unions_client_roles(monkeypatch):
    """Regression (fix/auth-login-roles-ain-realm): the Keycloak branch of login()
    MUST build the response ``user.roles`` via the canonical ``_extract_roles`` union
    — NOT ``realm_access.roles`` alone.

    On the shared ain-* realm the app roles are CLIENT roles under
    ``resource_access[<audience>].roles``; ``realm_access`` carries only default
    realm roles. Reading ``realm_access`` alone strips every app role from the login
    response, so the FE (which gates menus off the login response ``user.roles`` via
    ``setUser``) hides the admin/finance affordances. This is the CI/UAT-only symptom
    — local kind uses realm roles, so it never reproduced there.

    Revert the one-line fix (``realm_access.roles`` only) → this test goes RED.
    """
    import httpx

    from services.api import auth as auth_mod

    # ain-dev-shaped access token: app roles live under the CLIENT (resource_access),
    # realm_access has only default realm roles.
    kc_claims = {
        "preferred_username": "finance.lead",
        "email": "finance.lead@fptshop",
        "name": "Finance Lead",
        "chain": "fptshop",
        "realm_access": {"roles": ["offline_access", "default-roles-ain-dev"]},
        "resource_access": {
            auth_mod.KEYCLOAK_AUDIENCE: {"roles": ["platform.admin", "finance.tax_lead"]}
        },
    }
    access_token = jwt.encode(kc_claims, "unused-signing-key", algorithm="HS256")

    class _FakeTokenResp:
        status_code = 200

        def json(self):
            return {"access_token": access_token}

    # Force the Keycloak (prod) branch and stub the ROPC token call (no network).
    monkeypatch.setattr(auth_mod, "DEV_AUTH", False)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _FakeTokenResp())

    roles = login("finance.lead", "demo")["user"]["roles"]

    # Client roles (ain-* shared realm) MUST be present — the whole point of the fix.
    assert "platform.admin" in roles
    assert "finance.tax_lead" in roles
    # Legacy realm roles still unioned in (no data lost by the fix).
    assert "default-roles-ain-dev" in roles


def test_login_bad_password():
    with pytest.raises(HTTPException):
        login("finance.lead", "wrong")


def test_login_unknown_user():
    with pytest.raises(HTTPException):
        login("ghost", "demo")
