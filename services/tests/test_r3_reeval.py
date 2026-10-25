"""T-22 — the bake-off re-evaluation clock (schedule + due rule + baseline in the DB).

Red when reverted:
  * due when there is no baseline, when the label count grew ≥ 20 %, or after 92 days;
  * the baseline is a tenant setting (DB), written by ``record-baseline`` and read back;
  * ``check_all`` sets ``agentos_intent_reeval_due`` per tenant with a published workflow;
  * the worker arms the schedule and registers the workflow + activity (string-named).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from services.runtime.intent import reeval_job, reeval_workflow

NOW = datetime(2026, 10, 25, tzinfo=timezone.utc)


def test_the_due_rule():
    base = {"labels": 10, "at": (NOW - timedelta(days=10)).isoformat()}
    assert reeval_job.due_reason(10, None, now=NOW) == "no_baseline"
    assert reeval_job.due_reason(11, base, now=NOW) is None
    assert reeval_job.due_reason(12, base, now=NOW) == "labels_grew"
    old = {"labels": 10, "at": (NOW - timedelta(days=93)).isoformat()}
    assert reeval_job.due_reason(10, old, now=NOW) == "age"


def test_the_baseline_lives_in_the_tenant_settings(pg_store, pg_conn):
    from services.runtime.intent.metrics import INTENT_REEVAL_DUE
    from services.runtime.intent.schema_ddl import apply_to
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
                    " visibility, status, definition_json) VALUES ('wf_r3', 'fptshop', 'x',"
                    " '', 'u', 'tenant', 'published', '{}'::jsonb) ON CONFLICT (id) DO NOTHING")
    pg_conn.commit()
    assert reeval_job.check_all(pg_conn, pg_store, now=NOW)["fptshop"] == "no_baseline"
    assert INTENT_REEVAL_DUE.labels(tenant="fptshop", reason="no_baseline")._value.get() == 1
    value = reeval_job.record_baseline(pg_store, pg_conn, "fptshop", selected=None, now=NOW)
    assert reeval_job.read_baseline(pg_store, "fptshop") == value
    assert reeval_job.check_all(pg_conn, pg_store, now=NOW)["fptshop"] is None
    assert INTENT_REEVAL_DUE.labels(tenant="fptshop", reason="no_baseline")._value.get() == 0


def test_the_worker_arms_the_schedule_and_registers_the_job():
    src = (Path(__file__).resolve().parents[1] / "runtime" / "worker.py").read_text()
    assert "await arm_reeval_job(client)" in src
    assert "*REEVAL_WORKFLOWS" in src and "*REEVAL_ACTIVITIES" in src
    assert reeval_workflow.REEVAL_ACTIVITY == reeval_job.check_intent_bakeoff_due.__temporal_activity_definition.name
    schedule = reeval_job.build_reeval_schedule()
    assert schedule.action.workflow == reeval_job.REEVAL_WORKFLOW
