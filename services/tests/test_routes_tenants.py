"""API tests for the tenant registry (tenant-management-db-sot R-3, R-6).

Covers: GET /tenants (any authenticated, active only); admin GET all incl.
inactive; POST 201 + 409 duplicate; PUT 200 + 404 missing; 403 for non-admin
writes; 401/403 unauthenticated; seed tenants present; audit events emitted on
write. Uses the TestClient + make_dev_token pattern; the in-memory backend is
re-seeded per test via reset_store.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime.tenant_registry import reset_store


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clean_store():
    reset_store()
    yield
    reset_store()


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# admin.platform has role platform.admin; finance.approver / builder.finance are
# authenticated non-admins (used for the 403 deny-by-default checks).
_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"


def _audit_events(event_type: str) -> list[dict]:
    return [e for e in get_store().list_audit(page_size=200)[0]
            if e.get("event_type") == event_type]


class TestPublicList:
    def test_get_tenants_returns_active(self, client):
        resp = client.get("/tenants", headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 200
        body = resp.json()
        slugs = {t["slug"] for t in body["tenants"]}
        assert {"frt", "fptshop", "long_chau"} <= slugs
        assert body["count"] == len(body["tenants"])

    def test_get_tenants_requires_auth(self, client):
        resp = client.get("/tenants")
        assert resp.status_code in (401, 403)

    def test_get_tenants_metadata_only(self, client):
        resp = client.get("/tenants", headers=_hdr(_NON_ADMIN))
        row = resp.json()["tenants"][0]
        # config-sot P3 / B5 added the per-tenant reporting ``timezone`` (additive).
        # kb-v2-port R-19 added the read-side ``parent_slug`` (additive, null = none).
        assert set(row.keys()) == {
            "slug", "display_name", "sub_label", "logo", "brand_color",
            "timezone", "status", "parent_slug"}

    def test_get_tenants_hides_inactive(self, client):
        client.put("/admin/tenants/fptshop", json={"status": "inactive"},
                   headers=_hdr(_ADMIN))
        resp = client.get("/tenants", headers=_hdr(_NON_ADMIN))
        slugs = {t["slug"] for t in resp.json()["tenants"]}
        assert "fptshop" not in slugs


class TestAdminList:
    def test_admin_get_all_includes_inactive(self, client):
        client.put("/admin/tenants/fptshop", json={"status": "inactive"},
                   headers=_hdr(_ADMIN))
        resp = client.get("/admin/tenants", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        slugs = {t["slug"] for t in resp.json()["tenants"]}
        assert "fptshop" in slugs

    def test_admin_list_requires_admin(self, client):
        resp = client.get("/admin/tenants", headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403

    def test_admin_list_requires_auth(self, client):
        resp = client.get("/admin/tenants")
        assert resp.status_code in (401, 403)


class TestCreate:
    def test_create_201(self, client):
        resp = client.post("/admin/tenants",
                           json={"slug": "nhathuoc", "display_name": "AgentOS",
                                 "sub_label": "FRT · Nhà thuốc", "logo": "NT"},
                           headers=_hdr(_ADMIN))
        assert resp.status_code == 201
        body = resp.json()
        assert body["slug"] == "nhathuoc"
        assert body["status"] == "active"
        # visible in admin list
        all_ = client.get("/admin/tenants", headers=_hdr(_ADMIN)).json()["tenants"]
        assert any(t["slug"] == "nhathuoc" for t in all_)

    def test_create_duplicate_409(self, client):
        resp = client.post("/admin/tenants",
                           json={"slug": "frt", "display_name": "AgentOS"},
                           headers=_hdr(_ADMIN))
        assert resp.status_code == 409

    def test_create_invalid_slug_422(self, client):
        resp = client.post("/admin/tenants",
                           json={"slug": "Bad Slug!", "display_name": "X"},
                           headers=_hdr(_ADMIN))
        assert resp.status_code == 422

    def test_create_requires_admin_403(self, client):
        resp = client.post("/admin/tenants",
                           json={"slug": "x2", "display_name": "X"},
                           headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403

    def test_create_requires_auth(self, client):
        resp = client.post("/admin/tenants",
                           json={"slug": "x3", "display_name": "X"})
        assert resp.status_code in (401, 403)

    def test_create_emits_audit(self, client):
        client.post("/admin/tenants",
                    json={"slug": "auditone", "display_name": "AgentOS"},
                    headers=_hdr(_ADMIN))
        events = _audit_events("admin.tenant.created")
        assert any(e["payload"].get("slug") == "auditone" for e in events)
        assert all(e["actor"] == _ADMIN for e in events
                   if e["payload"].get("slug") == "auditone")


class TestUpdate:
    def test_update_200(self, client):
        resp = client.put("/admin/tenants/frt",
                          json={"display_name": "HQ", "logo": "HQ"},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        body = resp.json()
        assert body["display_name"] == "HQ"
        assert body["logo"] == "HQ"
        assert body["sub_label"] == "FRT · Hội sở"  # untouched

    def test_update_status_toggles(self, client):
        resp = client.put("/admin/tenants/fptshop", json={"status": "inactive"},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        assert resp.json()["status"] == "inactive"

    def test_update_missing_404(self, client):
        resp = client.put("/admin/tenants/nope-xyz", json={"display_name": "X"},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 404

    def test_update_invalid_status_422(self, client):
        resp = client.put("/admin/tenants/frt", json={"status": "archived"},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 422

    def test_update_empty_body_422(self, client):
        resp = client.put("/admin/tenants/frt", json={}, headers=_hdr(_ADMIN))
        assert resp.status_code == 422

    def test_update_requires_admin_403(self, client):
        resp = client.put("/admin/tenants/frt", json={"display_name": "X"},
                          headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403

    def test_update_emits_audit(self, client):
        client.put("/admin/tenants/frt", json={"display_name": "Audited"},
                   headers=_hdr(_ADMIN))
        events = _audit_events("admin.tenant.updated")
        assert any(e["payload"].get("slug") == "frt" for e in events)
