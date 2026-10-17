"""Org chart — ``GET /workforce/org-chart`` over the REAL organisation tree (T-1).

This file replaces the v2 org-chart test, which asserted a hierarchy invented out
of the SKILL-TYPE registry: "Phòng" = one of 7 skill-type CATEGORIES, "Tổ" = one
of the 14 skill types, "Nhân viên" = a persona. That was a taxonomy of skills, not
an organisation — no tenant, no parent link, no chức danh, nothing editable. Spec
T-1 removes the categories from the chart ("bỏ 7 category khỏi org chart, category
chỉ nhóm catalog kỹ năng"), so the assertions here are about ``org_units`` /
``job_roles`` / ``workers``.

The 7 categories still group the skill CATALOG — asserted at the bottom, so the
removal is proven to be a MOVE, not a loss.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from services.runtime.workers import org_seed


@pytest.fixture
def client(pg_store):
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token
    from services.runtime.workers.worker_seed import seed_workers_to_db

    org_seed.seed_organisation(pg_store)
    seed_workers_to_db(pg_store)
    org_seed.assign_bootstrap_personas(pg_store)
    with patch("services.api.app._store", pg_store):
        from services.api.app import app

        c = TestClient(app, raise_server_exceptions=False)
        yield c, {"Authorization": f"Bearer {make_dev_token('finance.lead')}"}


def _flatten(nodes: list[dict]) -> list[dict]:
    out: list[dict] = []
    for node in nodes:
        out.append(node)
        out.extend(_flatten(node["children"]))
    return out


# ── Auth ─────────────────────────────────────────────────────────────────────

def test_org_chart_requires_auth(client):
    c, _ = client
    assert c.get("/workforce/org-chart").status_code == 401


def test_org_chart_is_permission_gated(client):
    c, headers = client
    with patch("services.api.authz_evaluator.authorize") as auth_mock:
        auth_mock.return_value = type("D", (), {"allow": False, "allowed_roles": ()})()
        assert c.get("/workforce/org-chart", headers=headers).status_code == 403


# ── The real tree ────────────────────────────────────────────────────────────

def test_chart_is_the_organisation_tree_not_skill_type_categories(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    assert isinstance(body, list) and body, body
    nodes = _flatten(body)
    # Organisation vocabulary, not skill-type vocabulary.
    for node in nodes:
        assert set(node) >= {"org_unit_id", "slug", "name", "kind", "job_roles",
                             "workers", "children", "worker_count"}
        assert "category_id" not in node, "the v2 category grouping came back"
        assert "skill_type" not in node
        assert "teams" not in node
    kinds = {n["kind"] for n in nodes}
    assert kinds <= {"division", "department", "unit"}, kinds
    # None of the 7 skill-type categories is a unit slug any more.
    slugs = {n["slug"] for n in nodes}
    assert not slugs & {"ingest", "transform", "assess", "decide", "output",
                        "govern", "monitor"}


def test_chart_nests_three_real_levels(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    division = next(n for n in body if n["slug"] == "finance")
    assert division["kind"] == "division"
    department = next(n for n in division["children"]
                      if n["slug"] == "finance-accounting")
    assert department["kind"] == "department"
    unit = next(n for n in department["children"] if n["slug"] == "finance-tax")
    assert unit["kind"] == "unit"
    assert unit["children"] == []


def test_each_unit_carries_its_chuc_danh(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    unit = next(n for n in _flatten(body) if n["slug"] == "finance-tax")
    roles = {r["name"]: r for r in unit["job_roles"]}
    assert "Chuyên viên thuế" in roles
    role = roles["Chuyên viên thuế"]
    assert role["default_skill_types"], "chức danh carries no default skill types"
    assert 0 <= role["delegation_level"] <= 5


def test_bootstrap_personas_appear_under_their_unit_and_role(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    unit = next(n for n in _flatten(body) if n["slug"] == "finance-reconciliation")
    names = {w["display_name"] for w in unit["workers"]}
    assert "An Hoa" in names, names
    role = next(r for r in unit["job_roles"] if r["name"] == "Chuyên viên đối soát")
    assert "An Hoa" in {w["display_name"] for w in role["workers"]}


def test_worker_nodes_expose_the_profile_fields_the_page_needs(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    worker = next(w for n in _flatten(body) for w in n["workers"])
    assert set(worker) == {"worker_id", "display_name", "visibility", "workplace",
                           "delegation_level", "status"}


def test_worker_count_includes_descendants(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    division = next(n for n in body if n["slug"] == "finance")
    own = len(division["workers"])
    descendants = sum(len(n["workers"]) for n in _flatten(division["children"]))
    assert division["worker_count"] == own + descendants


def test_archived_workers_are_not_in_the_chart(client, pg_store):
    c, headers = client
    with pg_store._conn() as conn:
        pg_store._exec(conn, "UPDATE workers SET status='archived' WHERE worker_id=%s",
                       ("reconcile_bi_cqt_v1",))
    body = c.get("/workforce/org-chart", headers=headers).json()
    assert "An Hoa" not in {w["display_name"] for n in _flatten(body)
                            for w in n["workers"]}


# ── Tenant scoping ───────────────────────────────────────────────────────────

def test_chart_shows_only_the_callers_tenant(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    tenants = {n["tenant_id"] for n in _flatten(body) if n["tenant_id"]}
    assert tenants == {"fptshop"}, tenants
    # Long Châu's units exist in the DB but must not appear.
    assert "pharmacy-compliance" not in {n["slug"] for n in _flatten(body)}


def test_requesting_another_tenant_returns_nothing(client):
    c, headers = client
    r = c.get("/workforce/org-chart", params={"tenant": "long_chau"}, headers=headers)
    assert r.status_code == 200
    assert r.json() == [], "a cross-tenant tree was served"


# ── Fail-safe ────────────────────────────────────────────────────────────────

def test_a_worker_without_a_unit_is_visible_not_hidden(client, pg_store):
    """An unplaced worker lands in a visible bucket — never silently dropped."""
    c, headers = client
    with pg_store._conn() as conn:
        pg_store._exec(
            conn,
            "INSERT INTO workers (worker_id, tenant_id, display_name, status) "
            "VALUES (%s,%s,%s,'active')",
            ("wk_unplaced0001", "fptshop", "An Chưa Phân"))
    body = c.get("/workforce/org-chart", headers=headers).json()
    bucket = next(n for n in body if n["slug"] == "unassigned")
    assert "An Chưa Phân" in {w["display_name"] for w in bucket["workers"]}


def test_an_empty_organisation_returns_an_empty_chart_not_a_500(pg_store):
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    with patch("services.api.app._store", pg_store):
        from services.api.app import app

        c = TestClient(app, raise_server_exceptions=False)
        r = c.get("/workforce/org-chart",
                  headers={"Authorization": f"Bearer {make_dev_token('finance.lead')}"})
    assert r.status_code == 200, r.text
    assert isinstance(r.json(), list)


# ── The 7 categories still group the skill CATALOG (moved, not lost) ────────

def test_skill_type_categories_still_group_the_skill_catalog(client):
    c, headers = client
    types = c.get("/skill-types", headers=headers).json()
    categories = {t.get("category") for t in types if t.get("category")}
    assert {"ingest", "transform", "assess", "decide", "output", "govern",
            "monitor"} <= categories
    labelled = [t for t in types if t.get("category")]
    assert all(t.get("category_label") for t in labelled), \
        "catalog categories lost their editable label"
