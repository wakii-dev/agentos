"""Auth claim-extraction tests: role union (dev / realm / client) + chain derivation
(explicit claim OR /chains/<x> group), FAIL-CLOSED. Pure logic (no DB/LLM) — also
runnable standalone:

    PYTHONPATH=. AGENTOPS_KEYCLOAK_AUDIENCE=agentops-api \
      .venv/bin/python -m pytest services/tests/test_auth_chain_roles.py -q
"""
from __future__ import annotations

from services.api.auth import _derive_chain, _extract_roles


# ── Roles: union across dev top-level / legacy realm_access / shared-realm client roles ──

def test_roles_dev_token_toplevel():
    assert _extract_roles({"roles": ["platform.admin"]}) == ["platform.admin"]


def test_roles_legacy_realm_access():
    assert _extract_roles({"realm_access": {"roles": ["finance.operator"]}}) == ["finance.operator"]


def test_roles_shared_realm_client_roles():
    claims = {"resource_access": {"agentops-api": {"roles": ["builder.finance", "workflow.publish"]}}}
    assert set(_extract_roles(claims)) == {"builder.finance", "workflow.publish"}


def test_roles_union_dedup():
    claims = {
        "realm_access": {"roles": ["platform.admin"]},
        "resource_access": {"agentops-api": {"roles": ["platform.admin", "hr.lead"]}},
    }
    assert _extract_roles(claims) == ["platform.admin", "hr.lead"]  # order-preserving dedup


def test_roles_empty():
    assert _extract_roles({}) == []


# ── Chain: HARD tenant boundary, server-authoritative, FAIL-CLOSED ──

def test_chain_explicit_claim():
    assert _derive_chain({"chain": "fptshop"}) == "fptshop"


def test_chain_from_group():
    assert _derive_chain({"groups": ["/AIX", "/chains/long_chau"]}) == "long_chau"


def test_chain_explicit_wins_over_group():
    assert _derive_chain({"chain": "fptshop", "groups": ["/chains/long_chau"]}) == "fptshop"


def test_chain_fail_closed_none():
    assert _derive_chain({}) is None
    assert _derive_chain({"groups": ["/AIX"]}) is None


def test_chain_fail_closed_multiple():
    # membership of >1 chain group is ambiguous for a hard boundary → deny
    assert _derive_chain({"groups": ["/chains/fptshop", "/chains/long_chau"]}) is None


def test_chain_ignores_non_chain_groups():
    assert _derive_chain({"groups": ["/chains/fptshop", "/teams/x", "/AIX/sub"]}) == "fptshop"
