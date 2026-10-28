"""T-6 (spec kb-doc-faq-lifecycle R-14, D-8, BR-08): the daily lifecycle job.

* the Temporal Schedule ``kb-lifecycle-daily`` (cron + time zone are DATA) is armed
  idempotently at worker boot;
* the workflow runs every step for every tenant and a failed step does not stop the
  next one (real sandbox, time-skipping server — skipped when the binary is absent);
* every step writes a ``kb_job_run`` row; running the job twice the same day changes
  nothing the second time (R-14) and sends nothing twice;
* a failing notification channel never fails the job.

The contracts owned by other slices (``doc_lifecycle`` T-4, ``faq_quality_metrics`` T-7)
are replaced by honest doubles in the unit tests; :func:`test_real_contracts_when_ready`
runs the real ones and skips while they still raise ``NotImplementedError``.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.api._kb_db import kb_connection
from services.runtime import kb_lifecycle_daily_workflow as wf
from services.runtime.activities import kb_lifecycle as job
from services.runtime.knowledge import doc_lifecycle, faq_quality_metrics, kb_notify
from services.runtime.knowledge import serving_gate
from services.tests._kb_doc_fixtures import TENANT, today
from services.tests._kb_identity import fake_idp  # noqa: F401 - autouse fixture
from services.tests.test_kb_notify import fake_directory
from services.tests.test_kb_warnings import (
    HR, add_faq, lifecycle_doc, member, recompute, serving_doc, set_faq, setting, sql,
)


@pytest.fixture(autouse=True)
def _test_connection(monkeypatch):
    """The job's connections go to the per-test database clone."""
    monkeypatch.setattr(job, "_connection", kb_connection)


# ── names, registration, schedule ────────────────────────────────────────────


def test_workflow_literals_are_the_registered_activity_names():
    registered = [a.__temporal_activity_definition.name for a in job.KB_LIFECYCLE_ACTIVITIES]
    assert registered == [wf.PLAN_ACTIVITY, *wf.STEP_ACTIVITIES]
    assert wf.KbLifecycleDailyWorkflow in wf.KB_LIFECYCLE_WORKFLOWS
    assert wf.KB_LIFECYCLE_SCHEDULE_ID == "kb-lifecycle-daily"


def test_the_worker_registers_and_arms_it():
    source = (Path(wf.__file__).resolve().parent / "worker.py").read_text()
    for needle in ("*KB_LIFECYCLE_WORKFLOWS", "*KB_LIFECYCLE_ACTIVITIES",
                   "await arm_kb_lifecycle_job(client)"):
        assert needle in source


class _Handle:
    updates: list = []

    async def update(self, fn):
        _Handle.updates.append(fn(None).schedule)


class _Client:
    def __init__(self) -> None:
        self.created: dict = {}

    async def create_schedule(self, sid, schedule):
        from temporalio.client import ScheduleAlreadyRunningError

        if sid in self.created:
            raise ScheduleAlreadyRunningError()
        self.created[sid] = schedule

    def get_schedule_handle(self, sid):
        assert sid == wf.KB_LIFECYCLE_SCHEDULE_ID
        return _Handle()


def test_arming_reads_cron_and_zone_from_settings_and_is_create_or_update():
    _Handle.updates = []
    client = _Client()
    assert asyncio.run(job.arm_kb_lifecycle_job(client)).startswith("kb-lifecycle-daily")
    spec = client.created[wf.KB_LIFECYCLE_SCHEDULE_ID].spec
    assert spec.cron_expressions == ["5 0 * * *"]
    assert spec.time_zone_name == "Asia/Ho_Chi_Minh"
    sql("UPDATE kb_lifecycle_setting SET value = '\"15 1 * * *\"'::jsonb "
        "WHERE tenant_id IS NULL AND key = 'daily_job_cron'")
    asyncio.run(job.arm_kb_lifecycle_job(client))  # second boot: update, not a 2nd schedule
    assert list(client.created) == [wf.KB_LIFECYCLE_SCHEDULE_ID]
    assert _Handle.updates[-1].spec.cron_expressions == ["15 1 * * *"]
    action = _Handle.updates[-1].action
    assert action.workflow == wf.KB_LIFECYCLE_WORKFLOW
    assert action.id == "kb-lifecycle-daily:run"


def test_an_unknown_time_zone_fails_loud_instead_of_running_in_utc():
    with pytest.raises(Exception):
        job.build_lifecycle_schedule("5 0 * * *", "Mars/Olympus")


def test_plan_takes_the_day_in_the_job_zone_and_marks_mondays_weekly():
    lifecycle_doc("effective")
    late_sunday_utc = datetime(2026, 10, 25, 17, 10, tzinfo=timezone.utc)  # Mon 00:10 +7
    plan = job.plan({}, now=late_sunday_utc)
    assert plan["day"] == "2026-10-26" and plan["weekly"] is True
    assert TENANT in plan["tenants"]
    manual = job.plan({"day": "2026-10-27", "tenants": ["nobody"]})
    assert manual == {"day": "2026-10-27", "weekly": False, "tenants": []}


