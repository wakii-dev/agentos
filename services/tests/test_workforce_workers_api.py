"""``/workers`` roster API — contract behaviour (T-2).

Exercises the real router through a ``TestClient`` on a REAL Postgres clone:
the ``WorkerPage`` envelope + cursor paging, ``POST`` → 201, ``PATCH`` (not the
v2 ``PUT``), ``POST …/transfer``, ``POST …/archive`` (soft-delete, not
``DELETE``), the permission gate (deny-by-default), the publish gate for a shared
visibility, ownership on writes, and tenant isolation.

The field-by-field comparison against ``contracts/openapi/agentos-core.yaml``
lives in ``test_workforce_contract.py``; this file is about behaviour.
"""
from __future__ import annotations

import re
from unittest.mock import patch

import pytest

from services.runtime.workers import org_seed


@pytest.fixture
def client(pg_store):
    """TestClient on a seeded organisation + an empty roster."""
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    org_seed.seed_organisation(pg_store)
    with patch("services.api.app._store", pg_store):
        from services.api.app import app

        c = TestClient(app, raise_server_exceptions=False)
        yield c, {"Authorization": f"Bearer {make_dev_token('finance.lead')}"}


def _unit_id(store, tenant: str, slug: str) -> str:
    with store._conn() as c:
        return dict(store._fetchone(
            c, "SELECT id FROM org_units WHERE tenant_id = %s AND slug = %s",
            (tenant, slug)))["id"]


def _role_id(store, tenant: str, name: str) -> str:
    with store._conn() as c:
        return dict(store._fetchone(
            c, "SELECT id FROM job_roles WHERE tenant_id = %s AND name = %s",
            (tenant, name)))["id"]


def _create(c, headers, **body):
    payload = {"display_name": "An Thử Việc"} | body
    return c.post("/workers", json=payload, headers=headers)


# ── Auth ─────────────────────────────────────────────────────────────────────

def test_list_requires_auth(client):
    c, _ = client
    assert c.get("/workers").status_code == 401


def test_write_requires_auth(client):
    c, _ = client
    assert c.post("/workers", json={"display_name": "An Ẩn Danh"}).status_code == 401
    assert c.patch("/workers/wk_deadbeef00", json={}).status_code == 401
    assert c.post("/workers/wk_deadbeef00/archive").status_code == 401
    assert c.post("/workers/wk_deadbeef00/transfer",
                  json={"to_sub": "x"}).status_code == 401


def test_routes_are_permission_gated_not_merely_authenticated(client):
    """RED if a route drops back to ``current_principal``: every /workers route
    must resolve a NAMED permission through the RBAC matrix."""
    from services.api._workforce_permissions import WORKFORCE_PERMISSION_KEYS
    from services.api.permissions import PERMISSIONS

    for key in WORKFORCE_PERMISSION_KEYS:
        assert key in PERMISSIONS, f"{key} missing from the permission registry"
    c, headers = client
    with patch("services.api.authz_evaluator.authorize") as auth_mock:
        auth_mock.return_value = type("D", (), {"allow": False, "allowed_roles": ()})()
        assert c.get("/workers", headers=headers).status_code == 403


# ── Create / read ────────────────────────────────────────────────────────────

