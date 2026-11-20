"""R-18 / G-7 (spec hr-07b-econtract-signing-reminder): a scheduled firing is skipped
when a PERSON already ran the workflow to success on the same calendar day (schedule
zone), opt-in per schedule via ``inputs.skip_if_manual_success: "day"``.

Offline tests use a fake store whose ``_fetchall`` applies the query's parameters
(workflow, tenant, status, time window) to an in-memory ``runs`` list — the initiator
filter is deliberately NOT emulated, so the Python ``run_owner`` rule is what excludes
non-person runs here. ``test_manual_success_today_pg`` runs the real SQL on PostgreSQL.
"""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOON_VN = datetime(2026, 11, 20, 12, 0, tzinfo=VN)
WF = "wf_hr07b_skip"
TENANT = "fpt_retail"


def _run(run_id, *, initiator="hr.user", status="succeeded", started_at=None,
         workflow_id=WF, tenant_id=TENANT):
    return {"run_id": run_id, "initiator": initiator, "status": status,
            "started_at": started_at or datetime(2026, 11, 20, 9, 0, tzinfo=VN),
            "workflow_id": workflow_id, "tenant_id": tenant_id}


class _FakeStore:
    def __init__(self, runs=(), workflow_row=None):
        self.runs = list(runs)
        self.workflow_row = workflow_row
        self.audits: list[dict] = []
        self.created: list[dict] = []
        self.queries: list[tuple] = []

    @contextmanager
    def _conn(self):
        yield object()

    def _fetchone(self, _c, sql, params=()):
        assert "FROM workflows" in sql, sql
        return self.workflow_row

    def _fetchall(self, _c, sql, params=()):
        self.queries.append((sql, params))
        wf, tenant, start, end, _non_person = params
        rows = [r for r in self.runs
                if r["workflow_id"] == wf and r["tenant_id"] == tenant
                and r["status"] == "succeeded" and start <= r["started_at"] < end]
        return sorted(rows, key=lambda r: r["started_at"], reverse=True)

    def audit(self, **kw):
        self.audits.append(kw)

    def create_run(self, **kw):  # pragma: no cover - must never be reached on a skip
        self.created.append(kw)
        return "run_should_not_exist"


# ── day_window ──────────────────────────────────────────────────────────────