@pytest.mark.asyncio
async def test_the_workflow_runs_every_step_and_survives_a_failed_one():
    from temporalio import activity
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    calls: list[tuple[str, str]] = []

    @activity.defn(name=wf.PLAN_ACTIVITY)
    async def _plan(payload: dict) -> dict:
        return {"day": "2026-10-26", "weekly": True, "tenants": ["t1", "t2"]}

    def _step(name: str):
        @activity.defn(name=name)
        async def run(args: dict) -> dict:
            calls.append((args["tenant_id"], name))
            if name == "kb_lifecycle_cutovers" and args["tenant_id"] == "t1":
                raise NotImplementedError("contract not ready")  # non-retryable
            return {"outcome": "ok"}
        return run

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")
    async with env:
        async with Worker(env.client, task_queue="tq-kb-lifecycle",
                          workflows=wf.KB_LIFECYCLE_WORKFLOWS,
                          activities=[_plan, *(_step(n) for n in wf.STEP_ACTIVITIES)]):
            result = await asyncio.wait_for(env.client.execute_workflow(
                wf.KbLifecycleDailyWorkflow.run, {}, id="kb-lifecycle-test",
                task_queue="tq-kb-lifecycle"), 60)
    assert calls == [(t, n) for t in ("t1", "t2") for n in wf.STEP_ACTIVITIES]
    assert result["tenants"]["t1"]["kb_lifecycle_cutovers"] == {
        "outcome": "failed", "error": "ApplicationError"}
    assert result["tenants"]["t1"]["kb_lifecycle_notify"] == {"outcome": "ok"}


# ── the steps on real data ───────────────────────────────────────────────────

def _fake_apply_dates(conn, tenant_id, today_):
    """Honest double of the T-4 contract: pending_effective → effective from the date,
    through the ONE serving writer. Idempotent like the contract."""
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_document d SET lifecycle_status = 'effective' "
                    "FROM kb_collection col WHERE col.id = d.collection_id "
                    "AND col.tenant_id = %s AND d.lifecycle_status = 'pending_effective' "
                    "AND d.effective_from <= %s RETURNING d.id", (tenant_id, today_))
        moved = [int(r["id"]) for r in cur.fetchall()]
    for document_id in moved:
        serving_gate.recompute(conn, tenant_id, document_id)
    return {"effective": len(moved), "expired": 0}


class _Sender:
    def __init__(self, outcome: str = "sent") -> None:
        self.outcome, self.calls = outcome, []

    def __call__(self, emails, text, *, tenant_id):
        self.calls.append(text)
        return SimpleNamespace(outcome=self.outcome, error="")


@pytest.fixture()
def contracts(monkeypatch):
    monkeypatch.setattr(doc_lifecycle, "apply_dates", _fake_apply_dates)
    monkeypatch.setattr(doc_lifecycle, "run_due_cutovers",
                        lambda conn, tenant_id, today_: {"cut_over": [], "overdue": []})
    breach = {"kind": "breach", "metric": "M1", "period": "week", "max_ratio": 0.25,
              "value": 0.4, "scope": {"since": "2026-10-19", "until": "2026-10-26"}}
    gap = {"kind": "not_configured", "metric": "M3", "period": "week"}
    monkeypatch.setattr(faq_quality_metrics, "check_thresholds",
                        lambda conn, tenant_id, *, period, today, **_kw: [breach, gap]
                        if period == "week" else [])
    sender = _Sender()
    monkeypatch.setattr(kb_notify, "_default_send", sender)
    monkeypatch.setattr(kb_notify, "_default_email_of", lambda user: f"{user}@fpt.example")
    monkeypatch.setattr(kb_notify, "_default_holders", fake_directory)   # identity directory
    return sender


@pytest.fixture()
def world() -> dict[str, int]:
    member("hr.lead1", HR, "kb.lead")
    setting(kb_notify.SETTING_AI_RECIPIENTS, ["ai.team1"])
    becomes_effective = lifecycle_doc("pending_effective", effective_from=today())
    add_faq(becomes_effective)
    empty_b = lifecycle_doc("pending_effective", effective_from=today() + timedelta(days=9))
    expiring = lifecycle_doc("effective", effective_to=today() + timedelta(days=3))
    old, _ = serving_doc()
    overdue = lifecycle_doc("effective", supersedes_id=old, effective_from=today(),
                            replace_confirmed=True)
    add_faq(overdue, status="candidate")
    serving, last = serving_doc()
    set_faq(last, "rejected")
    recompute(serving)
    return {"becomes_effective": becomes_effective, "empty_b": empty_b,
            "expiring": expiring, "overdue": overdue, "serving_empty": serving}


