"""Org-chart endpoint — ``GET /org-chart`` (spec agent-org-chart R-1/R-2/R-7).

Verifies the Phòng → Tổ → Nhân viên tree is assembled from the registries:
all 7 categories + 13 archetypes present, every Tổ carries a role persona, real
agent instances group under their archetype, and the assembly is fail-safe.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.fixture
def client(pg_store):
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token
    from services.runtime.agents.registry import agent_registry
    from services.runtime.agents.bootstrap_finance import register_finance_agents

    register_finance_agents(agent_registry)
    # Real PgStore on an isolated cloned PG DB (was: per-test SQLite file). The
    # /org-chart endpoint reads from the in-memory registries, not the DB, so an
    # empty store is sufficient — the swap only satisfies the PG-only Store guard.
    store = pg_store
    token = make_dev_token("finance.lead")
    headers = {"Authorization": f"Bearer {token}"}
    with patch("services.api.app._store", store):
        from services.api.app import app
        yield TestClient(app, raise_server_exceptions=False), headers


def test_org_chart_requires_auth(client):
    c, _ = client
    assert c.get("/org-chart").status_code == 401


def test_org_chart_has_seven_departments(client):
    c, headers = client
    r = c.get("/org-chart", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert isinstance(body, list)
    cat_ids = {d["category_id"] for d in body}
    # The 7 archetype categories (Phòng).
    assert {"ingest", "transform", "assess", "decide", "output", "govern", "monitor"} <= cat_ids


def test_org_chart_has_thirteen_teams_total(client):
    c, headers = client
    body = c.get("/org-chart", headers=headers).json()
    teams = [t for d in body for t in d["teams"]]
    archetypes = {t["archetype"] for t in teams}
    # All 14 archetypes (Tổ) appear exactly once across the departments (db_insert
    # is the 14th canonical archetype — see agent_types + test_agent_types_registry).
    assert len(archetypes) == 14, sorted(archetypes)
    assert {"form_upload", "fetch", "detect", "mapping", "narrative", "reconcile",
            "approval", "transform", "report", "action", "notify", "sentinel",
            "evaluator", "db_insert"} == archetypes


def test_every_team_has_a_role_persona(client):
    c, headers = client
    body = c.get("/org-chart", headers=headers).json()
    for d in body:
        for t in d["teams"]:
            assert t["role_persona"], f"Tổ {t['archetype']} missing role_persona"
            # The role persona is also the first member (★ trưởng tổ), kind='role'.
            assert t["members"][0]["kind"] == "role"
            assert t["members"][0]["persona"] == t["role_persona"]


def test_department_labels_are_bilingual(client):
    c, headers = client
    body = c.get("/org-chart", headers=headers).json()
    by_id = {d["category_id"]: d for d in body}
    assert by_id["assess"]["label"] == "Đánh giá"
    assert by_id["assess"]["label_en"] == "Assess"
    assert by_id["transform"]["label"] == "Chuẩn hoá"


def test_real_agent_instances_group_under_their_archetype(client):
    c, headers = client
    body = c.get("/org-chart", headers=headers).json()
    teams = {t["archetype"]: t for d in body for t in d["teams"]}
    # The finance reconcile agent (reconcile_bi_cqt_v1, "An Hoa") sits under the
    # reconcile Tổ as an instance member (kind='agent').
    reconcile_members = teams["reconcile"]["members"]
    agent_members = [m for m in reconcile_members if m["kind"] == "agent"]
    assert any(m["agent_id"] == "reconcile_bi_cqt_v1" for m in agent_members), agent_members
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
    monkeypatch.setattr("services.runtime.ai.persona_registry.resolve_persona", _boom)
    c, headers = client
    r = c.get("/org-chart", headers=headers)
    # The per-archetype try/except skips a bad Tổ but still returns 200 with the tree.
    assert r.status_code == 200, r.text
    assert isinstance(r.json(), list)