def test_day_window_vn_midnight():
    from services.runtime.schedule_skip import day_window

    start, end = day_window(NOON_VN)
    assert start == datetime(2026, 11, 20, 0, 0, tzinfo=VN)
    assert end == NOON_VN
    assert start.utcoffset() == timedelta(hours=7)
    # VN midnight is 17:00 UTC of the previous day — never the server's UTC midnight.
    assert start.astimezone(timezone.utc) == datetime(2026, 11, 19, 17, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        day_window(datetime(2026, 11, 20, 12, 0))  # naive ⇒ fail loud, never guessed


# ── manual_success_today ────────────────────────────────────────────────────

def test_manual_success_same_day_skips():
    from services.runtime.schedule_skip import manual_success_today

    store = _FakeStore([_run("run_manual_0900")])
    assert manual_success_today(store, workflow_id=WF, tenant_id=TENANT,
                                now_local=NOON_VN) == "run_manual_0900"
    sql, params = store.queries[0]
    assert "%s" in sql and WF not in sql  # parameterized, never string-built
    assert "scheduler" in params[4]
    assert manual_success_today(object(), workflow_id=WF, tenant_id=TENANT,
                                now_local=NOON_VN) is None  # store without _conn


def test_manual_failed_does_not_skip():
    from services.runtime.schedule_skip import manual_success_today

    store = _FakeStore([_run("run_failed", status="failed"),
                        _run("run_cancelled", status="cancelled"),
                        _run("run_running", status="running")])
    assert manual_success_today(store, workflow_id=WF, tenant_id=TENANT,
                                now_local=NOON_VN) is None


def test_manual_yesterday_does_not_skip():
    from services.runtime.schedule_skip import manual_success_today

    # 23:30 VN on the 19th = 16:30 UTC on the 19th: before VN midnight ⇒ yesterday.
    late = datetime(2026, 11, 19, 23, 30, tzinfo=VN)
    store = _FakeStore([_run("run_yesterday", started_at=late),
                        _run("run_other_tenant", tenant_id="other"),
                        _run("run_after_now", started_at=NOON_VN + timedelta(minutes=1))])
    assert manual_success_today(store, workflow_id=WF, tenant_id=TENANT,
                                now_local=NOON_VN) is None


def test_scheduler_run_not_counted():
    from services.runtime.schedule_skip import manual_success_today

    store = _FakeStore([_run("run_sched", initiator="scheduler",
                             started_at=datetime(2026, 11, 20, 11, 0, tzinfo=VN)),
                        _run("run_trial", initiator="trial"),
                        _run("run_blank", initiator=None)])
    assert manual_success_today(store, workflow_id=WF, tenant_id=TENANT,
                                now_local=NOON_VN) is None
    store.runs.append(_run("run_person", started_at=datetime(2026, 11, 20, 8, 0, tzinfo=VN)))
    assert manual_success_today(store, workflow_id=WF, tenant_id=TENANT,
                                now_local=NOON_VN) == "run_person"


# ── create_scheduled_run (the activity) ─────────────────────────────────────

class _Reached(Exception):
    """The firing went past the skip point into the old path (identity stamp)."""


def _patch_activity(monkeypatch, store, seen: dict):
    from services.runtime import run_param_check, schedule_identity
    from services.runtime import store as store_mod

    monkeypatch.setattr(store_mod, "Store", lambda: store)
    monkeypatch.setattr(run_param_check, "schedule_now", lambda *a, **k: NOON_VN)

    def _identity(_store, _wf, _row, run_inputs):
        seen["inputs"] = dict(run_inputs)
        raise _Reached

    monkeypatch.setattr(schedule_identity, "apply_schedule_identity", _identity)


_WF_ROW = {"tenant_id": TENANT, "definition_json": {"steps": []}, "created_by": "hr.owner",
           "owner_role": "", "worker_id": None}


def test_create_scheduled_run_skips_without_run_row(monkeypatch):
    from services.runtime.schedule_skip import SCHEDULE_SKIPPED
    from services.runtime.workflow import create_scheduled_run

    store = _FakeStore([_run("run_manual_0900")], workflow_row=dict(_WF_ROW))
    seen: dict = {}
    _patch_activity(monkeypatch, store, seen)
    before = SCHEDULE_SKIPPED.labels("manual_run_succeeded")._value.get()

    boot = asyncio.run(create_scheduled_run(
        WF, {"skip_if_manual_success": "day", "notify_on": ["failed"]}))

    assert boot == {"skipped": True, "reason": "manual_run_succeeded",
                    "manual_run_id": "run_manual_0900", "workflow_def_id": WF}
    assert store.created == [] and "inputs" not in seen  # no run row, no identity gate
    assert len(store.audits) == 1
    audit = store.audits[0]
    assert audit["event_type"] == "schedule.skipped" and audit["tenant_id"] == TENANT
    assert audit["payload"] == {"workflow_id": WF, "reason": "manual_run_succeeded",
                                "manual_run_id": "run_manual_0900"}
    assert SCHEDULE_SKIPPED.labels("manual_run_succeeded")._value.get() == before + 1


def test_no_key_keeps_old_behaviour(monkeypatch):
    from services.runtime.workflow import create_scheduled_run

    store = _FakeStore([_run("run_manual_0900")], workflow_row=dict(_WF_ROW))
    seen: dict = {}
    _patch_activity(monkeypatch, store, seen)
    with pytest.raises(_Reached):
        asyncio.run(create_scheduled_run(WF, {"notify_on": ["failed"]}))
    assert seen["inputs"] == {"notify_on": ["failed"], "chain": TENANT}
    assert store.queries == [] and store.audits == []  # no lookup without the key

    # Key on, but no manual success today ⇒ the firing runs; the key is not a run input.
    store.runs = [_run("run_failed", status="failed")]
    with pytest.raises(_Reached):
        asyncio.run(create_scheduled_run(WF, {"skip_if_manual_success": "day"}))
    assert "skip_if_manual_success" not in seen["inputs"] and store.audits == []


def test_unknown_value_warns_and_runs(monkeypatch, caplog):
    from services.runtime.workflow import create_scheduled_run

    store = _FakeStore([_run("run_manual_0900")], workflow_row=dict(_WF_ROW))
    seen: dict = {}
    _patch_activity(monkeypatch, store, seen)
    with caplog.at_level(logging.WARNING, logger="agentos.runtime.schedule_skip"):
        with pytest.raises(_Reached):
            asyncio.run(create_scheduled_run(WF, {"skip_if_manual_success": "week"}))
    assert "skip_if_manual_success" not in seen["inputs"]
    assert store.queries == [] and store.audits == []
    assert any("skip_if_manual_success" in r.getMessage() for r in caplog.records)


# ── ScheduledRunWorkflow (body behind workflow.patched) ─────────────────────

def _drive_workflow(monkeypatch, boot: dict, *, patched: bool):
    from services.runtime import workflow as wf

    children: list = []

    async def _activity(name, **kw):
        assert name == "create_scheduled_run"
        return boot

    async def _child(*a, **kw):
        children.append(kw.get("id"))

    monkeypatch.setattr(wf.workflow, "execute_activity", _activity)
    monkeypatch.setattr(wf.workflow, "start_child_workflow", _child)
    monkeypatch.setattr(wf.workflow, "patched",
                        lambda pid: patched if pid == "schedule-skip-manual-success" else True)
    out = asyncio.run(wf.ScheduledRunWorkflow().run(WF, {}))
    return out, children


def test_scheduled_workflow_skip_starts_no_child(monkeypatch):
    skip = {"skipped": True, "reason": "manual_run_succeeded",
            "manual_run_id": "run_manual_0900", "workflow_def_id": WF}
    out, children = _drive_workflow(monkeypatch, skip, patched=True)
    assert out == skip and children == []

    boot = {"run_id": "run_sched_1", "workflow_def_id": WF, "inputs": {}}
    out, children = _drive_workflow(monkeypatch, boot, patched=True)
    assert out == {"run_id": "run_sched_1", "workflow_def_id": WF}
    assert children == ["run_sched_1"]


# ── pack lint ───────────────────────────────────────────────────────────────

def test_pack_lint_rejects_bad_value():
    from services.runtime.workforce_seed.pack_v2 import PackShapeError, _check_triggers

    ok = {"kind": "schedule", "cron": "0 12 * * *", "time_zone": "Asia/Ho_Chi_Minh",
          "inputs": {"skip_if_manual_success": "day", "notify_on": ["failed"]}}
    _check_triggers("wf_x", [ok])
    for bad in ("week", "", None, True, ["day"]):
        trigger = {**ok, "inputs": {"skip_if_manual_success": bad}}
        with pytest.raises(PackShapeError, match="skip_if_manual_success"):
            _check_triggers("wf_x", [trigger])


# ── real PostgreSQL (the SQL itself) ────────────────────────────────────────

@pytest.mark.skipif(not os.environ.get("AGENTOPS_TEST_PG_URL"),
                    reason="AGENTOPS_TEST_PG_URL not set (PG test runs on EKS)")
def test_manual_success_today_pg(pg_store):
    from services.runtime.schedule_skip import manual_success_today

    store = pg_store
    ts = store._now()
    definition = {"id": WF, "name": "WF", "version": "1.0.0",
                  "steps": [{"id": "a", "type": "noop", "title": "A"}]}
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
               "definition_json, status, created_by, created_at, updated_at, published_at, "
               "tenant_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (WF, "WF", "", "1.0.0", "", "hr.lead", store._json(definition), "published",
             "hr.owner", ts, ts, ts, TENANT))

    def _mint(initiator, status, started_at, tenant=TENANT):
        run_id = store.create_run(workflow_id=WF, workflow_version="",
                                  inputs={"chain": tenant}, workspace="/tmp",
                                  initiator=initiator)
        with store._conn() as c:
            store._exec(c, "UPDATE runs SET status=%s, started_at=%s WHERE run_id=%s",
                        (status, started_at, run_id))
        return run_id

    def _at(h, m=0, day=20):
        return datetime(2026, 11, day, h, m, tzinfo=VN)

    assert manual_success_today(store, workflow_id=WF, tenant_id=TENANT,
                                now_local=NOON_VN) is None
    _mint("hr.user", "failed", _at(8))
    _mint("hr.user", "succeeded", _at(23, 30, day=19))      # yesterday in VN
    _mint("scheduler", "succeeded", _at(11))                # not a person
    _mint("hr.user", "succeeded", _at(10), tenant="other")  # other tenant
    _mint("hr.user", "succeeded", _at(12, 30))              # after the firing
    assert manual_success_today(store, workflow_id=WF, tenant_id=TENANT,
                                now_local=NOON_VN) is None
    early = _mint("hr.user", "succeeded", _at(7))
    latest = _mint("hr.other", "succeeded", _at(9))
    assert early != latest
    assert manual_success_today(store, workflow_id=WF, tenant_id=TENANT,
                                now_local=NOON_VN) == latest