def _run_job(day: date, *, weekly: bool) -> dict[str, dict]:
    args = {"tenant_id": TENANT, "day": day.isoformat(), "weekly": weekly}
    return {step: job.run_named_step(step, args) for step in (
        "apply_dates", "cutovers", "scan", "reminders", "quality", "notify")}


def _snapshot() -> dict:
    return {
        "documents": sql("SELECT id, status, lifecycle_status, serving, serving_since, "
                         "empty_faq_since, row_version FROM kb_document ORDER BY id"),
        "faq": sql("SELECT id, status, row_version FROM kb_faq ORDER BY id"),
        "outbox": sql("SELECT id, job, outcome FROM kb_job_run WHERE job LIKE %s "
                      "ORDER BY id", ("kb_notify.%",)),
    }


def test_running_the_job_twice_changes_nothing_the_second_time(world, contracts):
    day = today()
    first = _run_job(day, weekly=True)
    assert all(r["outcome"] == "ok" for r in first.values()), first
    state = {r["id"]: r for r in _snapshot()["documents"]}
    assert state[world["becomes_effective"]]["serving"] is True
    assert state[world["empty_b"]]["empty_faq_since"] is not None
    emitted = first["reminders"]["emitted"]
    assert emitted[kb_notify.EVENT_EXPIRING_SOON] == 1
    assert emitted[kb_notify.EVENT_CUTOVER_OVERDUE] == 1
    assert emitted[kb_notify.EVENT_EMPTY_FAQ_DIGEST] == 1  # one digest for the department
    assert first["quality"]["breaches"] == {"document": 0, "week": 1}
    assert first["quality"]["emitted"] == 1  # the config gap is reported, not sent
    assert first["quality"]["config_gaps"]["week"][0]["metric"] == "M3"
    # the double reports no overdue pair, the Portal rule does: the drift is said out loud
    assert first["cutovers"]["drift"] == {"job": [], "portal": [world["overdue"]]}
    assert first["notify"]["outcomes"] == {"ok": 4}
    sent = len(contracts.calls)

    before = _snapshot()
    second = _run_job(day, weekly=True)
    assert _snapshot() == before  # R-14: the second run changes nothing
    assert len(contracts.calls) == sent  # and sends nothing twice
    assert second["scan"] == {"outcome": "ok", "entered": [], "left": [], "repaired": []}
    assert second["reminders"]["emitted"] == {} and second["quality"]["emitted"] == 0
    assert second["notify"]["delivered"] == 0
    runs = sql("SELECT job, outcome, detail FROM kb_job_run WHERE job LIKE %s ORDER BY id",
               ("kb_lifecycle.%",))
    assert len(runs) == 12 and {r["outcome"] for r in runs} == {"ok"}  # every run logged
    assert all(r["detail"]["day"] == day.isoformat() for r in runs)


def test_a_broken_channel_never_fails_the_job(world, contracts):
    contracts.outcome = "failed"  # FPT Chat on CI answers 401 (TD-2060)
    result = _run_job(today(), weekly=False)
    assert result["notify"]["outcome"] == "partial"
    assert result["notify"]["outcomes"] == {"failed": 3}
    row = sql("SELECT outcome, detail FROM kb_job_run WHERE job = 'kb_lifecycle.notify'")[0]
    assert row["outcome"] == "partial" and row["detail"]["outcomes"] == {"failed": 3}


def test_a_failing_step_is_recorded_on_its_row_then_raised(monkeypatch):
    def boom(conn, tenant_id, today_):
        raise RuntimeError("db went away")

    monkeypatch.setattr(doc_lifecycle, "apply_dates", boom)
    with pytest.raises(RuntimeError):
        job.run_named_step("apply_dates", {"tenant_id": TENANT, "day": "2026-10-27"})
    row, = sql("SELECT outcome, finished_at, detail FROM kb_job_run "
               "WHERE job = 'kb_lifecycle.apply_dates'")
    assert row["outcome"] == "failed" and row["finished_at"] is not None
    assert row["detail"]["error"] == "RuntimeError"


def test_a_step_without_tenant_or_day_is_refused():
    with pytest.raises(ValueError):
        job.run_named_step("scan", {"tenant_id": TENANT})


def test_real_contracts_when_ready(world):
    """Integration with the REAL T-4 / T-7 bodies; skips while they are stubs."""
    args = {"tenant_id": TENANT, "day": today().isoformat(), "weekly": True}
    steps = ("apply_dates", "cutovers", "scan", "reminders", "quality")
    for step in steps:
        try:
            job.run_named_step(step, args)
        except NotImplementedError as exc:
            pytest.skip(f"contract not implemented yet: {exc}")
    before = _snapshot()
    for step in steps:
        job.run_named_step(step, args)
    after = _snapshot()
    assert after["documents"] == before["documents"] and after["faq"] == before["faq"]
