"""platform-overview-dashboard T-1 — ``GET /insights/platform/summary`` and ``can_all`` of
``GET /insights/departments``: who may call, the 422s, the shape of the body.

The permission gate (``insights.view_domain`` at its code default), the department rule
(``principal_pairs``) and the route plumbing are REAL; the store is the migrated PostgreSQL clone
(``pg_store``, no run in it) so the body is the real one, every number 0. The numbers themselves
are asserted in ``test_insights_platform_pg.py``.

Red when reverted:
  * a lead / a service principal / a non-viewer let into the summary    → test_who_may_call_*
  * an unknown query parameter or value not a 422 naming the field     → test_422_*
  * a tenant that is not in the ``tenants`` table accepted             → test_422_*
  * the body missing a key of the contract                             → test_admin_gets_the_contract
  * ``can_all`` not "admin only"                                       → test_can_all_*
  * a broken source shown as 0 instead of a 500                        → test_a_broken_source_*
  * a statement past the timeout hangs / is a 500 instead of a 503      → test_a_statement_timeout_*
  * a request not counted by outcome                                   → test_requests_are_counted_*
  * an admin of a tenant shown / allowed another tenant's numbers      → test_an_admin_of_a_tenant_*
  * a tenant-less admin locked to one tenant                           → test_an_admin_with_no_tenant_*
  * the export open to a lead / service principal / non-admin         → test_export_who_may_*
  * the export not following the tenant rule                          → test_export_an_admin_of_*
  * the export not an xlsx / wrong file name / a sheet missing        → test_export_admin_gets_*
  * an unknown query parameter of the export not a 422                → test_export_422_*
"""
from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from services.api import routes_insights_platform as platform
from services.api import routes_insights_tickets as tickets
from services.api.auth import Principal, current_principal
from services.api.legacy_role_map import virtual_assignments
from services.api.permissions import PERMISSIONS
from services.runtime import insights_export as ix
from services.runtime import insights_platform as ip
from services.runtime import insights_tickets as it
from services.runtime.domain_packs.schema import parse
from services.tests.test_approval_scope import _p

NOW = datetime(2026, 12, 17, 5, 0, tzinfo=timezone.utc)      # 12:00 Asia/Ho_Chi_Minh
_INTAKE = {"workflow": "wf_x", "ticket_step": "s", "title_field": "t"}
PACKS = [parse({"slug": "ams", "name": "AMS", "department": {"slug": "ams", "name": "AMS"},
                "insights": {"intake": _INTAKE}}),
         parse({"slug": "hr", "name": "HR"})]

ADMIN = _p("ops", "platform.admin", tenant=None)         # an admin bound to NO tenant: sees all
ADMIN_FPT = _p("ops.fpt", "platform.admin")               # an admin of tenant fptshop (the default)
AMS_LEAD = _p("lead.ams", "ams.lead")
SERVICE_ADMIN = _p("svc", "platform.admin", kind="service")
OPERATOR = _p("op.ams", "ams.operator")

TOP_KEYS = {"period", "previous", "window", "tenant", "tenants", "as_of", "hourly", "granularity",
            "buckets", "kpis", "outcomes", "runs_by_bucket", "timing_by_bucket", "departments",
            "top_workflows", "top_workflows_auto", "top_workflows_manual", "growth", "heatmap",
            "attention"}
KPI_KEYS = {"workers_active", "workflows", "runs", "full_auto_rate", "error_rate",
            "duration_p50_s"}
DEPARTMENT_KEYS = {"id", "name", "has_dashboard", "tenants", "workers", "workflows", "runs",
                   "full_auto", "human", "failed", "p50_s", "series"}
SUMMARY = "/insights/platform/summary"
EXPORT = "/insights/platform/export"
SHEETS = ["Chỉ số chính", "Theo phòng ban", "Top quy trình tự động", "Top quy trình kích hoạt"]

@pytest.fixture
def api(pg_store, monkeypatch):
    from services.api import authz_evaluator
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    monkeypatch.setattr(it, "_packs", lambda: PACKS)
    monkeypatch.setattr(authz_evaluator, "authorize", lambda p, key, *a, **k: SimpleNamespace(
        allow=p.has_any(list(PERMISSIONS[key].default_roles))))
    monkeypatch.setattr(tickets, "_pairs", lambda p: virtual_assignments(list(p.roles)))
    monkeypatch.setattr(platform, "_get_store", lambda: pg_store)
    monkeypatch.setattr(platform, "_now", lambda: NOW)
    app = FastAPI()
    app.include_router(tickets.router)
    app.include_router(platform.router)
    app.add_exception_handler(AppException, app_exception_handler)
    who: dict[str, Principal] = {"p": ADMIN}
    app.dependency_overrides[current_principal] = lambda: who["p"]
    client = TestClient(app, raise_server_exceptions=False)

    def get(path, p=None, **params):
        who["p"] = p or ADMIN
        return client.get(path, params=params)

    return SimpleNamespace(get=get)


