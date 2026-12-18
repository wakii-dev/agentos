"""insights-ticket-dashboard T-22 (#3387): the Jira status of the dashboard is refreshed on the
worker's clock — a Temporal Schedule armed at boot (every ten minutes, one pass at a time), whose
one activity runs ``insights_jira_store.refresh_once``. Offline: ``refresh_once`` is doubled (its
own tests are ``test_insights_jira_store_pg``).

Red when reverted:
  * the activity not calling ``refresh_once`` with the store / the time        → test_a_pass_*
  * a pass not counted ``ok`` / ``partial`` / ``error``, or an error swallowed → test_a_pass_*
  * the activity blocking the event loop (the read of Jira is synchronous)     → test_the_activity_*
  * the schedule not every ten minutes, or overlapping itself                  → test_the_schedule_*
  * the workflow / activity name drifting from the string the workflow uses    → test_the_names_*
  * arming twice creating a second schedule                                    → test_arming_*
  * the worker not registering or arming it                                    → test_the_worker_*
"""
from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from prometheus_client import REGISTRY

from services.runtime import insights_jira_refresh_workflow as wf
from services.runtime import insights_jira_store as jstore
from services.runtime.activities import insights_jira_refresh as act

NOW = datetime(2026, 12, 18, 3, 0, tzinfo=timezone.utc)


def _count(outcome: str) -> float:
    return REGISTRY.get_sample_value("agentos_insights_jira_refresh_total",
                                     {"outcome": outcome}) or 0.0


def _observed() -> float:
    return REGISTRY.get_sample_value("agentos_insights_jira_refresh_seconds_count") or 0.0


# ── a pass ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("failed,outcome", [((), "ok"), (("legal",), "partial")])
def test_a_pass_runs_refresh_once_and_is_counted(monkeypatch, failed, outcome):
    seen = []

    def refresh_once(store, now, **kw):
        seen.append((store, now, kw))
        return jstore.Refreshed(read=5, errors=2, skipped=7, failed_departments=failed)

    monkeypatch.setattr(jstore, "refresh_once", refresh_once)
    store, before, timed = object(), _count(outcome), _observed()
    out = act.run_refresh(store, NOW)
    assert seen == [(store, NOW, {})]
    assert out == {"outcome": outcome, "read": 5, "errors": 2, "skipped": 7,
                   "failed_departments": list(failed)}
    assert _count(outcome) - before == 1 and _observed() - timed == 1


def test_a_pass_without_a_given_store_or_time_uses_the_stores_door_and_the_clock(monkeypatch):
    import services.runtime.store as store_mod

    door, seen = object(), []
    monkeypatch.setattr(store_mod, "Store", lambda *a, **k: door)
    monkeypatch.setattr(jstore, "refresh_once",
                        lambda store, now: seen.append((store, now)) or jstore.Refreshed())
    act.run_refresh()
    (store, now), = seen
    assert store is door and now.tzinfo is not None
    assert abs(now - datetime.now(timezone.utc)) < timedelta(minutes=1)


def test_a_pass_that_raises_is_counted_and_re_raised_for_the_retry(monkeypatch):
    def boom(store, now):
        raise RuntimeError("db down")

    monkeypatch.setattr(jstore, "refresh_once", boom)
    before, timed = _count("error"), _observed()
    with pytest.raises(RuntimeError, match="db down"):
        act.run_refresh(object(), NOW)
    assert _count("error") - before == 1 and _observed() - timed == 1


def test_the_activity_runs_the_pass_off_the_event_loop(monkeypatch):
    where = []

    def run_refresh():
        where.append(threading.current_thread() is threading.main_thread())
        return {"outcome": "ok"}

    monkeypatch.setattr(act, "run_refresh", run_refresh)
    assert asyncio.run(act.insights_jira_refresh()) == {"outcome": "ok"}
    assert where == [False]


# ── names, schedule, arming ──────────────────────────────────────────────────

def test_the_names_the_workflow_uses_are_the_registered_ones():
    assert wf.InsightsJiraRefreshWorkflow.__temporal_workflow_definition.name == (
        wf.INSIGHTS_JIRA_REFRESH_WORKFLOW)
    assert act.insights_jira_refresh.__temporal_activity_definition.name == wf.REFRESH_ACTIVITY
    assert wf.REFRESH_ACTIVITY == "insights_jira_refresh"
    assert wf.InsightsJiraRefreshWorkflow in wf.INSIGHTS_JIRA_REFRESH_WORKFLOWS
    assert act.insights_jira_refresh in act.INSIGHTS_JIRA_REFRESH_ACTIVITIES


def test_the_activity_is_cut_before_the_next_tick_and_retried_once():
    assert wf.REFRESH_TIMEOUT == timedelta(minutes=9) < wf.REFRESH_EVERY
    assert wf.REFRESH_RETRY.maximum_attempts == 2


def test_the_schedule_fires_the_workflow_every_ten_minutes_without_overlap():
    from temporalio.client import ScheduleOverlapPolicy

    s = act.build_refresh_schedule()
    assert s.action.workflow == wf.INSIGHTS_JIRA_REFRESH_WORKFLOW
    assert [i.every for i in s.spec.intervals] == [timedelta(minutes=10)] == [wf.REFRESH_EVERY]
    assert s.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert wf.INSIGHTS_JIRA_REFRESH_SCHEDULE_ID == "insights-jira-refresh"


def test_arming_twice_updates_the_one_schedule():
    from temporalio.client import ScheduleAlreadyRunningError

    class Handle:
        updated = 0

        async def update(self, fn):
            Handle.updated += 1
            schedule = fn(None).schedule
            assert [i.every for i in schedule.spec.intervals] == [wf.REFRESH_EVERY]

    class Client:
        created: list = []

        async def create_schedule(self, sid, schedule):
            if sid in self.created:
                raise ScheduleAlreadyRunningError()
            self.created.append(sid)

        def get_schedule_handle(self, sid):
            assert sid == wf.INSIGHTS_JIRA_REFRESH_SCHEDULE_ID
            return Handle()

    client = Client()
    armed = asyncio.run(act.arm_insights_jira_refresh(client))
    assert armed == wf.INSIGHTS_JIRA_REFRESH_SCHEDULE_ID
    asyncio.run(act.arm_insights_jira_refresh(client))
    assert Client.created == [wf.INSIGHTS_JIRA_REFRESH_SCHEDULE_ID] and Handle.updated == 1


def test_the_worker_registers_and_arms_it():
    """RED when the worker stops registering the workflow / activity or arming the schedule."""
    source = (Path(act.__file__).resolve().parents[1] / "worker.py").read_text("utf-8")
    for needle in ("*ijr.INSIGHTS_JIRA_REFRESH_WORKFLOWS", "*ijr.INSIGHTS_JIRA_REFRESH_ACTIVITIES",
                   "ijr.arm_insights_jira_refresh"):
        assert needle in source


def test_no_loop_is_left_in_the_api():
    """The refresh lives on the worker's schedule, not in an api lifespan task."""
    api = Path(act.__file__).resolve().parents[2] / "api"
    assert not (api / "insights_jira_refresh.py").exists()
    assert "insights_jira" not in (api / "app.py").read_text("utf-8")
