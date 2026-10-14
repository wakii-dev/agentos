"""Offline detector for the ain-dev Keycloak provisioner (fix: agentops-admin client).

Root cause of the CI /admin/users outage was that ``infra/keycloak/provision_ain_realm.py``
(the ain-dev realm provisioner) never declared the ``agentops-admin`` confidential client
nor granted its service account the realm-management roles the Admin REST client needs —
so the client-credentials grant 401'd. The consumer-side suite (``test_admin_users.py``)
passes with an in-memory FakeAdminClient and therefore CANNOT catch a provisioning gap.

These tests are the missing detector: they assert — purely offline, no live Keycloak —
that the provisioner's declared desired-state matches the contract the API consumer
(``services.runtime.keycloak_client.KeycloakAdminClient``) depends on. Derived from the
CONTRACT (what the feature needs), not from the fix code, so reverting the fix turns them
red:
  • drop ``agentops-admin`` from ``desired_clients()``        → test_admin_client_is_declared RED
  • drop a role from ``ADMIN_REALM_MGMT_ROLES``               → test_admin_sa_roles_* RED
  • rename the client away from the consumer's ``_CLIENT_ID`` → test_client_id_matches_consumer RED
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

# The realm-management roles the /admin/users feature requires. This is the CONTRACT
# (independent of the module under test): list/create/enable/delete/reset-password +
# role-mapping reads need view-users/manage-users/query-users; GET /roles/{name} (RoleRep
# lookup before assigning a realm role) is gated by view-realm. Mirrors the authoritative
# prod provisioner provision-keycloak.sh §5c + realm-export.json.
_CONTRACT_ADMIN_ROLES = {"view-users", "manage-users", "query-users", "view-realm"}

_MODULE_PATH = (
    Path(__file__).resolve().parents[2] / "infra" / "keycloak" / "provision_ain_realm.py"
)


def _load_provisioner():
    """Import the standalone ops CLI by file path (it is not an importable package).

    Safe: the module guards execution behind ``if __name__ == '__main__'`` so importing
    it only defines the pure-data helpers (desired_clients / plan / ADMIN_REALM_MGMT_ROLES).
    """
    spec = importlib.util.spec_from_file_location("provision_ain_realm", _MODULE_PATH)
    assert spec and spec.loader, f"cannot load module spec from {_MODULE_PATH}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def prov():
    return _load_provisioner()


def _admin_client_spec(prov) -> dict:
    return next(
        (c for c in prov.desired_clients() if c["clientId"] == "agentops-admin"), None
    )


def test_admin_client_is_declared(prov):
    """The confidential service-account client the Admin REST feature authenticates as
    MUST be in the provisioner's desired state (its absence was the root-cause bug)."""
    spec = _admin_client_spec(prov)
    assert spec is not None, "agentops-admin missing from desired_clients() — the fix is reverted"
    # Confidential + service-account enabled; never a public/standard-flow client.
    assert spec["publicClient"] is False
    assert spec["serviceAccountsEnabled"] is True
    assert spec.get("standardFlowEnabled", False) is False
    assert spec.get("directAccessGrantsEnabled", False) is False


def test_admin_sa_roles_match_contract(prov):
    """The SA role grant must cover EXACTLY the realm-management roles the feature needs —
    no missing role (feature 401/403s) and no over-grant (least privilege)."""
    assert set(prov.ADMIN_REALM_MGMT_ROLES) == _CONTRACT_ADMIN_ROLES


def test_plan_surfaces_admin_client_and_roles(prov):
    """``--plan`` output (operator-visible desired state) advertises the admin client and
    its SA roles, so a dry inspection reveals a drift before any apply."""
    p = prov.plan()
    assert "agentops-admin" in p["clients"]
    assert set(p["agentops-admin_sa_realm_mgmt_roles"]) == _CONTRACT_ADMIN_ROLES


def test_client_id_matches_consumer(prov):
    """Boundary: the provisioned clientId MUST equal the id the API consumer authenticates
    as — a rename on either side silently breaks client-credentials auth."""
    from services.runtime.keycloak_client import KeycloakAdminClient

    ids = {c["clientId"] for c in prov.desired_clients()}
    assert KeycloakAdminClient._CLIENT_ID in ids