def _total(outcome: str) -> float:
    return REGISTRY.get_sample_value("agentos_insights_platform_total",
                                     {"outcome": outcome}) or 0.0


# ── who ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("viewer", [AMS_LEAD, SERVICE_ADMIN, OPERATOR],
                         ids=lambda p: p.username)
def test_who_may_call_only_a_human_admin(api, viewer):
    assert api.get(SUMMARY, viewer).status_code == 403
    assert api.get(SUMMARY, viewer, tenant="fptshop", window="30").status_code == 403


# ── the shape ────────────────────────────────────────────────────────────────

def test_admin_gets_the_contract(api):
    resp = api.get(SUMMARY)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == TOP_KEYS
    assert body["window"] == "7" and body["tenant"] is None and body["hourly"] is False
    assert body["granularity"] == "day"
    assert body["period"] == {"from": "2026-12-11", "to": "2026-12-17"}
    assert body["previous"] == {"from": "2026-12-04", "to": "2026-12-10"}
    assert body["as_of"] == NOW.isoformat() and len(body["buckets"]) == 7
    assert {"fptshop", "long_chau"} <= {t["id"] for t in body["tenants"]}
    assert set(body["tenants"][0]) == {"id", "name"}
    assert set(body["kpis"]) == KPI_KEYS
    assert body["kpis"]["runs"] == {"current": 0, "previous": 0, "series": [0] * 7}
    assert set(body["kpis"]["workflows"]) == {"published", "ran", "previous_ran"}
    assert set(body["kpis"]["workers_active"]) == {"current", "previous", "total"}
    assert set(body["kpis"]["duration_p50_s"]) == {"current", "previous", "machine", "wait",
                                                   "series"}
    assert body["kpis"]["duration_p50_s"]["current"] is None     # no data is not 0
    assert body["outcomes"] == {"full_auto": 0, "human": 0, "failed": 0, "running": 0}
    assert [b["bucket"] for b in body["runs_by_bucket"]] == body["buckets"]
    assert set(body["timing_by_bucket"][0]) == {"bucket", "machine_p50_s", "wait_p50_s",
                                                "total_p90_s"}
    assert [d["id"] for d in body["departments"]] == ["ams", "hr", "unassigned"]
    assert all(set(d) == DEPARTMENT_KEYS for d in body["departments"])
    assert [d["has_dashboard"] for d in body["departments"]] == [True, False, False]
    assert body["top_workflows"] == []
    assert body["top_workflows_auto"] == [] and body["top_workflows_manual"] == []
    assert len(body["growth"]) == 12 and set(body["growth"][0]) == {"month", "workers",
                                                                    "workflows"}
    assert len(body["heatmap"]) == 7 and all(len(row) == 24 for row in body["heatmap"])
    kinds = {a["kind"] for a in body["attention"]}
    assert "idle_department" in kinds and kinds <= {"idle_workflow", "idle_department",
                                                    "high_error"}


def test_window_range_and_tenant_are_echoed(api):
    body = api.get(SUMMARY, window="30", tenant="fptshop").json()
    assert body["window"] == "30" and body["tenant"] == "fptshop" and len(body["buckets"]) == 30
    assert body["granularity"] == "day"
    body = api.get(SUMMARY, window="today").json()
    assert body["hourly"] is True and body["buckets"][-1] == "2026-12-17T12:00"
    assert body["granularity"] == "hour"
    body = api.get(SUMMARY, **{"from": "2026-12-15", "to": "2026-12-16"}).json()
    assert body["window"] is None and body["buckets"] == ["2026-12-15", "2026-12-16"]
    body = api.get(SUMMARY, **{"from": "2025-11-17", "to": "2026-12-16"}).json()    # 395 days
    assert body["granularity"] == "week" and body["buckets"][0] == "2025-11-17"
    assert body["buckets"][-1] == "2026-12-14" and body["hourly"] is False
    body = api.get(SUMMARY, **{"from": "2023-01-01", "to": "2026-12-16"}).json()
    assert body["granularity"] == "month" and body["buckets"][0] == "2023-01"
    assert body["buckets"][-1] == "2026-12"
    assert api.get(SUMMARY, tenant="").json()["tenant"] is None


