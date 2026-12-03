"""Implicit baseline role ``tenant.member`` (spec docs/specs/v3-identity-access-layer.html
R-1, design D-1..D-3).

Root cause (F-2): ``kb.read`` defaulted to ``_ALL_ROLES`` ("any app role"), so a fresh
SSO employee with a valid tenant but no hand-assigned client role got 403 everywhere.
Fix: the server derives ``tenant.member`` from exactly one verified ``/chains/<t>``
group; the RBAC matrix (DB SoT, code default) grants it kb.read + intent.route +
intent.confirm; it never rides ``_ALL_ROLES`` / open-to-all; it is never read from a
token and can never land on an admin-floor permission.

Every test below goes RED when the corresponding part of the fix is reverted.
"""
from __future__ import annotations

import time

import jwt
import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from services.api import auth_claims
from services.api import auth as auth_mod
from services.api.app import app
from services.api.auth import (
    IMPLICIT_ROLES,
    KEYCLOAK_AUDIENCE,
    VALID_ROLES,
    make_dev_token,
    principal_from_claims,
)
from services.api.authz_evaluator import authorize, capabilities_for
from services.api.permissions import PERMISSIONS, default_roles
from services.runtime import rbac_permissions_store as rbac_store

MEMBER = "tenant.member"
# OQ-1 (kb.read + intent.route + intent.confirm) + feedback.submit: spec platform-feedback
# R-13 gives every signed-in person incl. tenant.member the report channel (ecc3d137, #1809).
BASELINE = {"kb.read", "intent.route", "intent.confirm", "feedback.submit"}
_ONE = ["/chains/fptshop"]
_TWO = ["/chains/fptshop", "/chains/long_chau"]


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clean():
    rbac_store.reset_store()
    yield
    rbac_store.reset_store()


def _claims(groups=None, roles=None, **extra) -> dict:
    return {"preferred_username": "new.hire", "sub": "new.hire",
            "groups": list(groups or []), **({"roles": roles} if roles else {}), **extra}


def _dev_token(username: str = "new.hire", groups=None, roles=None,
               chain: str | None = None) -> str:
    """A dev-issuer HS256 token shaped like ``make_dev_token`` but for an identity
    that is NOT a seed user (a brand-new SSO employee)."""
    now = int(time.time())
    claims = {"iss": "agentos-dev", "aud": KEYCLOAK_AUDIENCE, "sub": username,
              "preferred_username": username, "email": "", "name": username,
              "roles": list(roles or []), "groups": list(groups or []),
              "chain": chain, "iat": now, "exp": now + 600}
    return jwt.encode(claims, auth_mod.JWT_DEV_SECRET, algorithm="HS256")


