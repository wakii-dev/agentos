"""#1974: the approver lookup reads the same roles sign-in reads — realm roles AND the
AgentOS app roles on the audience client (shared ain-* realm keeps app roles there).

E2E TADS-66736: khaidd3 holds ``agentos-api`` / ``ams.approver`` (a client role) and was
refused as SR-10.1 approver because the lookup read realm roles only. No database needed.
"""
from __future__ import annotations

import contextlib


class _Client:
    def __init__(self, realm, client_roles, defined, groups=("/chains/fptshop",)):
        self.realm, self.client_roles, self.defined = realm, client_roles, defined
        self.groups = groups

    def get_user_groups(self, uid):
        return [{"id": p, "path": p} for p in self.groups]

    def get_user_realm_roles(self, uid):
        return [{"name": n} for n in self.realm]

    def get_client_uuid(self, client_id):
        return "cuid-1"

    def list_client_roles(self, cuid):
        return [{"name": n} for n in self.defined]

    def get_user_client_roles(self, uid, cuid):
        return [{"name": n} for n in self.client_roles]


def _identity(monkeypatch, client, user=None):
    import services.runtime.keycloak_client as kc
    from services.runtime import dataset_read_access as dra

    monkeypatch.setattr(kc, "find_enabled_user", lambda u: user if user is not None else {
        "id": "u1", "attributes": {"chain": ["long_chau"]}})
    monkeypatch.setattr(kc, "get_keycloak_admin_client", lambda: client)
    monkeypatch.setattr(kc, "directory_errors", contextlib.nullcontext)
    return dra._current_identity("khaidd3")


def test_client_app_role_counts_like_at_sign_in(monkeypatch):
    roles, tenant = _identity(monkeypatch, _Client(["default-roles-ain-dev"], ["ams.approver"],
                                                   ["ams.approver", "ams.operator"]))
    assert "ams.approver" in roles and "default-roles-ain-dev" in roles
    assert tenant == "fptshop"


def test_a_client_role_that_is_not_an_app_role_is_ignored(monkeypatch):
    roles, _ = _identity(monkeypatch, _Client([], ["uma_protection"], ["uma_protection"]))
    assert "uma_protection" not in roles


def test_unknown_user_is_none(monkeypatch):
    assert _identity(monkeypatch, _Client([], [], []), user={}) is None


def test_tenant_is_the_one_chain_group_not_the_attribute(monkeypatch):
    """#2070: same rule as login — exactly one /chains/<t> group; the attribute is ignored."""
    _, tenant = _identity(monkeypatch, _Client([], [], [], groups=("/kb/ams/author",)))
    assert tenant == ""
    _, tenant = _identity(monkeypatch, _Client([], [], [], groups=(
        "/chains/fptshop", "/chains/long_chau")))
    assert tenant == ""
    _, tenant = _identity(monkeypatch, _Client([], [], [], groups=("/chains/long_chau/hn",)))
    assert tenant == "long_chau"