# ── the tenant boundary ──────────────────────────────────────────────────────

def test_an_admin_of_a_tenant_is_locked_to_it(api):
    body = api.get(SUMMARY, ADMIN_FPT).json()
    assert body["tenant"] == "fptshop"
    assert [t["id"] for t in body["tenants"]] == ["fptshop"]      # no other tenant's slug or name
    for own in ({"tenant": "fptshop"}, {"tenant": ""}, {"tenant": " fptshop "}):
        resp = api.get(SUMMARY, ADMIN_FPT, **own)
        assert resp.status_code == 200, resp.text
        assert resp.json()["tenant"] == "fptshop"
        assert [t["id"] for t in resp.json()["tenants"]] == ["fptshop"]


@pytest.mark.parametrize("other", ["long_chau", "no_such_tenant"])
def test_an_admin_of_a_tenant_cannot_ask_for_another_one(api, monkeypatch, other):
    def no_read():
        raise AssertionError("the store was read before the tenant was checked")

    monkeypatch.setattr(platform, "_get_store", no_read)
    forbidden, rejected = _total("forbidden"), _total("rejected")
    resp = api.get(SUMMARY, ADMIN_FPT, tenant=other)
    assert resp.status_code == 403, resp.text            # not a 422: the registry is not probed
    assert _total("forbidden") == forbidden + 1 and _total("rejected") == rejected


def test_an_admin_with_no_tenant_sees_every_tenant_and_picks_any(api):
    body = api.get(SUMMARY, ADMIN).json()
    assert body["tenant"] is None
    assert {"fptshop", "long_chau"} <= {t["id"] for t in body["tenants"]}
    for slug in ("fptshop", "long_chau"):
        picked = api.get(SUMMARY, ADMIN, tenant=slug).json()
        assert picked["tenant"] == slug
        assert {"fptshop", "long_chau"} <= {t["id"] for t in picked["tenants"]}


# ── the 422s ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("params,field", [
    ({"days": "7"}, "days"),
    ({"department": "ams"}, "department"),
    ({"window": "5"}, "window"),
    ({"tenant": "no_such_tenant"}, "tenant"),
    ({"from": "2026-12-15"}, "to"),
    ({"to": "2026-12-15"}, "from"),
    ({"from": "2026-12-16", "to": "2026-12-15"}, "from"),
    ({"from": "15/12/2026", "to": "2026-12-16"}, "from"),
])
def test_422_names_the_field(api, params, field):
    resp = api.get(SUMMARY, **params)
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert detail["error"] == "INVALID_QUERY" and detail["field"] == field


# ── can_all ──────────────────────────────────────────────────────────────────

def test_can_all_is_true_for_an_admin_and_false_for_a_lead(api):
    admin = api.get("/insights/departments", ADMIN).json()
    assert admin["can_all"] is True and admin["can_pick"] is True
    assert [d["id"] for d in admin["items"]] == ["ams"]
    lead = api.get("/insights/departments", AMS_LEAD).json()
    assert lead["can_all"] is False and lead["can_pick"] is False
    assert [d["id"] for d in lead["items"]] == ["ams"]
    assert api.get("/insights/departments", SERVICE_ADMIN).status_code == 403


# ── failing loud, counted ────────────────────────────────────────────────────

def test_a_broken_source_is_a_500_never_zero(api, monkeypatch):
    def broken(*a, **k):
        raise it.InsightsSourceError("runs", "run status 'weird' has no outcome class")

    monkeypatch.setattr(ip, "summary", broken)
    resp = api.get(SUMMARY)
    assert resp.status_code == 500
    assert resp.json()["detail"] == {"error": "INSIGHTS_SOURCE_BROKEN", "block": "runs",
                                     "message": "run status 'weird' has no outcome class"}


def test_a_statement_timeout_is_a_503_and_counted(api, monkeypatch):
    def slow(*a, **k):
        raise ip.InsightsTimeoutError("the platform summary ran past 20000 ms")

    monkeypatch.setattr(ip, "summary", slow)
    before = _total("timeout")
    resp = api.get(SUMMARY)
    assert resp.status_code == 503
    assert resp.json()["detail"] == {"error": "INSIGHTS_TIMEOUT"}
    assert _total("timeout") == before + 1


