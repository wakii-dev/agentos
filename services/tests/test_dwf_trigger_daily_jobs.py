"""C-portal integration (mcp-enabler R-6): the owner-credential expiry/reminder job runs
on a daily Temporal Schedule, exactly once per calendar day. PG-only."""
from __future__ import annotations

import asyncio

import pytest


@pytest.fixture
def store(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
    return pg_store


def test_job_runs_once_per_day(store, monkeypatch):
    from services.runtime.tools import mcp_credentials_jobs
    from services.runtime.triggers.daily_jobs import run_credential_expiry_for_day

    calls: list = []

    def fake_job(conn, **_kw):
        calls.append(conn)
        return {"expired": 1, "reminded": 0, "outcomes": {"sent": 1}}

    monkeypatch.setattr(mcp_credentials_jobs, "run_credential_expiry_job", fake_job)
    first = run_credential_expiry_for_day(store, "2026-10-24")
    again = run_credential_expiry_for_day(store, "2026-10-24")   # second firing same day
    nxt = run_credential_expiry_for_day(store, "2026-10-25")
    assert first["expired"] == 1 and again == {"day": "2026-10-24", "skipped": "already_ran"}
    assert nxt["expired"] == 1 and len(calls) == 2
    with store._conn() as conn:
        row = store._fetchone(conn, "SELECT result FROM scheduled_job_days WHERE "
                                    "job_day = '2026-10-24'", ())
    assert row["result"]["outcomes"] == {"sent": 1}


def test_real_job_is_callable_on_an_empty_registry(store, monkeypatch):
    """The canonical entry point runs against the real schema (no credentials ⇒ no send)."""
    from services.runtime.triggers.daily_jobs import run_credential_expiry_for_day

    monkeypatch.setattr("services.runtime.tools.mcp_credentials_jobs._default_send",
                        lambda *a, **k: pytest.fail("nothing to send"))
    out = run_credential_expiry_for_day(store, "2026-10-26")
    assert out == {"day": "2026-10-26", "expired": 0, "reminded": 0, "outcomes": {}}


def test_schedule_is_daily_in_vn_time_and_never_overlaps():
    from temporalio.client import ScheduleOverlapPolicy

    from services.runtime.triggers import daily_jobs, workflows

    s = daily_jobs.build_credential_expiry_schedule()
    assert s.action.workflow == daily_jobs.CREDENTIAL_EXPIRY_WORKFLOW
    assert s.spec.cron_expressions == ["0 8 * * *"]
    assert s.spec.time_zone_name == "Asia/Ho_Chi_Minh"
    assert s.policy.overlap == ScheduleOverlapPolicy.SKIP
    wf = workflows.CredentialExpiryWorkflow.__temporal_workflow_definition.name
    assert wf == daily_jobs.CREDENTIAL_EXPIRY_WORKFLOW
    act = daily_jobs.run_credential_expiry_daily.__temporal_activity_definition.name
    assert act == workflows.CREDENTIAL_EXPIRY_ACTIVITY == daily_jobs.CREDENTIAL_EXPIRY_ACTIVITY
    assert workflows.CredentialExpiryWorkflow in workflows.TRIGGER_WORKFLOWS
    assert daily_jobs.run_credential_expiry_daily in daily_jobs.DAILY_JOB_ACTIVITIES


def test_arming_twice_updates_the_one_schedule():
    """Every daily job has ONE schedule (S2b added the workflow OCR expiry)."""
    from temporalio.client import ScheduleAlreadyRunningError

    from services.runtime.triggers.daily_jobs import (CREDENTIAL_EXPIRY_SCHEDULE_ID,
                                                      OCR_EXPIRY_SCHEDULE_ID, arm_daily_jobs)

    from services.runtime.tools.vendor_oauth_worker import REFRESH_SCHEDULE_ID

    # the vendor token refresh tick (mcp-external-gateway T-10) is an interval, not a cron
    crons = {CREDENTIAL_EXPIRY_SCHEDULE_ID: ["0 8 * * *"], OCR_EXPIRY_SCHEDULE_ID: ["30 2 * * *"],
             REFRESH_SCHEDULE_ID: []}

    class Handle:
        updated: list = []

        def __init__(self, sid):
            self.sid = sid

        async def update(self, fn):
            Handle.updated.append(self.sid)
            assert fn(None).schedule.spec.cron_expressions == crons[self.sid]

    class Client:
        created: list = []

        async def create_schedule(self, sid, schedule):
            if sid in self.created:
                raise ScheduleAlreadyRunningError()
            self.created.append(sid)

        def get_schedule_handle(self, sid):
            assert sid in crons
            return Handle(sid)

    client = Client()
    assert asyncio.run(arm_daily_jobs(client)) == list(crons)
    asyncio.run(arm_daily_jobs(client))
    assert Client.created == list(crons) and Handle.updated == list(crons)
