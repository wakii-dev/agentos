"""Regression: WebSocket auth must read ain-* CLIENT roles (resource_access),
not just realm_access — else the ho-agentos→ain-dev migration silently strips
every app role from the browser-capture / recording WS principals and
``sessions.manage`` 4003's (FE "Server browser has not sent any frames yet").

Both WS authenticators must authorize identically to the HTTP ``current_principal``
(which already uses ``_extract_roles`` / ``_derive_chain``).
"""
import pytest

from services.api import auth as auth_mod
from services.api.routes_sessions import _ws_authenticate
from services.api._recording_shared import ws_authenticate as recording_ws_authenticate

# An ain-dev-shaped access token payload: app roles live under the CLIENT
# (resource_access[<audience>].roles), realm_access has only default realm roles.
_AIN_CLAIMS = {
    "preferred_username": "finance.lead",
    # TD-0628: a human's tenant comes ONLY from exactly one /chains/<x> group; the
    # attribute-mapped `chain` claim is ignored (here it disagrees on purpose).
    "chain": "long_chau",
    "groups": ["/chains/fptshop"],
    "realm_access": {"roles": ["offline_access", "default-roles-ain-dev"]},
    "resource_access": {
        auth_mod.KEYCLOAK_AUDIENCE: {"roles": ["platform.admin", "finance.tax_lead"]}
    },
}


@pytest.fixture(autouse=True)
def _stub_decode(monkeypatch):
    # WS auth calls _decode_keycloak (network/JWKS) — stub it to the ain-dev shape.
    monkeypatch.setattr(auth_mod, "_decode_keycloak", lambda token: dict(_AIN_CLAIMS))
    # DEV_AUTH is False in prod-like; ensure the keycloak branch is taken.
    monkeypatch.setattr("services.api.routes_sessions.DEV_AUTH", False, raising=False)
    monkeypatch.setattr("services.api._recording_shared.DEV_AUTH", False, raising=False)


@pytest.mark.parametrize("fn", [_ws_authenticate, recording_ws_authenticate])
def test_ws_auth_reads_client_roles(fn):
    p = fn("dummy-token", allowed_roles=())
    assert "finance.tax_lead" in p.roles
    assert "platform.admin" in p.roles
    assert p.tenant_id == "fptshop"


@pytest.mark.parametrize("fn", [_ws_authenticate, recording_ws_authenticate])
def test_ws_auth_grants_sessions_manage(fn):
    from services.api.authz_evaluator import authorize

    p = fn("dummy-token", allowed_roles=())
    assert authorize(p, "sessions.manage").allow is True
