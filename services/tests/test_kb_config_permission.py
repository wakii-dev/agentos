"""``kb.config`` — KB lifecycle CONFIGURATION is platform.admin only (spec
kb-doc-faq-lifecycle, senior review pass 1 decision 1).

``kb.author`` / ``kb.lead`` (and the HR roles, ``finance.tax_lead``…) hold ``kb.admin`` to
upload, edit and decide INSIDE the chain. Before this change the same key also gated the
chain itself (``/kb/approval/stages``), the cancel reasons, the §11.3 thresholds, the
lifecycle settings and a category's owner department — so a Cấp 1 could re-role the final
step, or re-point a category to their own department, and approve their own FAQ. Each
test is RED when the route goes back to ``kb.admin`` (the kb.admin caller then gets
200/422 instead of 403 ``permission=kb.config``). Reads stay on ``kb.admin``.

Through the REAL app (auth + RBAC matrix + error handlers): ``finance.lead`` holds
``kb.admin`` but not ``kb.config``; ``admin.platform`` holds both.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token
from services.api.permissions import PERMISSIONS

from ._kb_doc_fixtures import CONFIG, own_department

KB_ADMIN_ONLY = "finance.lead"      # kb.admin, NOT kb.config
PLATFORM = "admin.platform"         # platform.admin ⇒ kb.config

#: (method, path, read path) of every lifecycle-configuration WRITE.
CONFIG_WRITES = [
    ("post", "/kb/approval/stages", "/kb/approval/stages"),
    ("patch", "/kb/approval/stages/1", "/kb/approval/stages"),
    ("post", "/kb/admin/cancel-reasons", "/kb/admin/cancel-reasons"),
    ("patch", "/kb/admin/cancel-reasons/1", "/kb/admin/cancel-reasons"),
    ("post", "/kb/admin/quality-thresholds", "/kb/admin/quality-thresholds"),
    ("patch", "/kb/admin/quality-thresholds/1", "/kb/admin/quality-thresholds"),
    ("put", "/kb/admin/lifecycle-settings/expiry_notice_days", "/kb/admin/lifecycle-settings"),
    ("put", "/kb/admin/lifecycle-settings/ai_quality_recipients",
     "/kb/admin/lifecycle-settings"),
    # spec v2 R-26: the category + scope catalogues are configuration too
    ("post", "/kb/categories", "/kb/categories"),
    ("patch", "/kb/categories/1", "/kb/categories"),
    ("post", "/kb/scopes", "/kb/scopes"),
    ("patch", "/kb/scopes/1", "/kb/scopes"),
]


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(user: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def test_kb_config_defaults_to_platform_admin_only():
    perm = PERMISSIONS["kb.config"]
    assert perm.default_roles == ("platform.admin",)
    assert perm.admin_floor
    for level in ("kb.author", "kb.lead", "hr.operator", "hr.lead", "hr.approver"):
        assert level in PERMISSIONS["kb.admin"].default_roles  # still decide in the chain
        assert level not in perm.default_roles


@pytest.mark.parametrize("method,path,read", CONFIG_WRITES)
def test_a_kb_admin_without_kb_config_cannot_write_configuration(client, method, path, read):
    res = getattr(client, method)(path, json={}, headers=_hdr(KB_ADMIN_ONLY))
    assert res.status_code == 403, res.text
    assert res.json().get("permission") == "kb.config"
    # Reading the configuration is unchanged (kb.admin).
    assert client.get(read, headers=_hdr(KB_ADMIN_ONLY)).status_code == 200


@pytest.mark.parametrize("method,path,read", CONFIG_WRITES)
def test_platform_admin_passes_the_config_gate(client, method, path, read):
    res = getattr(client, method)(path, json={}, headers=_hdr(PLATFORM))
    assert res.status_code != 403, res.text   # 422 / 404 = gate passed, body judged


def test_platform_admin_writes_a_lifecycle_setting(client):
    res = client.put("/kb/admin/lifecycle-settings/expiry_notice_days",
                     json={"value": 9}, headers=_hdr(PLATFORM))
    assert res.status_code == 200, res.text
    assert res.json()["value"] == 9


class TestCategoryOwnerDepartment:
    """The owner department routes a category's documents + FAQ to a department's chain."""

    def test_kb_admin_cannot_set_the_owner_department(self, client):
        res = client.post("/kb/categories", headers=_hdr(KB_ADMIN_ONLY),
                          json={"slug": "cfg-ops", "label": "Cfg",
                                "owner_department_slug": "finance-accounting"})
        assert res.status_code == 403, res.text
        assert res.json().get("permission") == "kb.config"

    def test_kb_admin_cannot_write_an_existing_category_at_all(self, client):
        """v2 R-26: not even a label / contact / same-owner repost — Cấp 1 / Cấp 2 read."""
        own_department("cfg-two", "fptshop", "finance-accounting")  # R-25: owned
        made = client.post("/kb/categories", headers=_hdr(CONFIG),
                           json={"slug": "cfg-two", "label": "Cfg 2"})
        assert made.status_code == 200, made.text
        for body in ({"owner_department_slug": "hr"}, {"label": "Cfg hai"},
                     {"owner_department_slug": "finance-accounting"}):
            res = client.patch(f"/kb/categories/{made.json()['id']}",
                               headers=_hdr(KB_ADMIN_ONLY), json=body)
            assert res.status_code == 403, (body, res.text)
        assert client.post("/kb/categories", headers=_hdr(KB_ADMIN_ONLY), json={
            "slug": "cfg-two", "label": "Cfg 2"}).status_code == 403

    def test_platform_admin_sets_the_owner_department(self, client):
        res = client.post("/kb/categories", headers=_hdr(PLATFORM),
                          json={"slug": "cfg-four", "label": "Cfg 4",
                                "owner_department_slug": "legal"})
        assert res.status_code == 200, res.text
        assert res.json()["owner_department_slug"] == "legal"


def test_rewording_a_shared_category_keeps_its_owner_department(client):
    """Review pass 2: POSTing a SHARED slug without ``owner_department_slug`` creates this
    tenant's override row. Born without the owner, that row would re-route the slug's new
    documents to "no department" (v2: a 422 ``DEPARTMENT_REQUIRED``)."""
    from services.api._kb_db import kb_connection

    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
                    "VALUES (NULL, 'cfg-shared-owned', 'Shared', 'legal') "
                    "ON CONFLICT DO NOTHING")
        cur.execute("SELECT id FROM kb_category WHERE tenant_id IS NULL "
                    "AND slug = 'cfg-shared-owned'")
        shared_id = cur.fetchone()["id"]
        conn.commit()
    res = client.post("/kb/categories", headers=_hdr(CONFIG),
                      json={"slug": "cfg-shared-owned", "label": "Re-worded"})
    assert res.status_code == 200, res.text
    assert res.json()["id"] != shared_id                # the tenant override
    assert res.json()["label"] == "Re-worded"
    assert res.json()["owner_department_slug"] == "legal"
