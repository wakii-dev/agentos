"""``/workers/{worker_id}/members`` — the O-3 write surface, over HTTP.

The screen behind it is "Quản lý mở hồ sơ 'An Đối Soát' → thêm thành viên". These
tests pin the contract the handoff hands to the portal (paths, bodies, statuses,
error codes) and the three gates: permission → visibility (404) → ownership (403).

Real app + real PostgreSQL (PG-only, rules §5.1): the idempotency guarantee is a
PARTIAL UNIQUE INDEX and the soft-delete is ``COALESCE(revoked_at, NOW())``, neither
of which a double would reproduce.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from services.runtime.migrations.worker_members import apply_postgres

TENANT = "fptshop"
#: Seed users of the dev-auth realm.
OWNER = "finance.lead"
STRANGER = "finance.auditor"


@pytest.fixture
def app_client(pg_store):
    """App on a real cloned PG DB with the members router mounted.

    ``include_router`` here is the test-local stand-in for handoff IR-2 (the
    orchestrator owns ``_app_bootstrap.py``). It mounts the SAME router object the
    IR mounts, so this exercises the real endpoints — and when the IR lands, the
    only thing that changes is who calls ``include_router``.
    """
    with pg_store._conn() as c:
        apply_postgres(c)
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        import importlib

        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        from services.api.routes_worker_members import router as members_router

        if not any(getattr(r, "path", "") == "/workers/{worker_id}/members"
                   for r in app_mod.app.routes):
            app_mod.app.include_router(members_router)
        try:
            yield TestClient(app_mod.app, raise_server_exceptions=False), pg_store
        finally:
            importlib.reload(app_mod)


def _auth(client: TestClient, username: str = OWNER) -> dict:
    resp = client.post("/auth/login",
                       json={"username": username, "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _worker(store, worker_id="wk_profile", *, owner=OWNER, visibility="personal"):
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO workers (worker_id, tenant_id, display_name, "
               "owner_sub, visibility) VALUES (?, ?, ?, ?, ?)",
            (worker_id, TENANT, f"An {worker_id}", owner, visibility))
    return worker_id


def _unit(store, unit_id="ou_tbperm", slug="tb-perm-unit",
          name="Phòng Tài chính"):
    """A unit of this test's own (the app bootstrap already seeds common slugs, and
    ``uq_org_units_tenant_slug`` would reject a collision)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO org_units (id, tenant_id, slug, name) "
                       "VALUES (?, ?, ?, ?)", (unit_id, TENANT, slug, name))
    return unit_id


# ── GET ──────────────────────────────────────────────────────────────────────

def test_an_unassigned_worker_reports_an_empty_roster_honestly(app_client):
    """``has_roster: false`` is the UI's signal that the worker is not restricted
    yet (``may_run`` → ``legacy_no_roster``) — hiding it would make the gate look
    broken when it is simply unconfigured."""
    client, store = app_client
    _worker(store)
    resp = client.get("/workers/wk_profile/members", headers=_auth(client))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body == {"worker_id": "wk_profile", "members": [], "count": 0,
                    "has_roster": False, "can_manage": True}


def test_get_members_returns_the_documented_shape(app_client):
    client, store = app_client
    _worker(store)
    _unit(store)
    headers = _auth(client)
    client.post("/workers/wk_profile/members", headers=headers,
                json={"member_kind": "user", "member_ref": "an.toan",
                      "role": "approver"})
    client.post("/workers/wk_profile/members", headers=headers,
                json={"member_kind": "org_unit", "member_ref": "ou_tbperm",
                      "role": "user"})

    body = client.get("/workers/wk_profile/members", headers=headers).json()
    assert body["count"] == 2 and body["has_roster"] is True
    by_ref = {m["member_ref"]: m for m in body["members"]}
    assert set(by_ref) == {"an.toan", "ou_tbperm"}
    person = by_ref["an.toan"]
    assert set(person) == {"id", "worker_id", "tenant_id", "member_kind",
                           "member_ref", "member_label", "role", "granted_by",
                           "granted_at", "revoked_at"}
    assert person["role"] == "approver" and person["granted_by"] == OWNER
    assert person["revoked_at"] is None and person["id"].startswith("wm_")
    # An org unit renders its Vietnamese NAME, never the opaque id.
    assert by_ref["ou_tbperm"]["member_label"] == "Phòng Tài chính"


