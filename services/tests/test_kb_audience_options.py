"""R-1 (spec kb-audience-directory-picker): ``GET /kb/audience-options`` and the one
function behind it, ``kb_audience_directory.options``.

Fake Keycloak admin REST (``_kb_directory.FakeDirectory``): the real admin client's paging
and the real ``list_groups`` walk run against it, nothing reaches a real Keycloak. Each test
is RED when its guard is removed: stop walking ``/groups/{id}/children`` ⇒ the nested-groups
test sees only the top level; drop the ``/chains/<t>`` filter ⇒ the other-tenant test lists
``/chains/long_chau``; drop the ``VALID_ROLES`` intersection ⇒ ``offline_access`` shows up;
fall back to realm-only on a client-role error ⇒ the 503 test gets a 200; cache an error ⇒
the "error is not cached" test keeps failing after the directory recovers.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.runtime import keycloak_admin_groups
from services.runtime.knowledge import kb_audience_directory as kad

from ._kb_directory import FPTSHOP_GROUPS, FPTSHOP_ROLES, FakeDirectory, install
from ._kb_doc_fixtures import ADMIN, READER, hdr
from ._kb_identity import principal

TENANT = "fptshop"


@pytest.fixture()
def directory(monkeypatch):
    return install(monkeypatch)


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _paths(entries) -> list[str]:
    return [e["value"] for e in entries]


# ── list_groups: the whole tree, flattened ───────────────────────────────────


def test_nested_groups_are_flattened_down_to_the_leaves():
    fake = FakeDirectory(groups=("/a/b/c/d", "/a/x", "/z"), page=2)  # 2/page ⇒ paging too
    found = fake.list_groups()
    assert sorted(g["path"] for g in found) == [
        "/a", "/a/b", "/a/b/c", "/a/b/c/d", "/a/x", "/z"]
    assert {g["name"] for g in found} >= {"a", "d", "z"}
    assert all(g["id"] for g in found)
    # parents come before children (BFS) and leaves are not asked for children
    order = [g["path"] for g in found]
    assert order.index("/a") < order.index("/a/b") < order.index("/a/b/c")


def test_a_group_without_children_is_not_asked_for_them():
    fake = FakeDirectory(groups=("/a/b", "/z"))
    fake.list_groups()
    asked = [path for path, op in fake.calls if op == "admin_group_children"]
    assert asked == [f"/groups/{fake._ids['/a']}/children"]  # /a/b and /z are leaves


def test_a_realm_over_the_bound_fails_loud_instead_of_a_partial_list(monkeypatch):
    monkeypatch.setattr(keycloak_admin_groups, "MAX_GROUPS", 3)
    with pytest.raises(RuntimeError, match="more than 3 groups"):
        FakeDirectory(groups=("/a/b", "/c/d", "/e")).list_groups()


# ── options(): tenant filter + roles ─────────────────────────────────────────


def test_options_lists_every_group_but_those_of_another_tenant(directory):
    found = kad.options(TENANT)
    assert _paths(found.groups) == list(FPTSHOP_GROUPS)
    assert "/chains/long_chau" not in _paths(found.groups)
    assert "/chains/long_chau/stores" not in _paths(found.groups)
    assert all(g["value"] == g["label"] for g in found.groups)
    other = _paths(kad.options("long_chau").groups)
    assert "/chains/long_chau/stores" in other and "/chains/fptshop" not in other


def test_roles_are_realm_plus_audience_client_roles_that_are_application_roles(directory):
    found = kad.options(TENANT)
    # offline_access / default-roles-* / other.app.viewer are not app roles; tenant.member is
    # implicit (server-derived, never a stored audience).
    assert _paths(found.roles) == list(FPTSHOP_ROLES)


def test_without_an_audience_client_only_realm_roles_count(monkeypatch):
    install(monkeypatch, audience_client=False)
    assert _paths(kad.options(TENANT).roles) == ["hr.lead"]


def test_known_pairs_are_the_pairs_normalize_audience_yields(directory):
    known = kad.options(TENANT).known_pairs()
    assert ("group", "/kb/hr/lead") in known and ("role", "hr.lead") in known
    assert ("group", "hr.lead") not in known and ("role", "/kb/hr/lead") not in known
    assert kad.unmatched([("all", ""), ("group", "ECOM"), ("role", "hr.lead")], known) == [
        {"kind": "group", "value": "ECOM"}]


# ── the route ────────────────────────────────────────────────────────────────


def test_the_route_returns_value_label_pairs_sorted(client, directory):
    res = client.get("/kb/audience-options", headers=hdr(ADMIN))
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"groups", "roles"}
    assert body["groups"][0] == {"value": "/AIX", "label": "/AIX"}
    assert [g["value"] for g in body["groups"]] == list(FPTSHOP_GROUPS)
    assert body["roles"] == [{"value": r, "label": r} for r in FPTSHOP_ROLES]


def test_a_plain_reader_is_403_and_no_token_is_401(client, directory):
    assert client.get("/kb/audience-options", headers=hdr(READER)).status_code == 403
    assert client.get("/kb/audience-options").status_code == 401
    assert directory.calls == []  # the permission gate ran before any directory read


def test_a_directory_that_cannot_answer_is_503_never_an_empty_list(client, directory):
    directory.fail = True
    res = client.get("/kb/audience-options", headers=hdr(ADMIN))
    assert res.status_code == 503
    assert res.json()["code"] == "KEYCLOAK_UNAVAILABLE"
    assert "groups" not in res.json()


def test_a_failed_client_role_read_is_503_not_a_realm_only_list(client, directory):
    """``_admin_users_roles.resolve_namespaces`` falls back to realm-only; a short role list
    here would turn a valid role into "not in the directory", so this must not."""
    directory.fail = {"admin_list_client_roles"}
    assert client.get("/kb/audience-options", headers=hdr(ADMIN)).status_code == 503


def test_a_missing_admin_secret_is_503(client, monkeypatch):
    from services.runtime import keycloak_client

    def _unset():
        raise keycloak_client.DirectoryUnavailableError("no secret", permanent=True)

    monkeypatch.setattr(keycloak_client, "get_keycloak_admin_client", _unset)
    kad.clear_cache()
    assert client.get("/kb/audience-options", headers=hdr(ADMIN)).status_code == 503


def test_the_route_is_mounted_on_the_real_app_without_an_api_prefix(client, directory):
    assert client.get("/api/kb/audience-options", headers=hdr(ADMIN)).status_code == 404
    assert client.get("/kb/audience-options", headers=hdr(ADMIN)).status_code == 200


# ── cache ────────────────────────────────────────────────────────────────────


def test_a_second_read_inside_the_ttl_does_not_touch_keycloak(directory):
    clock = [1000.0]
    first = kad.options(TENANT, now=lambda: clock[0])
    calls = len(directory.calls)
    clock[0] += kad.CACHE_TTL_SECONDS - 1
    assert kad.options(TENANT, now=lambda: clock[0]) is first
    assert len(directory.calls) == calls
    clock[0] += 2  # past the TTL ⇒ read again
    assert kad.options(TENANT, now=lambda: clock[0]) == first
    assert len(directory.calls) > calls


def test_the_cache_is_per_tenant(directory):
    kad.options(TENANT)
    calls = len(directory.calls)
    kad.options("long_chau")
    assert len(directory.calls) > calls


def test_an_error_is_never_cached(directory):
    directory.fail = True
    with pytest.raises(kad.DirectoryUnavailableError):
        kad.options(TENANT)
    directory.fail = False
    assert _paths(kad.options(TENANT).roles) == list(FPTSHOP_ROLES)  # recovered at once


# ── boundary: option value == the token claim retrieval matches on ───────────


def test_an_options_value_is_exactly_what_a_member_of_that_group_carries_in_the_token(directory):
    """``kb_acl_predicates`` matches ``a.value = ANY(groups)`` on the token's ``groups``
    (full path). A user in ``/kb/hr/lead`` of the directory has a token whose claim equals
    the option's ``value`` character for character — so picking it makes the document
    readable by exactly that user."""
    option = next(g for g in kad.options(TENANT).groups if g["value"] == "/kb/hr/lead")
    token = principal("nv.truong", ["kb.lead"], TENANT, groups=[option["value"]])
    assert option["value"] in token.groups
    role = next(r for r in kad.options(TENANT).roles if r["value"] == "hr.lead")
    assert role["value"] in principal("nv.hr", ["hr.lead"], TENANT).roles
