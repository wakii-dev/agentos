"""API tests for the domain-pack review queue (honest-gaps closeout R-D1).

Covers: submit → 201 + pending; reviewer lists pending; approve/reject
transitions; 404 missing / 409 non-pending; 401 no token / 403 wrong role;
tenant isolation (one tenant cannot see/act on another tenant's item).

Uses the in-memory backend (tests run with a sqlite AGENTOPS_DB_URL, so the
store selects ``_InMemoryReviewStore``); ``reset_store`` clears rows per test.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.domain_pack_review_store import reset_store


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


_MANIFEST = {"name": "tax_recon", "version": "0.1.0", "vertical": "finance"}


_SENTINEL = object()


def _submit(client, username="builder.finance", name="tax_recon", manifest=_SENTINEL):
    if manifest is _SENTINEL:
        manifest = _MANIFEST
    return client.post(
        "/domain-packs/review",
        json={"pack_name": name, "pack_manifest": manifest},
        headers=_hdr(username),
    )


class TestSubmit:
    def test_submit_returns_201_pending(self, client):
        resp = _submit(client)
        assert resp.status_code == 201
        body = resp.json()
        assert body["status"] == "pending"
        assert body["id"]
        assert body["pack_name"] == "tax_recon"

    def test_submit_requires_auth(self, client):
        resp = client.post("/domain-packs/review",
                           json={"pack_name": "x", "pack_manifest": _MANIFEST})
        assert resp.status_code in (401, 403)

    def test_submit_rejects_empty_name(self, client):
        resp = _submit(client, name="")
        assert resp.status_code == 422

    def test_submit_rejects_empty_manifest(self, client):
        resp = _submit(client, manifest={})
        assert resp.status_code == 422

    def test_submit_tenant_is_from_identity(self, client):
        # builder.finance lives in fptshop → the row must be visible to the
        # fptshop reviewer (finance.approver) and NOT the long_chau admin.
        _submit(client, username="builder.finance")
        same = client.get("/admin/domain-packs/queue", headers=_hdr("finance.approver"))
        assert same.json()["count"] == 1
        other = client.get("/admin/domain-packs/queue", headers=_hdr("admin.platform"))
        assert other.json()["count"] == 0


class TestQueue:
    def test_queue_lists_pending(self, client):
        _submit(client, name="p1")
        _submit(client, name="p2")
        resp = client.get("/admin/domain-packs/queue", headers=_hdr("finance.approver"))
        assert resp.status_code == 200
        body = resp.json()
        assert body["count"] == 2
        assert {i["pack_name"] for i in body["queue"]} == {"p1", "p2"}

    def test_queue_requires_reviewer_role(self, client):
        # builder.finance is authenticated but NOT a reviewer.
        resp = client.get("/admin/domain-packs/queue", headers=_hdr("builder.finance"))
        assert resp.status_code == 403

    def test_queue_requires_auth(self, client):
        resp = client.get("/admin/domain-packs/queue")
        assert resp.status_code in (401, 403)


class TestApproveReject:
    def test_approve_transitions(self, client):
        rid = _submit(client).json()["id"]
        resp = client.post(f"/admin/domain-packs/{rid}/approve", headers=_hdr("finance.approver"))
        assert resp.status_code == 200
        assert resp.json()["status"] == "approved"
        # no longer pending
        q = client.get("/admin/domain-packs/queue", headers=_hdr("finance.approver"))
        assert q.json()["count"] == 0

    def test_reject_transitions(self, client):
        rid = _submit(client).json()["id"]
        resp = client.post(f"/admin/domain-packs/{rid}/reject",
                           json={"reason": "needs fixes"}, headers=_hdr("finance.approver"))
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "rejected"
        assert body["reason"] == "needs fixes"

    def test_reject_requires_reason(self, client):
        rid = _submit(client).json()["id"]
        resp = client.post(f"/admin/domain-packs/{rid}/reject",
                           json={"reason": ""}, headers=_hdr("finance.approver"))
        assert resp.status_code == 422

    def test_approve_missing_404(self, client):
        resp = client.post("/admin/domain-packs/does-not-exist/approve",
                           headers=_hdr("finance.approver"))
        assert resp.status_code == 404

    def test_double_approve_409(self, client):
        rid = _submit(client).json()["id"]
        client.post(f"/admin/domain-packs/{rid}/approve", headers=_hdr("finance.approver"))
        resp = client.post(f"/admin/domain-packs/{rid}/approve", headers=_hdr("finance.approver"))
        assert resp.status_code == 409

    def test_reject_then_approve_409(self, client):
        rid = _submit(client).json()["id"]
        client.post(f"/admin/domain-packs/{rid}/reject",
                    json={"reason": "no"}, headers=_hdr("finance.approver"))
        resp = client.post(f"/admin/domain-packs/{rid}/approve", headers=_hdr("finance.approver"))
        assert resp.status_code == 409

    def test_approve_requires_reviewer_role(self, client):
        rid = _submit(client).json()["id"]
        resp = client.post(f"/admin/domain-packs/{rid}/approve", headers=_hdr("builder.finance"))
        assert resp.status_code == 403


class TestTenantIsolation:
    def test_other_tenant_cannot_approve(self, client):
        # Submitted by a fptshop user → fptshop tenant.
        rid = _submit(client, username="builder.finance").json()["id"]
        # admin.platform is in long_chau → must not see/act on it (404, no leak).
        resp = client.post(f"/admin/domain-packs/{rid}/approve", headers=_hdr("admin.platform"))
        assert resp.status_code == 404
        # fptshop reviewer still can.
        ok = client.post(f"/admin/domain-packs/{rid}/approve", headers=_hdr("finance.approver"))
        assert ok.status_code == 200

    def test_other_tenant_cannot_reject(self, client):
        rid = _submit(client, username="builder.finance").json()["id"]
        resp = client.post(f"/admin/domain-packs/{rid}/reject",
                           json={"reason": "x"}, headers=_hdr("admin.platform"))
        assert resp.status_code == 404

    def test_queue_is_tenant_scoped(self, client):
        _submit(client, username="builder.finance")  # fptshop
        # long_chau admin sees an empty queue (its own tenant has none).
        resp = client.get("/admin/domain-packs/queue", headers=_hdr("admin.platform"))
        assert resp.status_code == 200
        assert resp.json()["count"] == 0