def test_an_org_unit_label_never_resolves_across_tenants(app_client):
    """``member_label`` is looked up WITHIN the assignment's tenant.

    ``member_ref`` is free text from the request body, so an unscoped lookup let a
    manager of one chain post another chain's unit id and read that unit's display
    name back out of a per-tenant screen. No access is gained (``principal_unit_refs``
    resolves a principal's units tenant-scoped, so a foreign id matches nothing), but
    a cross-tenant name must not leak either — tenant is the isolation boundary on
    reads as well as on writes.

    RED when the ``COALESCE(tenant_id,'') = %(tenant)s`` clause leaves ``_view``:
    the label becomes the foreign unit's name instead of the raw ref.
    """
    client, store = app_client
    _worker(store)
    with store._conn() as c:
        store._exec(c, "INSERT INTO org_units (id, tenant_id, slug, name) "
                       "VALUES (?, ?, ?, ?)",
                    ("ou_foreign", "long_chau", "lc-secret-unit",
                     "Phòng Bí Mật Long Châu"))
    headers = _auth(client)
    created = client.post("/workers/wk_profile/members", headers=headers,
                          json={"member_kind": "org_unit",
                                "member_ref": "ou_foreign", "role": "user"})
    assert created.status_code == 201, created.text
    # The assignment is stored (it is just inert), but the OTHER tenant's unit name
    # must not be rendered — the label falls back to the reference itself.
    assert created.json()["member_label"] == "ou_foreign"
    body = client.get("/workers/wk_profile/members", headers=headers).json()
    labels = [m["member_label"] for m in body["members"]]
    assert "Phòng Bí Mật Long Châu" not in labels, labels


def test_a_worker_outside_my_visibility_is_a_404_not_a_403(app_client):
    """A 403 would confirm the worker exists; the roster read must not leak that."""
    client, store = app_client
    _worker(store, "wk_secret", owner="somebody.else")
    resp = client.get("/workers/wk_secret/members",
                      headers=_auth(client, STRANGER))
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "WORKER_NOT_FOUND"


# ── POST ─────────────────────────────────────────────────────────────────────

