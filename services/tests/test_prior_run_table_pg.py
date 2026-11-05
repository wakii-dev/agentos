"""``prior_run_table`` — the run-lookup SQL on REAL Postgres (GitLab #1851, R-14).

The pure suite (``test_prior_run_table.py``) pins the SQL text and the guards with a fake
store; this file runs the SAME activity against the migrated schema (``pg_store``), so the
JSONB ``inputs_json ->> %s`` match, the joins on ``run_steps`` and ``make_interval`` are
executed for real. Rows are written through the store's own writers (``create_run`` /
``step_started`` / ``step_finished`` / ``set_run_status``) — the path a real run takes.
Pinned (red when broken): the newest matching run wins; another tenant, another workflow,
another anchor, a failed run, a run whose saved step did not succeed and the current run
itself never match; ``max_age_days`` bounds ``finished_at``; a hit is audited.
"""
from __future__ import annotations

import pytest

from services.runtime.activities import prior_run_table as prt

WF, OTHER_WF, TENANT = "wf_prior_pg", "wf_prior_pg_other", "t_prior"
DEF = {"steps": [{"id": "s00_saved"}, {"id": "s04_result"}],
       "result_steps": [{"step": "s04_result", "columns": ["a"]}]}


@pytest.fixture(autouse=True)
def _definition(monkeypatch):
    from services.runtime.workflow_versions import runtime_load

    monkeypatch.setattr(runtime_load, "definition_for_activity",
                        lambda store, wf, run_id=None: (DEF, "pinned"))


def _seed_workflows(store) -> None:
    with store._conn() as c:
        for wf in (WF, OTHER_WF):
            store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                        "ON CONFLICT (id) DO NOTHING", (wf, wf))


def _run(store, *, tenant=TENANT, wf=WF, anchor="ORD-1", status="succeeded",
         saved_status="succeeded", rows=None) -> str:
    """One run with ``s00_saved`` (input ``anchor``) and ``s04_result`` (a saved table)."""
    run_id = store.create_run(wf, "1.0", {"chain": tenant}, "/tmp/ws")
    sid = store.step_started(run_id, "s00_saved", "ai_generated")
    store.step_finished(sid, "succeeded", outputs={"rows": []}, inputs={"anchor": anchor})
    sid = store.step_started(run_id, "s04_result", "ai_generated")
    store.step_finished(sid, saved_status,
                        outputs={"rows_derived": rows if rows is not None else [{"a": run_id}]})
    store.set_run_status(run_id, status)
    return run_id


async def _lookup(store, current: str, *, tenant=TENANT, anchor="ORD-1", **params) -> list:
    ctx = {"store": store, "task_id": "s00_saved", "tenant_id": tenant,
           "inputs": {"anchor": anchor}}
    fetch = {"source": "live", "access_method": prt.ACCESS_METHOD,
             "params": {"step": "s04_result", "anchor_input": "anchor", **params}}
    return (await prt.prior_run_table(ctx, run_id=current, fetch=fetch))["records"]


@pytest.mark.asyncio
async def test_the_newest_matching_run_of_the_same_tenant_and_workflow_wins(pg_store):
    store = pg_store
    _seed_workflows(store)
    _run(store, rows=[{"a": "older"}])
    newest = _run(store, rows=[{"a": "newest"}])
    _run(store, tenant="t_other", rows=[{"a": "other tenant"}])
    _run(store, wf=OTHER_WF, rows=[{"a": "other workflow"}])
    _run(store, anchor="ORD-2", rows=[{"a": "other anchor"}])
    _run(store, status="failed", rows=[{"a": "failed run"}])
    _run(store, saved_status="failed", rows=[{"a": "saved step failed"}])
    current = store.create_run(WF, "1.0", {"chain": TENANT}, "/tmp/ws")

    rows = await _lookup(store, current)
    assert [r["a"] for r in rows] == ["newest"]
    assert rows[0][prt.RUN_ID_COLUMN] == newest and rows[0][prt.FINISHED_COLUMN]
    with store._conn() as c:
        audited = store._fetchone(c, "SELECT payload_json FROM audit_events WHERE run_id = %s "
                                     "AND event_type = %s", (current, prt.AUDIT_EVENT))
    assert audited is not None


@pytest.mark.asyncio
async def test_no_match_is_empty_and_the_current_run_never_matches_itself(pg_store):
    store = pg_store
    _seed_workflows(store)
    only = _run(store)
    assert await _lookup(store, only) == []  # itself excluded (r.run_id <> current)
    other = store.create_run(WF, "1.0", {"chain": TENANT}, "/tmp/ws")
    assert await _lookup(store, other, anchor="ORD-404") == []


@pytest.mark.asyncio
async def test_max_age_days_bounds_finished_at(pg_store):
    store = pg_store
    _seed_workflows(store)
    old = _run(store)
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET finished_at = NOW() - INTERVAL '10 days' "
                    "WHERE run_id = %s", (old,))
    current = store.create_run(WF, "1.0", {"chain": TENANT}, "/tmp/ws")
    assert await _lookup(store, current, max_age_days=7) == []
    assert [r[prt.RUN_ID_COLUMN] for r in await _lookup(store, current, max_age_days=30)] == [old]


@pytest.mark.asyncio
async def test_a_run_of_another_tenant_is_refused(pg_store):
    store = pg_store
    _seed_workflows(store)
    current = store.create_run(WF, "1.0", {"chain": "t_other"}, "/tmp/ws")
    with pytest.raises(prt.PriorRunTableError, match="tenant"):
        await _lookup(store, current)
