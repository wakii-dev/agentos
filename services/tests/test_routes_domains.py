"""API tests for the domain / governance SoT routes (config-sot P1, §3A).

Covers: GET /domains (any authed, active only); admin list all; create/update
domain; NIST edit writes history + audit; redaction edit writes history + audit;
tenant-domain enable; 403 for non-admin writes; seed present.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime import (
    domain_redaction_store,
    domain_registry_store,
    nist_store,
    tenant_domains_store,
)
from services.runtime.governance import vertical_detector


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clean():
    for mod in (domain_registry_store, nist_store, tenant_domains_store,
                domain_redaction_store):
        mod.reset_store()
    vertical_detector.reset_cache()
    yield
    for mod in (domain_registry_store, nist_store, tenant_domains_store,
                domain_redaction_store):
        mod.reset_store()
    vertical_detector.reset_cache()


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"


def _audit(event_type: str) -> list[dict]:
    return [e for e in get_store().list_audit(page_size=200)[0]
            if e.get("event_type") == event_type]


class TestPublicList:
    def test_get_domains_active(self, client):
        resp = client.get("/domains", headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 200
        slugs = {d["slug"] for d in resp.json()["domains"]}
        assert {"finance", "hr", "cskh", "general"} <= slugs

    def test_get_domains_requires_auth(self, client):
        assert client.get("/domains").status_code in (401, 403)


class TestAdminList:
    def test_admin_list_requires_admin(self, client):
        assert client.get("/admin/domains", headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_admin_list_ok(self, client):
        resp = client.get("/admin/domains", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        assert resp.json()["count"] >= 7


class TestCreateUpdate:
    def test_create_201_and_audit(self, client):
        resp = client.post("/admin/domains",
                           json={"slug": "loss_prevention", "name": "Loss Prevention",
                                 "vertical": "finance"},
                           headers=_hdr(_ADMIN))
        assert resp.status_code == 201
        assert any(e["payload"].get("slug") == "loss_prevention"
                   for e in _audit("admin.domain.created"))

    def test_create_duplicate_409(self, client):
        resp = client.post("/admin/domains",
                           json={"slug": "finance", "name": "X"}, headers=_hdr(_ADMIN))
        assert resp.status_code == 409

    def test_create_requires_admin(self, client):
        resp = client.post("/admin/domains",
                           json={"slug": "x9", "name": "X"}, headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403

    def test_update_404(self, client):
        resp = client.put("/admin/domains/nope-xyz", json={"name": "X"},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 404

    def test_update_status_audit(self, client):
        resp = client.put("/admin/domains/cskh", json={"status": "inactive"},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        assert resp.json()["status"] == "inactive"
        assert any(e["payload"].get("slug") == "cskh"
                   for e in _audit("admin.domain.updated"))


class TestNistEdit:
    def test_get_nist_with_history(self, client):
        resp = client.get("/admin/domains/finance/nist", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        body = resp.json()
        assert body["vertical"] == "finance"
        assert body["profile"]["amount_threshold_vnd"] == 100_000_000

    def test_edit_writes_history_and_audit(self, client):
        resp = client.put("/admin/domains/finance/nist",
                          json={"confidence_threshold": 0.999},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        assert resp.json()["profile"]["version"] == 2
        # history row present
        hist = client.get("/admin/domains/finance/nist",
                          headers=_hdr(_ADMIN)).json()["history"]
        assert len(hist) == 1
        # audited
        assert any(e["payload"].get("vertical") == "finance"
                   for e in _audit("admin.domain.nist.updated"))

    def test_edit_requires_admin(self, client):
        resp = client.put("/admin/domains/finance/nist",
                          json={"confidence_threshold": 0.5}, headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403


class TestRedactionEdit:
    def test_list_for_domain(self, client):
        resp = client.get("/admin/domains/finance/redaction", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        features = {p["feature"] for p in resp.json()["policies"]}
        assert "r4_anomaly" in features

    def test_edit_writes_history_and_audit(self, client):
        resp = client.put("/admin/domains/hr/redaction",
                          json={"feature": "r7_salary_numeric",
                                "mask_sample_values": True},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        assert resp.json()["policy"]["version"] == 2
        assert resp.json()["policy"]["mask_sample_values"] is True
        assert any(e["payload"].get("feature") == "r7_salary_numeric"
                   for e in _audit("admin.domain.redaction.updated"))

    def test_edit_unknown_feature_404(self, client):
        resp = client.put("/admin/domains/hr/redaction",
                          json={"feature": "no_such", "mask_identity": True},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 404

    def test_edit_requires_admin(self, client):
        resp = client.put("/admin/domains/hr/redaction",
                          json={"feature": "r7_salary_numeric", "mask_identity": False},
                          headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403


class TestTenantDomains:
    def test_enable_and_list(self, client):
        resp = client.put("/admin/tenant-domains",
                          json={"tenant_id": "fptshop", "domain_id": "finance",
                                "enabled": True},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        listing = client.get("/admin/tenant-domains?tenant_id=fptshop",
                             headers=_hdr(_ADMIN)).json()
        assert any(b["domain_id"] == "finance" for b in listing["bindings"])
        assert any(e["payload"].get("tenant_id") == "fptshop"
                   for e in _audit("admin.tenant_domain.set"))

    def test_unknown_domain_404(self, client):
        resp = client.put("/admin/tenant-domains",
                          json={"tenant_id": "fptshop", "domain_id": "nope"},
                          headers=_hdr(_ADMIN))
        assert resp.status_code == 404

    def test_requires_admin(self, client):
        resp = client.put("/admin/tenant-domains",
                          json={"tenant_id": "fptshop", "domain_id": "finance"},
                          headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403
