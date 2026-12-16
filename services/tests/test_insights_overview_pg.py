"""portal-topbar-dashboard-overview T-B1 — the SQL half of ``GET /insights/overview`` on PostgreSQL.

PG-only (run via ``scripts/test-eks.sh services/tests/test_insights_overview_pg.py``). The offline
contract is ``test_insights_overview.py``; here the two GROUP BYs of ``runtime._runs_overview`` run
for real and must add up to ``Store.list_runs`` totals — for every scope the list knows (admin,
tenant, owner) — and the whole pipeline runs on the real store.

Red when reverted:
  * a GROUP BY not built from ``scope_clauses`` + ``filter_clauses``   → test_group_bys_add_up_*
  * the per-day bucket not in the given time zone                      → test_daily_uses_the_zone
  * ``build_overview`` reading a table the list does not                → test_the_whole_pipeline_*
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.api import _insights_overview as io
from services.api import routes_approvals
from services.runtime import _runs_overview as agg
from services.tests.test_approval_scope import ADMIN, LEAD, TENANT, World, _p, _seed_workflow

OTHER_TENANT = "long_chau"
TZ = "Asia/Ho_Chi_Minh"


def _make_run(store, workflow_id: str, tenant: str, who: str, status: str) -> str:
    run_id = store.create_run(workflow_id, "1", {"chain": tenant}, workspace="/tmp/ws",
                              initiator=who)
    if status != "pending":
        store.set_run_status(run_id, "running")
        store.set_run_status(run_id, status)
    return run_id


@pytest.fixture
def seeded(pg_store, monkeypatch):
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: pg_store)
    World(monkeypatch, None)
    for wf, dom in (("wf_ov_a", "ams"), ("wf_ov_b", "finance")):
        _seed_workflow(pg_store, wf, dom)
    plan = [("wf_ov_a", TENANT, "alice", "succeeded"), ("wf_ov_a", TENANT, "alice", "failed"),
            ("wf_ov_a", TENANT, "bob", "failed"), ("wf_ov_b", TENANT, "bob", "failed"),
            ("wf_ov_b", TENANT, "alice", "succeeded"), ("wf_ov_a", OTHER_TENANT, "zed", "failed"),
            ("wf_ov_b", OTHER_TENANT, "zed", "succeeded")]
    return [_make_run(pg_store, *row) for row in plan]


SCOPES = [(None, None), (TENANT, None), (TENANT, "alice"), (OTHER_TENANT, None)]


@pytest.mark.parametrize("tenant,owner", SCOPES)
def test_group_bys_add_up_to_the_runs_list_totals(pg_store, seeded, tenant, owner):
    since = datetime.now(timezone.utc) - timedelta(days=30)
    scope = {"tenant_id": tenant, "initiator": owner}
    daily = agg.daily_counts(pg_store, since=since, statuses=["succeeded", "failed"], tz=TZ,
                             **scope)
    for status in ("succeeded", "failed"):
        total = pg_store.list_runs(page=1, page_size=1, since=since, statuses=[status], **scope)[1]
        assert sum(n for (_day, st), n in daily.items() if st == status) == total, status
    top = agg.top_workflows(pg_store, since=since, statuses=["failed"], limit=5, **scope)
    failed = pg_store.list_runs(page=1, page_size=1, since=since, statuses=["failed"], **scope)[1]
    assert sum(w["failed"] for w in top) == failed
    assert [w["failed"] for w in top] == sorted((w["failed"] for w in top), reverse=True)


def test_daily_uses_the_zone(pg_store, seeded):
    since = datetime.now(timezone.utc) - timedelta(days=2)
    utc = agg.daily_counts(pg_store, since=since, statuses=["succeeded"], tz="UTC",
                           tenant_id=None, initiator=None)
    hcm = agg.daily_counts(pg_store, since=since, statuses=["succeeded"], tz=TZ,
                           tenant_id=None, initiator=None)
    assert sum(utc.values()) == sum(hcm.values()) == 3
    today_hcm = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=7))).date()
    assert all(day in {today_hcm.isoformat(), (today_hcm - timedelta(days=1)).isoformat()}
               for day, _st in hcm)


@pytest.mark.parametrize("viewer", [ADMIN, LEAD, _p("alice", "finance.approver")])
def test_the_whole_pipeline_runs_on_the_real_store(pg_store, seeded, viewer):
    got = io.build_overview(pg_store, viewer, 30)
    scope = {"tenant_id": None if viewer.is_admin else TENANT,
             "initiator": None if viewer.is_admin else viewer.username}
    assert got["runs"]["failed"] == pg_store.list_runs(
        page=1, page_size=1, statuses=["failed"],
        since=datetime.now(timezone.utc) - timedelta(days=30), **scope)[1]
    assert got["window_days"] == 30 and len(got["runs"]["daily"]) == 31
    assert isinstance(got["attention"]["system_errors"], int)
    assert got["top_failing_workflows"] == sorted(
        got["top_failing_workflows"], key=lambda w: (-w["failed"], w["workflow_id"]))
