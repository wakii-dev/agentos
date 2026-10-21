"""Admin-users tenant-group writer (spec v3-sso-login R-1 follow-up, TD-0628).

A human token's tenant is ONLY the single ``/chains/<tenant>`` group, so every admin
write that sets a tenant must leave the user in exactly that group. Uses the in-memory
``FakeAdminClient`` from ``test_admin_users`` (no real Keycloak).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import services.runtime.keycloak_client as kc_mod
from services.api._admin_users_chain import (
    ChainGroupMissingError,
    backfill_chain_groups,
    chain_of_groups,
    sync_chain_group,
)
from services.api.app import app
from services.tests.test_admin_users import ADMIN_USERNAME, FakeAdminClient, _headers


@pytest.fixture
def fake(monkeypatch):
    client = FakeAdminClient()
    monkeypatch.setattr(kc_mod, "get_keycloak_admin_client", lambda: client)
    return client


@pytest.fixture
def api():
    return TestClient(app)


def _uid(fake, username):
    return next(u["id"] for u in fake.users.values() if u["username"] == username)


# ── create → group set ───────────────────────────────────────────────────────

def test_create_user_joins_exactly_one_chain_group(fake, api):
    body = {"username": "new.user", "email": "new.user@local", "chain": "long_chau",
            "roles": ["finance.operator"]}
    resp = api.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 201, resp.text
    uid = resp.json()["id"]
    assert fake.group_paths(uid) == ["/chains/long_chau"]
    assert chain_of_groups(fake.get_user_groups(uid)) == "long_chau"
    assert fake.users[uid]["attributes"]["chain"] == ["long_chau"]  # compat attribute kept


def test_create_user_missing_chain_group_fails_loud_before_create(fake, api):
    del fake.groups["/chains/fptshop"]
    before = set(fake.users)
    body = {"username": "orphan", "email": "orphan@local", "chain": "fptshop", "roles": []}
    resp = api.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "CONFIGURATION_REQUIRED"
    assert "/chains/fptshop" in resp.json()["detail"]
    assert set(fake.users) == before  # nothing created, no tenant-less user left behind
    assert "/chains/fptshop" not in fake.groups  # never auto-created


def test_create_user_rolls_back_when_group_join_fails(fake, api):
    def _boom(uid, gid):
        raise RuntimeError("keycloak 500")
    fake.add_user_to_group = _boom
    body = {"username": "halfbaked", "email": "half@local", "chain": "fptshop", "roles": []}
    resp = api.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 503
    assert not any(u["username"] == "halfbaked" for u in fake.users.values())


# ── change tenant → old group removed, new group added ───────────────────────

def test_sync_change_tenant_swaps_groups_and_keeps_unrelated(fake):
    uid = _uid(fake, "finance.lead")
    for path in ("/chains/fptshop", "/chains/fptshop/hq", "/finance.operator"):
        fake.add_user_to_group(uid, fake.groups[path]["id"])
    assert sync_chain_group(fake, uid, "long_chau") is True
    # every fptshop chain group gone (incl. sub-group), long_chau added, others untouched
    assert fake.group_paths(uid) == ["/chains/long_chau", "/finance.operator"]
    assert sync_chain_group(fake, uid, "long_chau") is False  # idempotent


def test_sync_same_tenant_keeps_subgroup(fake):
    uid = _uid(fake, "finance.lead")
    fake.add_user_to_group(uid, fake.groups["/chains/fptshop/hq"]["id"])
    sync_chain_group(fake, uid, "fptshop")
    assert fake.group_paths(uid) == ["/chains/fptshop", "/chains/fptshop/hq"]
    assert chain_of_groups(fake.get_user_groups(uid)) == "fptshop"


def test_sync_missing_group_raises_without_writing(fake):
    uid = _uid(fake, "finance.lead")
    fake.add_user_to_group(uid, fake.groups["/chains/long_chau"]["id"])
    with pytest.raises(ChainGroupMissingError):
        sync_chain_group(fake, uid, "nope")
    assert fake.group_paths(uid) == ["/chains/long_chau"]  # old tenant not stripped


# ── backfill: same code path, idempotent ─────────────────────────────────────

def test_backfill_fixes_attribute_only_users_and_is_idempotent(fake):
    lines: list[str] = []
    dry = backfill_chain_groups(fake, apply=False, log=lines.append)
    assert sorted(dry.fixed) == ["admin.platform", "finance.lead"]
    assert fake.members == {}  # dry-run writes nothing

    rep = backfill_chain_groups(fake, apply=True, log=lines.append)
    assert sorted(rep.fixed) == ["admin.platform", "finance.lead"]
    assert fake.group_paths(_uid(fake, "finance.lead")) == ["/chains/fptshop"]
    assert fake.group_paths(_uid(fake, "admin.platform")) == ["/chains/long_chau"]

    again = backfill_chain_groups(fake, apply=True, log=lines.append)
    assert again.fixed == [] and sorted(again.ok) == ["admin.platform", "finance.lead"]


def test_backfill_reports_missing_group_and_skips_chainless(fake):
    del fake.groups["/chains/long_chau"]
    fake.users["uid-x"] = {"id": "uid-x", "username": "svc", "attributes": {}, "_roles": []}
    rep = backfill_chain_groups(fake, apply=True, log=lambda _l: None)
    assert rep.failed == ["admin.platform"]
    assert rep.skipped == ["svc"]
    assert rep.fixed == ["finance.lead"]
