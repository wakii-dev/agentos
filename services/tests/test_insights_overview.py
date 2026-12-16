"""portal-topbar-dashboard-overview T-B1 — ``GET /insights/overview`` (R-4, R-5).

Offline (no PostgreSQL): the viewer rules are the REAL ones (``_approval_scope`` on the
``test_approval_scope.World`` seams, ``routes_approvals._visible_rows``, the failed-run list
route, ``routes_runs.list_runs``); only the store reads are an in-memory fake. The contract:
for the SAME viewer every number equals the length / ``total`` of the list it links to.

Red when reverted:
  * pending / decided counts not taken from ``_visible_rows``        → test_numbers_equal_the_lists
  * failed-run counts not taken through ``failed_run_visible``        → test_numbers_equal_the_lists
  * runs totals not through the ``/runs`` scope + filter              → test_numbers_equal_the_lists
  * "Lỗi" widened past the Ca làm tab set (``failed``)                → test_run_status_sets_*
  * "Việc chờ tôi" shown to a viewer without ``tasks.manage``         → test_my_tasks_is_null_*
  * ``metrics.read`` not required / a window outside 7·30·90          → test_endpoint_*
The PG-only half (real SQL of the GROUP BYs, the full chain) is ``test_insights_overview_pg.py``.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import _approval_cross_tenant as xt
from services.api import _insights_overview as io
from services.api import routes_approval_failed_runs as failed_routes
from services.api import routes_approvals, routes_insights_overview, routes_runs, routes_tasks
from services.api.auth import Principal, current_principal
from services.tests.test_approval_scope import World, _p

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
NOW = datetime(2026, 12, 16, 5, 0, tzinfo=timezone.utc)  # 12:00 in Asia/Ho_Chi_Minh
DAYS = 30
SINCE = NOW - timedelta(days=DAYS)

ADMIN = _p("ops", "platform.admin")
LEAD = _p("lead.ams", "ams.lead")
OPERATOR = _p("op.ams", "ams.operator")
FIN_LEAD = _p("lead.fin", "finance.tax_lead")  # a lead of ANOTHER domain
STAFF = _p("alice", "finance.approver")        # an ordinary employee
VIEWERS = {"admin": ADMIN, "lead": LEAD, "operator": OPERATOR, "fin_lead": FIN_LEAD,
           "staff": STAFF}
METRICS_READ = {"platform.admin", "ams.lead", "finance.tax_lead"}   # who opens the page
TASKS_MANAGE = {"platform.admin", "finance.tax_lead"}                # who may open /tasks


def _ago(**kw) -> datetime:
    return NOW - timedelta(**kw)


def _approval(aid, run, status, *, tenant=TENANT, created=None, decided=None, by=None) -> dict:
    return {"approval_id": aid, "run_id": run, "status": status, "tenant_id": tenant,
            "created_at": created or _ago(hours=2), "decided_at": decided, "decided_by": by,
            "step_id": "s1"}


APPROVALS = [
    _approval("p_old", "r_ams", "pending", created=_ago(hours=30)),
    _approval("p_new", "r_ams", "pending", created=_ago(hours=2)),
    _approval("p_other", "r_ams", "pending", tenant=OTHER_TENANT, created=_ago(hours=50)),
    _approval("a_ok", "r_ams", "approved", created=_ago(days=3), decided=_ago(days=3, hours=-4),
              by="alice"),
    _approval("a_no", "r_ams", "rejected", created=_ago(days=2), decided=_ago(days=2, hours=-2),
              by="bob"),
    _approval("a_cancel", "r_ams", "cancelled", created=_ago(days=1), decided=_ago(days=1)),
    _approval("a_fin", "r_fin", "rejected", created=_ago(days=4), decided=_ago(days=4, hours=-1),
              by="carol"),
    _approval("a_old", "r_ams", "approved", created=_ago(days=60), decided=_ago(days=59),
              by="alice"),  # decided outside the window
]
RUN_DOMAINS = {"r_ams": "ams", "r_fin": "finance"}

def _failure(**kw) -> dict:
    base = {"item_key": "K-1", "workflow_id": "wf_a", "workflow_name": None, "run_id": "r4",
            "summary_step": None, "summary_tool": None, "hint_code": None, "hint_system": None,
            "hint_person": None, "created_at": NOW, "rerun_count": 0, "last_rerun_at": None,
            "last_rerun_by": None}
    return {**base, **kw}


_FAILURES = [
    {"id": 1, "kind": "needs_review", "summary_code": "needs_review", "domain": "ams",
     "tenant_id": TENANT, "monitor_email": ""},
    {"id": 2, "kind": "system", "summary_code": "tool_timeout", "domain": "ams",
     "tenant_id": TENANT, "monitor_email": ""},
    {"id": 3, "kind": "system", "summary_code": "tool_timeout", "domain": "finance",
     "tenant_id": TENANT, "monitor_email": ""},
    {"id": 4, "kind": "system", "summary_code": "login_expired", "domain": "ams",
     "tenant_id": OTHER_TENANT, "monitor_email": ""},
]
FAILURES = [_failure(**f) for f in _FAILURES]


def _run(rid, status, *, tenant=TENANT, who="alice", wf="wf_a", started=None) -> dict:
    return {"run_id": rid, "status": status, "tenant_id": tenant, "initiator": who,
            "workflow_id": wf, "started_at": started or _ago(days=1)}


RUNS = [
    _run("r1", "succeeded"), _run("r2", "succeeded", who="bob"), _run("r3", "succeeded", wf="wf_b"),
    _run("r4", "failed"), _run("r5", "failed", who="bob"), _run("r6", "failed", wf="wf_b"),
    _run("r7", "partially_failed"),             # NOT a "Lỗi" of the Ca làm tab (OQ-2)
    _run("r8", "awaiting_approval"), _run("r9", "pending"), _run("r10", "awaiting_login"),
    _run("r11", "succeeded", tenant=OTHER_TENANT), _run("r12", "failed", tenant=OTHER_TENANT),
    _run("r13", "succeeded", started=_ago(days=45)),   # before the window
]
TASKS = {TENANT: [{"id": "t1"}, {"id": "t2"}], OTHER_TENANT: [{"id": "t3"}]}


class FakeStore:
    """Only what the pipelines read: approvals, runs (scope = tenant + owner, as in SQL)."""

    def list_approvals(self, status=None, run_id=None, tenant_id=None):
        return [dict(r) for r in APPROVALS
                if (not status or r["status"] == status)
                and (tenant_id is None or r["tenant_id"] in (tenant_id, "", None))]

    def _runs(self, tenant_id, initiator, since, statuses):
        return [r for r in RUNS
                if (tenant_id is None or r["tenant_id"] in (tenant_id, "", None))
                and (initiator is None or r["initiator"] == initiator)
                and (since is None or r["started_at"] >= since)
                and (not statuses or r["status"] in statuses)]

    def list_runs(self, page=1, page_size=20, tenant_id=None, initiator=None, *, since=None,
                  statuses=None, workflow_id=None, q=None, mine_username=None):
        rows = self._runs(tenant_id, initiator, since, statuses)
        return rows[(page - 1) * page_size:page * page_size], len(rows)


@pytest.fixture
def store(monkeypatch) -> FakeStore:
    fake = FakeStore()
    World(monkeypatch, RUN_DOMAINS)                       # the real viewer rules, seams answered
    monkeypatch.setattr(xt, "_work_tenants", lambda *_a, **_k: [])
    monkeypatch.setattr(routes_approvals, "_only_assigned", lambda rows, p: rows)
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: fake)
    monkeypatch.setattr(routes_runs, "_get_store", lambda: fake)
    monkeypatch.setattr(failed_routes, "_get_store", lambda: fake)

    def failure_rows(_store, p, where, params):  # the tenant clause of ``_failure_rows``
        return [dict(r) for r in FAILURES if p.is_admin or r["tenant_id"] == p.tenant_id]

    monkeypatch.setattr(failed_routes, "_failure_rows", failure_rows)
    monkeypatch.setattr(routes_tasks, "pending_task_rows", lambda _s, tid: TASKS.get(tid, []))
    monkeypatch.setattr(io, "_allowed", lambda p, perm: bool(TASKS_MANAGE & set(p.roles)))
    monkeypatch.setattr(io, "_tenant_tz", lambda p: "Asia/Ho_Chi_Minh")
    monkeypatch.setattr(
        "services.runtime._runs_overview.daily_counts",
        lambda s, *, tenant_id, initiator, since, statuses, tz: _daily(fake, tenant_id, initiator,
                                                                       since, statuses))
    monkeypatch.setattr(
        "services.runtime._runs_overview.top_workflows",
        lambda s, *, tenant_id, initiator, since, statuses, limit: _top(fake, tenant_id, initiator,
                                                                        since, statuses, limit))
    return fake


def _daily(fake, tenant_id, initiator, since, statuses):
    out: dict = {}
    for r in fake._runs(tenant_id, initiator, since, statuses):
        key = (r["started_at"].astimezone(timezone(timedelta(hours=7))).date().isoformat(),
               r["status"])
        out[key] = out.get(key, 0) + 1
    return out


def _top(fake, tenant_id, initiator, since, statuses, limit):
    counts: dict = {}
    for r in fake._runs(tenant_id, initiator, since, statuses):
        counts[r["workflow_id"]] = counts.get(r["workflow_id"], 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return [{"workflow_id": w, "name": None, "failed": n} for w, n in ranked]


def _overview(store, viewer) -> dict:
    return io.build_overview(store, viewer, DAYS, now=lambda: NOW)


def _runs_total(viewer, statuses) -> int:
    """``total`` of the real ``GET /runs`` handler for the same window + status filter."""
    return asyncio.run(routes_runs.list_runs(
        page=1, page_size=1, p=viewer, since=SINCE, status=list(statuses), workflow_id=None,
        q=None, mine=False))["total"]


@pytest.mark.parametrize("name", list(VIEWERS))
def test_numbers_equal_the_lists(store, name):
    viewer = VIEWERS[name]
    got = _overview(store, viewer)
    pending = routes_approvals._visible_rows(store, viewer, "pending")
    assert got["attention"]["approvals_pending"] == len(pending)
    assert got["attention"]["approvals_pending_over_24h"] == sum(
        1 for r in pending if r["created_at"] < NOW - timedelta(hours=24))
    for status in ("approved", "rejected", "cancelled"):
        in_window = [r for r in routes_approvals._visible_rows(store, viewer, status)
                     if (r["decided_at"] or r["created_at"]) >= SINCE]
        assert got["approvals"][status] == len(in_window), status
    failed = asyncio.run(failed_routes.list_failed_runs(viewer))
    assert got["attention"]["needs_review"] == sum(1 for r in failed if r["kind"] == "needs_review")
    assert got["attention"]["system_errors"] == sum(1 for r in failed if r["kind"] == "system")
    runs = got["runs"]
    assert runs["succeeded"] == _runs_total(viewer, ["succeeded"])
    assert runs["failed"] == _runs_total(viewer, ["failed"])
    assert runs["waiting"] == _runs_total(viewer, ["pending", "awaiting_approval", "awaiting_login"])
    assert sum(d["succeeded"] for d in runs["daily"]) == runs["succeeded"]
    assert sum(d["failed"] for d in runs["daily"]) == runs["failed"]
    assert sum(c["count"] for c in got["top_failure_reasons"]) <= len(failed)


def test_the_viewers_really_differ(store):
    """The matrix is not vacuous: each rule bites on at least one pair of viewers."""
    pending = {n: _overview(store, v)["attention"]["approvals_pending"] for n, v in VIEWERS.items()}
    decided = {n: _overview(store, v)["approvals"]["rejected"] for n, v in VIEWERS.items()}
    failures = {n: _overview(store, v)["attention"]["system_errors"] for n, v in VIEWERS.items()}
    assert pending["admin"] == 3 and pending["lead"] == 2     # admin: every tenant
    assert decided["admin"] == 2 and decided["lead"] == 1 and decided["staff"] == 0
    assert failures["admin"] == 3 and failures["lead"] == 1 and failures["staff"] == 1  # staff: member of finance (C-2)
    runs = {n: _overview(store, v)["runs"]["succeeded"] for n, v in VIEWERS.items()}
    assert runs["admin"] == 4 and runs["lead"] == 0 and runs["staff"] == 2  # owner rule, not tenant


def test_pending_over_24h_is_a_fixed_named_threshold(store):
    assert io.PENDING_OVERDUE_HOURS == 24
    assert _overview(store, LEAD)["attention"]["approvals_pending_over_24h"] == 1


def test_average_decide_time_is_over_decided_not_cancelled(store):
    got = _overview(store, LEAD)["approvals"]
    # approved: 4h after … created 3d ago, decided 3d-(-4h)?  decided = created + 4h; rejected +2h
    assert got["avg_decide_seconds"] == round((4 * 3600 + 2 * 3600) / 2)
    assert _overview(store, STAFF)["approvals"]["avg_decide_seconds"] == 4 * 3600  # only a_ok
    assert _overview(store, OPERATOR)["approvals"]["avg_decide_seconds"] is None


def test_run_status_sets_follow_the_ca_lam_tabs(store):
    assert io.RUN_FAILED == ("failed",)            # tab "Lỗi" asks status=["failed"]
    assert io.run_waiting_statuses() == ("pending", "awaiting_approval", "awaiting_login")
    got = _overview(store, ADMIN)["runs"]
    assert got["failed"] == 4 and got["waiting"] == 3  # r7 partially_failed is in neither


def test_success_rate_and_top_workflows(store):
    got = _overview(store, LEAD)
    assert got["runs"]["success_rate"] is None             # lead owns no run
    assert _overview(store, ADMIN)["runs"]["success_rate"] == round(4 / 8, 4)
    top = _overview(store, ADMIN)["top_failing_workflows"]
    assert top[0] == {"workflow_id": "wf_a", "name": None, "failed": 3}
    assert len(top) <= io.TOP_N
    reasons = _overview(store, ADMIN)["top_failure_reasons"]
    assert reasons[0] == {"code": "tool_timeout", "count": 2}


def test_my_tasks_is_null_without_the_permission(store):
    assert _overview(store, LEAD)["attention"]["my_tasks"] is None
    assert _overview(store, FIN_LEAD)["attention"]["my_tasks"] == 2   # their tenant's rows only


# ── the endpoint ─────────────────────────────────────────────────────────────

@pytest.fixture
def client(store, monkeypatch):
    from services.api import authz_evaluator

    def authorize(p, key, *a, **k):
        return SimpleNamespace(allow=bool(METRICS_READ & set(p.roles)) if key == "metrics.read"
                               else False)

    monkeypatch.setattr(authz_evaluator, "authorize", authorize)
    monkeypatch.setattr(routes_insights_overview, "_get_store", lambda: store)
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.include_router(routes_insights_overview.router)
    app.add_exception_handler(AppException, app_exception_handler)
    who: dict[str, Principal] = {"p": LEAD}
    app.dependency_overrides[current_principal] = lambda: who["p"]
    c = TestClient(app, raise_server_exceptions=False)
    c.who = who  # type: ignore[attr-defined]
    return c


def test_endpoint_shape(client):
    resp = client.get("/insights/overview")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"window_days", "window_start", "attention", "runs", "approvals",
                         "top_failing_workflows", "top_failure_reasons"}
    assert body["window_days"] == 30
    assert set(body["attention"]) == {"approvals_pending", "approvals_pending_over_24h",
                                      "needs_review", "system_errors", "my_tasks"}
    assert set(body["runs"]) == {"succeeded", "failed", "waiting", "success_rate", "daily"}
    assert set(body["approvals"]) == {"approved", "rejected", "cancelled", "avg_decide_seconds"}
    assert all(set(d) == {"day", "succeeded", "failed"} for d in body["runs"]["daily"])


def test_endpoint_needs_metrics_read(client):
    client.who["p"] = STAFF
    assert client.get("/insights/overview").status_code == 403


@pytest.mark.parametrize("days", [7, 30, 90])
def test_endpoint_accepts_the_three_windows(client, days):
    body = client.get(f"/insights/overview?days={days}").json()
    assert body["window_days"] == days


@pytest.mark.parametrize("days", ["0", "15", "365", "abc"])
def test_endpoint_rejects_other_windows(client, days):
    assert client.get(f"/insights/overview?days={days}").status_code == 422


def test_endpoint_sends_only_counts_and_labels(client):
    text = client.get("/insights/overview").text
    for leaked in ("approval_id", "payload", "p_old", "monitor_email", "alice", "bob"):
        assert leaked not in text