def test_create_returns_201_and_a_contract_shaped_id(client, pg_store):
    c, headers = client
    r = _create(c, headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert re.fullmatch(r"wk_[0-9a-f]{8,32}", body["worker_id"]), body["worker_id"]
    assert body["display_name"] == "An Thử Việc"
    assert body["visibility"] == "personal"
    assert body["owner_sub"] == "finance.lead"
    assert body["status"] == "active"


def test_create_lands_in_the_callers_own_tenant(client, pg_store):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    with pg_store._conn() as conn:
        row = dict(pg_store._fetchone(
            conn, "SELECT tenant_id FROM workers WHERE worker_id = %s", (wid,)))
    assert row["tenant_id"] == "fptshop"


def test_create_rejects_an_unknown_field(client):
    """``WorkerCreate.additionalProperties`` is false → 422, not a silent drop."""
    c, headers = client
    r = _create(c, headers, delegation_level=5)
    assert r.status_code == 422, r.text


def test_delegation_level_is_policy_derived_from_the_job_role(client, pg_store):
    c, headers = client
    role = _role_id(pg_store, "fptshop", "Trưởng phòng kế toán")
    unit = _unit_id(pg_store, "fptshop", "finance-accounting")
    body = _create(c, headers, job_role_id=role, org_unit_id=unit).json()
    with pg_store._conn() as conn:
        expected = dict(pg_store._fetchone(
            conn, "SELECT default_delegation_level FROM job_roles WHERE id = %s",
            (role,)))["default_delegation_level"]
    assert body["delegation_level"] == expected
    assert body["job_role"]["name"] == "Trưởng phòng kế toán"


def test_org_unit_ref_carries_the_ancestor_path(client, pg_store):
    c, headers = client
    unit = _unit_id(pg_store, "fptshop", "finance-tax")
    body = _create(c, headers, org_unit_id=unit).json()
    assert body["org_unit"]["slug"] == "finance-tax"
    assert body["org_unit"]["path"] == ["finance", "finance-accounting", "finance-tax"]


def test_duplicate_display_name_is_409(client):
    c, headers = client
    assert _create(c, headers).status_code == 201
    assert _create(c, headers).status_code == 409


def test_get_unknown_worker_is_404(client):
    c, headers = client
    assert c.get("/workers/wk_00000000dead", headers=headers).status_code == 404


def test_create_rejects_an_org_unit_from_another_tenant(client, pg_store):
    c, headers = client
    other = _unit_id(pg_store, "long_chau", "pharmacy-compliance")
    r = _create(c, headers, org_unit_id=other)
    assert r.status_code == 422, r.text


# ── Paging ───────────────────────────────────────────────────────────────────

def test_list_returns_a_worker_page_envelope(client):
    c, headers = client
    _create(c, headers)
    body = c.get("/workers", headers=headers).json()
    assert set(body) == {"items", "next_cursor", "has_more"}
    assert isinstance(body["items"], list)
    assert body["has_more"] is False
    assert body["next_cursor"] is None


def test_cursor_paging_walks_every_row_exactly_once(client):
    c, headers = client
    names = [f"An Số {chr(ord('A') + i)}" for i in range(5)]  # persona rule: no digit-led word
    for n in names:
        assert _create(c, headers, display_name=n).status_code == 201
    seen: list[str] = []
    cursor, guard = None, 0
    while guard < 10:
        guard += 1
        params = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        page = c.get("/workers", params=params, headers=headers).json()
        seen.extend(w["display_name"] for w in page["items"])
        cursor = page["next_cursor"]
        if not page["has_more"]:
            break
    assert sorted(seen) == sorted(names), seen
    assert len(seen) == len(set(seen)), "a row was served on two pages"


def test_a_tampered_cursor_is_422_not_a_silent_first_page(client):
    c, headers = client
    r = c.get("/workers", params={"cursor": "not-a-cursor"}, headers=headers)
    assert r.status_code == 422, r.text


def test_list_filters_by_org_unit_and_q(client, pg_store):
    c, headers = client
    unit = _unit_id(pg_store, "fptshop", "finance-tax")
    _create(c, headers, display_name="An Thuế", org_unit_id=unit)
    _create(c, headers, display_name="An Khác")
    by_unit = c.get("/workers", params={"org_unit": "finance-tax"},
                    headers=headers).json()["items"]
    assert [w["display_name"] for w in by_unit] == ["An Thuế"]
    by_q = c.get("/workers", params={"q": "Khác"}, headers=headers).json()["items"]
    assert [w["display_name"] for w in by_q] == ["An Khác"]


# ── Patch ────────────────────────────────────────────────────────────────────

def test_patch_updates_only_supplied_fields(client):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    r = c.patch(f"/workers/{wid}", json={"workplace": "workstation"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["workplace"] == "workstation"
    assert body["display_name"] == "An Thử Việc", "an unsupplied field changed"


def test_patch_with_an_empty_body_is_a_noop_not_an_error(client):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    r = c.patch(f"/workers/{wid}", json={}, headers=headers)
    assert r.status_code == 200, r.text


def test_patch_rejects_the_policy_derived_delegation_level(client):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    r = c.patch(f"/workers/{wid}", json={"delegation_level": 5}, headers=headers)
    assert r.status_code == 422, r.text


def test_put_and_delete_are_gone(client):
    """The v2 verbs are contract breaks; they must not exist any more."""
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    assert c.put(f"/workers/{wid}", json={"display_name": "An Khác"},
                 headers=headers).status_code == 405
    assert c.delete(f"/workers/{wid}", headers=headers).status_code == 405
    assert c.put(f"/workers/{wid}/config", json={"config": {}},
                 headers=headers).status_code in (404, 405)


# ── Publish gate ─────────────────────────────────────────────────────────────

def test_sharing_beyond_personal_needs_the_publish_permission(client):
    c, headers = client
    with patch("services.api.authz_evaluator.authorize") as auth_mock:
        def _decide(_p, key):
            allow = key != "workers.publish"
            return type("D", (), {"allow": allow, "allowed_roles": ()})()
        auth_mock.side_effect = _decide
        r = _create(c, headers, visibility="tenant")
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "WORKER_PUBLISH_FORBIDDEN", r.text


def test_sharing_is_allowed_with_the_publish_permission(client):
    c, headers = client
    r = _create(c, headers, visibility="department")
    assert r.status_code == 201, r.text
    assert r.json()["visibility"] == "department"


# ── Ownership on writes ──────────────────────────────────────────────────────

def test_a_non_owner_cannot_patch_someone_elses_worker(client, pg_store):
    c, headers = client
    wid = _create(c, headers, visibility="tenant").json()["worker_id"]
    with pg_store._conn() as conn:
        pg_store._exec(conn, "UPDATE workers SET owner_sub = %s WHERE worker_id = %s",
                       ("someone.else", wid))
    r = c.patch(f"/workers/{wid}", json={"workplace": "any"}, headers=headers)
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "WORKER_FORBIDDEN", r.text


def test_manager_may_write(client, pg_store):
    c, headers = client
    wid = _create(c, headers, visibility="tenant").json()["worker_id"]
    with pg_store._conn() as conn:
        pg_store._exec(
            conn, "UPDATE workers SET owner_sub = %s, manager_sub = %s "
                  "WHERE worker_id = %s", ("someone.else", "finance.lead", wid))
    assert c.patch(f"/workers/{wid}", json={"workplace": "any"},
                   headers=headers).status_code == 200


# ── Transfer / archive ───────────────────────────────────────────────────────

def test_transfer_hands_over_ownership_and_is_audited(client, pg_store):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    r = c.post(f"/workers/{wid}/transfer", json={"to_sub": "new.owner"},
               headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["owner_sub"] == "new.owner"
    with pg_store._conn() as conn:
        row = pg_store._fetchone(
            conn, "SELECT COUNT(*) AS n FROM audit_events WHERE event_type = %s",
            ("worker.transferred",))
    assert int(dict(row)["n"]) == 1


def test_transfer_rejects_an_empty_target(client):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    r = c.post(f"/workers/{wid}/transfer", json={"to_sub": "  "}, headers=headers)
    assert r.status_code == 422, r.text


def test_archive_is_a_soft_delete_and_hides_the_row(client, pg_store):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    r = c.post(f"/workers/{wid}/archive", json={"reason": "hết việc"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"status": "archived", "worker_id": wid}
    # The row still EXISTS (soft delete) …
    with pg_store._conn() as conn:
        row = dict(pg_store._fetchone(
            conn, "SELECT status FROM workers WHERE worker_id = %s", (wid,)))
    assert row["status"] == "archived"
    # … but the default list hides it, and an explicit filter finds it again.
    # Membership, not equality: the migrated schema also carries a seeded
    # governance sentinel row, which is a legitimate roster member.
    listed = {w["worker_id"] for w in c.get("/workers", headers=headers).json()["items"]}
    assert wid not in listed
    archived = {w["worker_id"] for w in c.get(
        "/workers", params={"status": "archived"}, headers=headers).json()["items"]}
    assert wid in archived


def test_archive_body_is_optional(client):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    assert c.post(f"/workers/{wid}/archive", headers=headers).status_code == 200


# ── Tenant isolation ─────────────────────────────────────────────────────────

def test_another_tenants_worker_is_invisible_and_unwritable(client, pg_store):
    c, headers = client
    with pg_store._conn() as conn:
        pg_store._exec(
            conn,
            "INSERT INTO workers (worker_id, tenant_id, display_name, visibility, "
            " owner_sub, status) VALUES (%s,%s,%s,%s,%s,'active')",
            ("wk_lc0000000001", "long_chau", "An Dược", "tenant", "lc.user"))
    items = c.get("/workers", headers=headers).json()["items"]
    assert [w["worker_id"] for w in items] == []
    # 404, not 403: a cross-tenant id is indistinguishable from a missing one.
    assert c.get("/workers/wk_lc0000000001", headers=headers).status_code == 404
    assert c.patch("/workers/wk_lc0000000001", json={"workplace": "any"},
                   headers=headers).status_code == 404


def test_response_never_leaks_internal_or_carried_columns(client):
    """``Worker.additionalProperties`` is false — ``tenant_id`` and the carried v2
    columns must not appear in a response body."""
    c, headers = client
    body = _create(c, headers).json()
    for leaked in ("tenant_id", "owner_role", "config_json", "risk_level",
                   "retry_policy", "description", "version", "skill_type",
                   "archetype"):  # naming-ignore: asserts the dropped v2 column never returns
        assert leaked not in body, f"{leaked} leaked into the Worker response"


def test_an_ownerless_seeded_worker_is_visible_to_a_non_admin(client, pg_store):
    """RED when the ownerless clause is removed from ``_scope_sql``.

    A seeded platform persona (and every row the v2→v3 ETL carries) lands with the
    DDL default ``visibility='personal'`` and ``owner_sub IS NULL``. A row with
    nobody to be private TO must not be private to EVERYONE — that bug showed an
    empty roster to every non-admin while the table was full.
    """
    c, headers = client
    with pg_store._conn() as conn:
        pg_store._exec(
            conn,
            "INSERT INTO workers (worker_id, tenant_id, display_name, visibility, "
            " owner_sub, status) VALUES (%s,%s,%s,'personal',NULL,'active')",
            ("wk_ownerless001", "fptshop", "An Kế Thừa"))
    items = c.get("/workers", headers=headers).json()["items"]
    assert "An Kế Thừa" in {w["display_name"] for w in items}
    assert c.get("/workers/wk_ownerless001", headers=headers).status_code == 200


def test_an_ownerless_worker_is_still_not_writable(client, pg_store):
    """Read was widened for ownerless rows; WRITE must not be."""
    c, headers = client
    with pg_store._conn() as conn:
        pg_store._exec(
            conn,
            "INSERT INTO workers (worker_id, tenant_id, display_name, visibility, "
            " owner_sub, status) VALUES (%s,%s,%s,'personal',NULL,'active')",
            ("wk_ownerless002", "fptshop", "An Vô Chủ"))
    r = c.patch("/workers/wk_ownerless002", json={"workplace": "any"},
                headers=headers)
    assert r.status_code == 403, r.text


def test_homed_bootstrap_personas_are_shared_staff(pg_store):
    """A persona placed in a real department is the organisation's shared staff
    (``visibility='tenant'``), not an ownerless "personal" contradiction."""
    from services.runtime.workers.worker_seed import seed_workers_to_db

    org_seed.seed_organisation(pg_store)
    seed_workers_to_db(pg_store)
    org_seed.assign_bootstrap_personas(pg_store)
    with pg_store._conn() as conn:
        row = dict(pg_store._fetchone(
            conn, "SELECT visibility FROM workers WHERE worker_id = %s",
            ("reconcile_bi_cqt_v1",)))
    assert row["visibility"] == "tenant"