def test_the_owner_may_assign_a_person(app_client):
    client, store = app_client
    _worker(store)
    resp = client.post("/workers/wk_profile/members", headers=_auth(client),
                       json={"member_kind": "user", "member_ref": "an.toan",
                             "role": "user"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["member_ref"] == "an.toan"


def test_re_assigning_the_same_member_is_idempotent(app_client):
    """RED if the partial unique index is relied on to raise instead: a
    double-click must not 500 and must not create a second row."""
    client, store = app_client
    _worker(store)
    headers = _auth(client)
    body = {"member_kind": "user", "member_ref": "an.toan", "role": "user"}
    first = client.post("/workers/wk_profile/members", headers=headers, json=body)
    second = client.post("/workers/wk_profile/members", headers=headers, json=body)

    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert client.get("/workers/wk_profile/members",
                      headers=headers).json()["count"] == 1


def test_a_stranger_may_not_change_the_roster(app_client):
    """Ownership — not the (open-to-all) permission — is the real control."""
    client, store = app_client
    _worker(store, visibility="tenant")  # visible to everyone, still not writable
    resp = client.post("/workers/wk_profile/members",
                       headers=_auth(client, STRANGER),
                       json={"member_kind": "user", "member_ref": "me", "role": "user"})
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "WORKER_FORBIDDEN"


def test_an_owner_role_assignee_may_manage_the_roster(app_client):
    """Delegating roster management is what the ``owner`` role is for."""
    client, store = app_client
    _worker(store, visibility="tenant")
    client.post("/workers/wk_profile/members", headers=_auth(client),
                json={"member_kind": "user", "member_ref": STRANGER,
                      "role": "owner"})
    resp = client.post("/workers/wk_profile/members",
                       headers=_auth(client, STRANGER),
                       json={"member_kind": "user", "member_ref": "an.toan",
                             "role": "user"})
    assert resp.status_code == 201, resp.text


@pytest.mark.parametrize("body,expected_code", [
    ({"member_kind": "group", "member_ref": "x", "role": "user"}, "WORKER_INVALID"),
    ({"member_kind": "user", "member_ref": "x", "role": "root"}, "WORKER_INVALID"),
    ({"member_kind": "user", "member_ref": "  ", "role": "user"}, "WORKER_INVALID"),
])
def test_a_value_outside_the_vocabulary_is_422(app_client, body, expected_code):
    """The vocabulary comes from the migration module, so this check and the DB
    CHECK constraint cannot disagree."""
    client, store = app_client
    _worker(store)
    resp = client.post("/workers/wk_profile/members", headers=_auth(client),
                       json=body)
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == expected_code


def test_an_unknown_field_is_rejected_not_silently_dropped(app_client):
    client, store = app_client
    _worker(store)
    resp = client.post("/workers/wk_profile/members", headers=_auth(client),
                       json={"member_kind": "user", "member_ref": "a",
                             "role": "user", "until": "forever"})
    assert resp.status_code == 422, resp.text


# ── DELETE ───────────────────────────────────────────────────────────────────

def test_revoking_is_a_soft_delete(app_client):
    """RED if the route ever hard-deletes: "X could run this until 14:02" has to
    stay readable (rules §5.3)."""
    client, store = app_client
    _worker(store)
    headers = _auth(client)
    created = client.post("/workers/wk_profile/members", headers=headers,
                          json={"member_kind": "user", "member_ref": "an.toan",
                                "role": "user"}).json()

    resp = client.delete(f"/workers/wk_profile/members/{created['id']}",
                         headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["revoked"] is True and resp.json()["revoked_at"]

    live = client.get("/workers/wk_profile/members", headers=headers).json()
    assert live["count"] == 0 and live["has_roster"] is False
    history = client.get("/workers/wk_profile/members?include_revoked=true",
                         headers=headers).json()
    assert history["count"] == 1
    assert history["members"][0]["revoked_at"]
    assert history["has_roster"] is False


def test_revoking_twice_keeps_the_original_revocation_time(app_client):
    client, store = app_client
    _worker(store)
    headers = _auth(client)
    created = client.post("/workers/wk_profile/members", headers=headers,
                          json={"member_kind": "user", "member_ref": "an.toan",
                                "role": "user"}).json()
    first = client.delete(f"/workers/wk_profile/members/{created['id']}",
                          headers=headers).json()
    second = client.delete(f"/workers/wk_profile/members/{created['id']}",
                           headers=headers).json()
    assert first["revoked_at"] == second["revoked_at"]


def test_revoking_a_member_of_another_worker_is_refused(app_client):
    """Scoped by worker_id: answering "done" while the row is untouched would tell
    the caller access was removed when it was not."""
    client, store = app_client
    _worker(store, "wk_one")
    _worker(store, "wk_two")
    headers = _auth(client)
    created = client.post("/workers/wk_two/members", headers=headers,
                          json={"member_kind": "user", "member_ref": "an.toan",
                                "role": "user"}).json()

    resp = client.delete(f"/workers/wk_one/members/{created['id']}",
                         headers=headers)
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "WORKER_INVALID"
    assert client.get("/workers/wk_two/members",
                      headers=headers).json()["count"] == 1


def test_a_stranger_may_not_revoke(app_client):
    client, store = app_client
    _worker(store, visibility="tenant")
    headers = _auth(client)
    created = client.post("/workers/wk_profile/members", headers=headers,
                          json={"member_kind": "user", "member_ref": "an.toan",
                                "role": "user"}).json()
    resp = client.delete(f"/workers/wk_profile/members/{created['id']}",
                         headers=_auth(client, STRANGER))
    assert resp.status_code == 403, resp.text


# ── audit (harness component 6) ──────────────────────────────────────────────

def test_granting_and_revoking_are_audited(app_client):
    client, store = app_client
    _worker(store)
    headers = _auth(client)
    created = client.post("/workers/wk_profile/members", headers=headers,
                          json={"member_kind": "user", "member_ref": "an.toan",
                                "role": "approver"}).json()
    client.delete(f"/workers/wk_profile/members/{created['id']}", headers=headers)

    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT event_type, actor FROM audit_events "
               "WHERE event_type LIKE ? ORDER BY created_at, event_type",
            ("worker.member.%",))
    events = [(dict(r)["event_type"], dict(r)["actor"]) for r in rows]
    assert sorted(events) == [("worker.member.granted", OWNER),
                              ("worker.member.revoked", OWNER)]
