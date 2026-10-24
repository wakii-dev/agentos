"""TD-1963: ``agentos_intent_examples_missing`` is refreshed on the worker's clock
(a Temporal Schedule armed at boot), not only when someone opens the coverage page."""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.intent import backfill, coverage_job, coverage_workflow
from services.tests._capability_support import (
    OTHER_TENANT, TENANT, fake_embed, seed_registry,
)


def _gauge(tenant: str) -> float:
    return backfill.INTENT_EXAMPLES_MISSING.labels(tenant=tenant)._value.get()


@pytest.fixture
def seeded(pg_conn):
    seed_registry(pg_conn)
    return pg_conn


def test_the_job_sets_the_gauge_for_every_tenant(seeded):
    backfill.INTENT_EXAMPLES_MISSING.labels(tenant=TENANT).set(-1)
    out = coverage_job.refresh_all(seeded)
    assert (out[TENANT], out[OTHER_TENANT]) == (3, 1)
    assert _gauge(TENANT) == 3 and _gauge(OTHER_TENANT) == 1
    backfill.backfill_tenant(seeded, tenant_id=TENANT, apply=True, embed=fake_embed)
    backfill.INTENT_EXAMPLES_MISSING.labels(tenant=TENANT).set(-1)
    assert coverage_job.refresh_all(seeded)[TENANT] == 0 and _gauge(TENANT) == 0


def test_a_tenant_without_published_workflows_is_reset_to_zero(seeded):
    coverage_job.refresh_all(seeded)
    with seeded.cursor() as cur:
        cur.execute("UPDATE workflows SET status = 'draft' WHERE tenant_id = %s",
                    (OTHER_TENANT,))
    seeded.commit()
    out = coverage_job.refresh_all(seeded)
    assert out[OTHER_TENANT] == 0 and _gauge(OTHER_TENANT) == 0


def test_the_schedule_fires_the_workflow_every_interval_without_overlap():
    from temporalio.client import ScheduleOverlapPolicy

    s = coverage_job.build_coverage_schedule()
    assert s.action.workflow == coverage_job.COVERAGE_WORKFLOW
    assert [i.every for i in s.spec.intervals] == [coverage_job.COVERAGE_EVERY]
    assert s.policy.overlap == ScheduleOverlapPolicy.SKIP
    wf = coverage_workflow.IntentCoverageWorkflow.__temporal_workflow_definition.name
    assert wf == coverage_job.COVERAGE_WORKFLOW
    act = coverage_job.refresh_intent_examples_missing.__temporal_activity_definition.name
    assert act == coverage_workflow.REFRESH_ACTIVITY
    assert coverage_workflow.IntentCoverageWorkflow in coverage_workflow.COVERAGE_WORKFLOWS
    assert coverage_job.refresh_intent_examples_missing in coverage_job.COVERAGE_ACTIVITIES


def test_the_worker_registers_and_arms_it():
    """RED when the worker stops registering the workflow/activity or arming the schedule."""
    from pathlib import Path

    source = (Path(coverage_job.__file__).resolve().parents[1] / "worker.py").read_text()
    for needle in ("*COVERAGE_WORKFLOWS", "*COVERAGE_ACTIVITIES", "await arm_coverage_job(client)"):
        assert needle in source


def test_arming_twice_updates_the_one_schedule():
    from temporalio.client import ScheduleAlreadyRunningError

    class Handle:
        updated = 0

        async def update(self, fn):
            Handle.updated += 1
            assert fn(None).schedule.spec.intervals[0].every == coverage_job.COVERAGE_EVERY

    class Client:
        created: list = []

        async def create_schedule(self, sid, schedule):
            if sid in self.created:
                raise ScheduleAlreadyRunningError()
            self.created.append(sid)

        def get_schedule_handle(self, sid):
            assert sid == coverage_job.COVERAGE_SCHEDULE_ID
            return Handle()

    client = Client()
    assert asyncio.run(coverage_job.arm_coverage_job(client)) == coverage_job.COVERAGE_SCHEDULE_ID
    asyncio.run(coverage_job.arm_coverage_job(client))
    assert Client.created == [coverage_job.COVERAGE_SCHEDULE_ID] and Handle.updated == 1