def test_requests_are_counted_by_outcome(api):
    ok, invalid, forbidden = _total("ok"), _total("invalid"), _total("forbidden")
    assert api.get(SUMMARY).status_code == 200
    assert api.get(SUMMARY, days="7").status_code == 422
    assert api.get(SUMMARY, AMS_LEAD).status_code == 403
    assert (_total("ok"), _total("invalid"), _total("forbidden")) == (
        ok + 1, invalid + 1, forbidden + 1)
    assert REGISTRY.get_sample_value("agentos_insights_platform_seconds_count") is not None


# ── the Excel file (issue #3399) ─────────────────────────────────────────────

def _book(resp):
    from openpyxl import load_workbook

    return load_workbook(BytesIO(resp.content))


def _disposition(name: str) -> str:
    return f'attachment; filename="{name}"'


def test_export_admin_gets_the_workbook(api):
    ok = _total("ok")
    resp = api.get(EXPORT)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == ix.MEDIA_TYPE
    assert resp.headers["content-disposition"] == _disposition(
        "all-platform-20261211-20261217.xlsx")
    assert resp.headers["cache-control"] == "no-store"
    assert _book(resp).sheetnames == SHEETS
    assert _total("ok") == ok + 1


def test_export_file_name_follows_the_period(api):
    resp = api.get(EXPORT, **{"from": "2026-12-15", "to": "2026-12-16"})
    assert resp.headers["content-disposition"] == _disposition(
        "all-platform-20261215-20261216.xlsx")
    resp = api.get(EXPORT, window="today")
    assert resp.headers["content-disposition"] == _disposition(
        "all-platform-20261217-20261217.xlsx")
    resp = api.get(EXPORT, window="30", tenant="long_chau")
    assert resp.headers["content-disposition"] == _disposition(
        "long-chau-platform-20261118-20261217.xlsx")


def test_export_an_admin_of_a_tenant_gets_their_own_file(api):
    names = {t["id"]: t["name"] for t in api.get(SUMMARY, ADMIN).json()["tenants"]}
    for own in ({}, {"tenant": "fptshop"}, {"tenant": ""}):
        resp = api.get(EXPORT, ADMIN_FPT, **own)
        assert resp.status_code == 200, resp.text
        disposition = resp.headers["content-disposition"]
        assert disposition.startswith('attachment; filename="fptshop-platform-')
        book = _book(resp)
        assert book.sheetnames == SHEETS
        header = {row[0]: row[1] for row in book[SHEETS[0]].iter_rows(values_only=True)}
        assert header["Pháp nhân"] == names["fptshop"]
        assert "long_chau" not in {c for r in book[SHEETS[1]].iter_rows(values_only=True)
                                   for c in r}


@pytest.mark.parametrize("other", ["long_chau", "no_such_tenant"])
def test_export_an_admin_of_a_tenant_cannot_ask_for_another_one(api, monkeypatch, other):
    def no_read():
        raise AssertionError("the store was read before the tenant was checked")

    monkeypatch.setattr(platform, "_get_store", no_read)
    forbidden, rejected = _total("forbidden"), _total("rejected")
    resp = api.get(EXPORT, ADMIN_FPT, tenant=other)
    assert resp.status_code == 403, resp.text
    assert _total("forbidden") == forbidden + 1 and _total("rejected") == rejected


@pytest.mark.parametrize("viewer", [AMS_LEAD, SERVICE_ADMIN, OPERATOR],
                         ids=lambda p: p.username)
def test_export_who_may_call_only_a_human_admin_403(api, monkeypatch, viewer):
    def no_read():
        raise AssertionError("the store was read for a caller that is not an admin")

    monkeypatch.setattr(platform, "_get_store", no_read)
    assert api.get(EXPORT, viewer).status_code == 403
    assert api.get(EXPORT, viewer, tenant="fptshop", window="30").status_code == 403


@pytest.mark.parametrize("params,field", [
    ({"days": "7"}, "days"),
    ({"department": "ams"}, "department"),
    ({"window": "5"}, "window"),
    ({"tenant": "no_such_tenant"}, "tenant"),
    ({"from": "2026-12-15"}, "to"),
    ({"from": "2026-12-16", "to": "2026-12-15"}, "from"),
])
def test_export_422_names_the_field(api, params, field):
    resp = api.get(EXPORT, **params)
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert detail["error"] == "INVALID_QUERY" and detail["field"] == field


def test_export_a_broken_source_is_a_500_never_a_file(api, monkeypatch):
    def broken(*a, **k):
        raise it.InsightsSourceError("runs", "run status 'weird' has no outcome class")

    monkeypatch.setattr(ip, "summary", broken)
    resp = api.get(EXPORT)
    assert resp.status_code == 500
    assert resp.json()["detail"]["error"] == "INSIGHTS_SOURCE_BROKEN"