def _hdr(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _metric(outcome: str) -> float:
    return REGISTRY.get_sample_value(
        "agentos_auth_baseline_role_total", {"outcome": outcome}) or 0.0


# ── public contract (T-2 provisioner) ────────────────────────────────────────────

def test_contract_implicit_roles_symbol():
    assert IMPLICIT_ROLES == frozenset({MEMBER})
    assert MEMBER in VALID_ROLES
    # The realm/provisioner role list (T-2) excludes it.
    assert MEMBER not in set(VALID_ROLES - IMPLICIT_ROLES)


# ── derivation matrix (claims → Principal, the ONE canonical mapping) ─────────

def test_one_chain_no_app_role_gets_baseline():
    p = principal_from_claims(_claims(groups=_ONE))
    assert p.roles == [MEMBER]
    assert p.tenant_id == "fptshop"
    assert BASELINE <= set(capabilities_for(p))


@pytest.mark.parametrize("groups", [[], ["/AIX", "/teach/x"], _TWO],
                         ids=["no-group", "non-chain-groups", "two-chains"])
def test_zero_or_many_chains_get_nothing(groups):
    p = principal_from_claims(_claims(groups=groups))
    assert MEMBER not in p.roles
    assert not (BASELINE & set(capabilities_for(p)))


@pytest.mark.parametrize("claims", [
    {"roles": [MEMBER]},
    {"realm_access": {"roles": [MEMBER]}},
    {"resource_access": {KEYCLOAK_AUDIENCE: {"roles": [MEMBER]}}},
], ids=["dev-roles", "realm_access", "resource_access"])
def test_claimed_member_without_group_is_stripped(claims):
    p = principal_from_claims({"preferred_username": "x", **claims})
    assert MEMBER not in p.roles
    assert capabilities_for(p) == []


def test_claimed_member_with_group_is_not_duplicated():
    p = principal_from_claims(_claims(groups=_ONE, roles=[MEMBER]))
    assert p.roles == [MEMBER]


def test_service_token_never_gets_baseline():
    p = principal_from_claims({"azp": "agentos-runtime-fptshop", "groups": _ONE,
                               "chain": "fptshop"})
    assert p.is_service
    assert MEMBER not in p.roles


def test_explicit_app_roles_add_on_top():
    p = principal_from_claims(_claims(
        groups=_ONE, resource_access={KEYCLOAK_AUDIENCE: {"roles": ["finance.approver"]}}))
    assert p.roles == ["finance.approver", MEMBER]
    caps = set(capabilities_for(p))
    assert BASELINE <= caps
    assert "approvals.decide" in caps  # finance.approver's own right is kept


def test_dev_token_chain_claim_alone_is_not_enough(monkeypatch):
    monkeypatch.setattr(auth_claims, "DEV_AUTH", True)
    p = principal_from_claims({"iss": "agentos-dev", "chain": "fptshop", "groups": []})
    assert p.tenant_id == "fptshop"      # dev chain claim still sets the tenant …
    assert MEMBER not in p.roles         # … but never mints the baseline role


def test_dev_token_with_group_gets_baseline(monkeypatch):
    monkeypatch.setattr(auth_claims, "DEV_AUTH", True)
    p = principal_from_claims({"iss": "agentos-dev", "chain": "fptshop", "groups": _ONE})
    assert MEMBER in p.roles


def test_seed_dev_users_unchanged():
    """Seed users carry no /chains/ group ⇒ dev-auth behaviour is byte-identical."""
    p = principal_from_claims(jwt.decode(
        make_dev_token("finance.approver"), options={"verify_signature": False}))
    assert MEMBER not in p.roles


def test_derivation_outcome_metric():
    before = {o: _metric(o) for o in ("granted", "no_chain", "multi_chain", "service")}
    principal_from_claims(_claims(groups=_ONE))
    principal_from_claims(_claims(groups=[]))
    principal_from_claims(_claims(groups=_TWO))
    principal_from_claims({"azp": "agentos-runtime", "groups": _ONE})
    for outcome in before:
        assert _metric(outcome) == before[outcome] + 1, outcome


# ── D-2: no over-grant ───────────────────────────────────────────────────────

def test_member_only_gets_exactly_the_baseline():
    p = principal_from_claims(_claims(groups=_ONE))
    caps = set(capabilities_for(p))
    assert caps == BASELINE
    for key in ("workers.read", "workers.write", "uploads.create", "recording.manage",
                "teams.list", "skill.create", "workflow.create", "devices.link"):
        assert key not in caps, key


def test_member_never_in_open_to_all_or_admin_floor_defaults():
    for key, perm in PERMISSIONS.items():
        if perm.open_to_all or perm.admin_floor:
            assert MEMBER not in rbac_store.get_roles(key), key
    assert {k for k in PERMISSIONS if MEMBER in default_roles(k)} == BASELINE


def test_parameterized_model_treats_implicit_role_as_domainless():
    """Store-independent: the parameterized verdict honours the matrix naming the
    implicit role (like the global admin) — else every baseline decision would be a
    legacy-allow / parameterized-deny shadow discrepancy (the cutover gate metric)."""
    from services.api.authz_evaluator import _parameterized_allow

    member = principal_from_claims(_claims(groups=_ONE))
    member.tenant_id = None  # no assignment-row lookup: JWT-only scope
    allowed = ("finance.operator", MEMBER)
    assert _parameterized_allow(member, allowed, None) is True
    assert _parameterized_allow(member, allowed, "finance") is True
    assert _parameterized_allow(member, ("finance.operator",), None) is False


def test_baseline_never_shadow_mismatches():
    p = principal_from_claims(_claims(groups=_ONE))
    for key in PERMISSIONS:
        assert not authorize(p, key).shadow_mismatch, key


# ── HTTP: the real entry point (dev-auth decode → principal_from_claims) ──────

def test_new_hire_reads_kb_and_sees_capabilities(client):
    tok = _dev_token(groups=_ONE)
    assert client.get("/kb/conversations", headers=_hdr(tok)).status_code == 200
    me = client.get("/auth/me", headers=_hdr(tok)).json()
    assert MEMBER in me["roles"]
    assert BASELINE <= set(me["capabilities"])


@pytest.mark.parametrize("groups", [[], _TWO], ids=["no-chain", "two-chains"])
def test_no_single_chain_still_403(client, groups):
    tok = _dev_token(groups=groups, roles=[MEMBER], chain="fptshop")
    assert client.get("/kb/conversations", headers=_hdr(tok)).status_code == 403


# ── governance: the matrix (DB SoT) narrows the baseline, with audit ──────────

def test_admin_removes_member_from_kb_read(client):
    narrowed = [r for r in default_roles("kb.read") if r != MEMBER]
    before = len(rbac_store.list_history("kb.read"))
    rbac_store.set_roles("kb.read", narrowed, updated_by="admin.platform")
    history = rbac_store.list_history("kb.read")
    assert len(history) == before + 1          # exactly one audited history row
    member = principal_from_claims(_claims(groups=_ONE))
    assert authorize(member, "kb.read").allow is False
    assert client.get("/kb/conversations",
                      headers=_hdr(_dev_token(groups=_ONE))).status_code == 403


def test_member_on_admin_floor_rejected():
    floors = [k for k, p in PERMISSIONS.items() if p.admin_floor]
    assert floors
    for key in floors:
        with pytest.raises(rbac_store.RbacValidationError, match="implicit"):
            rbac_store.set_roles(key, ["platform.admin", MEMBER],
                                 updated_by="admin.platform")


def test_hand_written_admin_floor_row_cannot_grant_member():
    # A row written around the store (raw SQL) is sanitised at resolution.
    assert rbac_store._sanitise_override("rbac.admin", ["platform.admin", MEMBER]) == [
        "platform.admin"]
    assert rbac_store._sanitise_override("kb.read", [MEMBER]) == [MEMBER]
