"""Org-chart endpoint — ``GET /workforce/org-chart`` (spec worker-org-chart R-1/R-2/R-7).

Verifies the Phòng → Tổ → Nhân viên tree is assembled from the registries:
all 7 categories + 13 skill_types present, every Tổ carries a role persona, real
worker instances group under their skill_type, and the assembly is fail-safe.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.fixture
def client(pg_store):
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token
    from services.runtime.workers.registry import worker_registry
    from services.runtime.workers.bootstrap_finance import register_finance_workers

    register_finance_workers(worker_registry)
    # Real PgStore on an isolated cloned PG DB (was: per-test SQLite file). The
    # /workforce/org-chart endpoint reads from the in-memory registries, not the DB, so an
    # empty store is sufficient — the swap only satisfies the PG-only Store guard.
    store = pg_store
    token = make_dev_token("finance.lead")
    headers = {"Authorization": f"Bearer {token}"}
    with patch("services.api.app._store", store):
        from services.api.app import app
        yield TestClient(app, raise_server_exceptions=False), headers


def test_org_chart_requires_auth(client):
    c, _ = client
    assert c.get("/workforce/org-chart").status_code == 401


def test_org_chart_has_seven_departments(client):
    c, headers = client
    r = c.get("/workforce/org-chart", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert isinstance(body, list)
    cat_ids = {d["category_id"] for d in body}
    # The 7 skill_type categories (Phòng).
    assert {"ingest", "transform", "assess", "decide", "output", "govern", "monitor"} <= cat_ids


def test_org_chart_has_thirteen_teams_total(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    teams = [t for d in body for t in d["teams"]]
    skill_types = {t["skill_type"] for t in teams}
    # All 14 skill_types (Tổ) appear exactly once across the departments (db_insert
    # is the 14th canonical skill_type — see skill_types + test_skill_types_registry).
    assert len(skill_types) == 14, sorted(skill_types)
    assert {"form_upload", "fetch", "detect", "mapping", "narrative", "reconcile",
            "approval", "transform", "report", "action", "notify", "sentinel",
            "evaluator", "db_insert"} == skill_types


def test_every_team_has_a_role_persona(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    for d in body:
        for t in d["teams"]:
            assert t["role_persona"], f"Tổ {t['skill_type']} missing role_persona"
            # The role persona is also the first member (★ trưởng tổ), kind='role'.
            assert t["members"][0]["kind"] == "role"
            assert t["members"][0]["persona"] == t["role_persona"]


def test_department_labels_are_bilingual(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    by_id = {d["category_id"]: d for d in body}
    assert by_id["assess"]["label"] == "Đánh giá"
    assert by_id["assess"]["label_en"] == "Assess"
    assert by_id["transform"]["label"] == "Chuẩn hoá"


def test_real_worker_instances_group_under_their_skill_type(client):
    c, headers = client
    body = c.get("/workforce/org-chart", headers=headers).json()
    teams = {t["skill_type"]: t for d in body for t in d["teams"]}
    # The finance reconcile worker (reconcile_bi_cqt_v1, "An Hoa") sits under the
    # reconcile Tổ as an instance member (kind='worker').
    reconcile_members = teams["reconcile"]["members"]
    worker_members = [m for m in reconcile_members if m["kind"] == "worker"]
    assert any(m["worker_id"] == "reconcile_bi_cqt_v1" for m in worker_members), worker_members
    # Counts are consistent.
    for d in body:
        assert d["team_count"] == len(d["teams"])
        assert d["member_count"] == sum(t["member_count"] for t in d["teams"])


def test_org_chart_fail_safe_on_persona_gap(client, monkeypatch):
    """A persona-resolution failure must degrade to a fallback, never 500."""
    import services.api.routes_org_chart as mod

    def _boom(*a, **k):
        raise RuntimeError("persona registry down")

    # Patch the symbol as imported inside the endpoint's module namespace.
    monkeypatch.setattr("services.runtime.ai.skill_labels.resolve_persona", _boom)
    c, headers = client
    r = c.get("/workforce/org-chart", headers=headers)
    # The per-skill_type try/except skips a bad Tổ but still returns 200 with the tree.
    assert r.status_code == 200, r.text
    assert isinstance(r.json(), list)
