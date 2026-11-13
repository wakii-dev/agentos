"""Auth claim-extraction tests: role union (dev / realm / client) + chain derivation
(human: exactly one /chains/<x> group only; service/dev: claim, else group), FAIL-CLOSED. Pure logic (no DB/LLM) — also
runnable standalone:

    PYTHONPATH=. AGENTOS_KEYCLOAK_AUDIENCE=agentos-api \
      .venv/bin/python -m pytest services/tests/test_auth_chain_roles.py -q
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from services.api import auth_claims
from services.api.auth import _derive_chain, _extract_roles, principal_from_claims, tenant_of


# ── Roles: union across dev top-level / legacy realm_access / shared-realm client roles ──

def test_roles_dev_token_toplevel():
    assert _extract_roles({"roles": ["platform.admin"]}) == ["platform.admin"]


def test_roles_legacy_realm_access():
    assert _extract_roles({"realm_access": {"roles": ["finance.operator"]}}) == ["finance.operator"]


def test_roles_shared_realm_client_roles():
    claims = {"resource_access": {"agentos-api": {"roles": ["builder.finance", "workflow.publish"]}}}
    assert set(_extract_roles(claims)) == {"builder.finance", "workflow.publish"}


def test_roles_union_dedup():
    claims = {
        "realm_access": {"roles": ["platform.admin"]},
        "resource_access": {"agentos-api": {"roles": ["platform.admin", "hr.lead"]}},
    }
    assert _extract_roles(claims) == ["platform.admin", "hr.lead"]  # order-preserving dedup


def test_roles_empty():
    assert _extract_roles({}) == []


# ── Chain: HARD tenant boundary, server-authoritative, FAIL-CLOSED ──

_DEV = {"iss": "agentos-dev"}
_SERVICE = {"azp": "agentos-runtime-fptshop"}


@pytest.fixture
def dev_auth_on(monkeypatch):
    monkeypatch.setattr(auth_claims, "DEV_AUTH", True)


def test_chain_from_group():
    assert _derive_chain({"groups": ["/AIX", "/chains/long_chau"]}) == "long_chau"


# TD-0628 — a HUMAN token's tenant comes ONLY from exactly one /chains/<x> group.
# Revert the fix (claim wins for everyone) → the three tests below go RED.

def test_human_chain_claim_ignored_group_wins():
    claims = {"preferred_username": "u", "chain": "fptshop", "groups": ["/chains/long_chau"]}
    assert _derive_chain(claims) == "long_chau"


def test_human_chain_claim_without_group_is_denied():
    claims = {"preferred_username": "u", "chain": "fptshop", "groups": ["/AIX"]}
    assert _derive_chain(claims) is None
    with pytest.raises(HTTPException) as exc:
        tenant_of(principal_from_claims(claims))
    assert exc.value.status_code == 403
    assert exc.value.detail["error"] == "NO_TENANT"


def test_dev_issuer_claim_not_honoured_when_dev_auth_off(monkeypatch):
    # A forged token claiming the dev issuer must NOT get claim authority in prod.
    monkeypatch.setattr(auth_claims, "DEV_AUTH", False)
    assert _derive_chain({**_DEV, "chain": "fptshop"}) is None
    assert _derive_chain({**_DEV, "chain": "fptshop", "groups": ["/chains/long_chau"]}) == "long_chau"


def test_service_token_chain_claim_wins():
    assert _derive_chain({**_SERVICE, "chain": "fptshop"}) == "fptshop"
    assert _derive_chain({**_SERVICE, "chain": "fptshop",
                          "groups": ["/chains/long_chau"]}) == "fptshop"
    assert _derive_chain({"worker_id": "w1", "chain": "fptshop"}) == "fptshop"


def test_service_token_falls_back_to_single_group():
    assert _derive_chain({**_SERVICE, "groups": ["/chains/long_chau"]}) == "long_chau"


def test_dev_token_chain_claim_wins(dev_auth_on):
    assert _derive_chain({**_DEV, "chain": "fptshop"}) == "fptshop"
    assert _derive_chain({**_DEV, "chain": "fptshop", "groups": ["/chains/long_chau"]}) == "fptshop"


def test_chain_fail_closed_none():
    assert _derive_chain({}) is None
    assert _derive_chain({"groups": ["/AIX"]}) is None


def test_chain_fail_closed_multiple():
    # membership of >1 chain group is ambiguous for a hard boundary → deny
    assert _derive_chain({"groups": ["/chains/fptshop", "/chains/long_chau"]}) is None


def test_chain_ignores_non_chain_groups():
    assert _derive_chain({"groups": ["/chains/fptshop", "/teach/x", "/AIX/sub"]}) == "fptshop"


# ── Implicit roles are server-derived ONLY (spec v3-identity-access-layer R-1) ──
# Revert the strip in _extract_roles → these go RED (a claim could mint the baseline).

@pytest.mark.parametrize("claims", [
    {"roles": ["tenant.member", "hr.lead"]},
    {"realm_access": {"roles": ["tenant.member", "hr.lead"]}},
    {"resource_access": {"agentos-api": {"roles": ["tenant.member", "hr.lead"]}}},
], ids=["dev-roles", "realm_access", "resource_access"])
def test_roles_strip_implicit_from_every_source(claims):
    assert _extract_roles(claims) == ["hr.lead"]


def test_baseline_needs_exactly_one_chain_group():
    derive = auth_claims._derive_baseline_roles
    assert derive({"groups": ["/chains/fptshop"]}, "human") == ("tenant.member",)
    assert derive({"groups": []}, "human") == ()
    assert derive({"groups": ["/chains/fptshop", "/chains/long_chau"]}, "human") == ()
    assert derive({"groups": ["/chains/fptshop"], "chain": "fptshop"}, "service") == ()
    assert derive({"chain": "fptshop"}, "human") == ()  # claim alone is not enough
