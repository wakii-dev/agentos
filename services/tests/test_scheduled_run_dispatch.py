"""MR-B (P0-2 + Hazard-1): a scheduled/cron firing must (a) dispatch RunWorkflow
with the CORRECT 3-arg arity ``(run_id, workflow_def_id, inputs)`` and (b) create a
VISIBLE, tenant-stamped ``runs`` row so it appears in ``list_runs`` and is bound to
a tenant exactly like a MANUAL run.

Root cause this guards
----------------------
The Temporal Schedule action used to start ``RunWorkflow`` with ``args=[payload]``
(ONE dict) against ``RunWorkflow.run(run_id, workflow_def_id, inputs)`` — an ARITY
MISMATCH — and never called ``store.create_run``, so a fired scheduled run was
malformed AND invisible (no list_runs row, no tenant stamp, no audit). The fix
inserts a thin ``ScheduledRunWorkflow`` bootstrap that, on each firing:

  1. ``create_scheduled_run`` activity (DB I/O) mints a real, tenant-stamped run
     (tenant inherited from ``workflows.tenant_id``) → visible in ``list_runs``;
  2. starts ``RunWorkflow`` with the correct 3-arg arity as a detached child.

Part A (always runs): unit-call the bootstrap activity directly — proves the run
row is created, tenant-stamped from the workflow, visible via ``list_runs``, and
the returned dispatch shape carries ``(run_id, workflow_def_id, inputs)``.

Part B (runs when the Temporal time-skipping binary is available): the REAL
``ScheduledRunWorkflow`` on a ``WorkflowEnvironment`` mints the run and starts a
child ``RunWorkflow`` that completes WITHOUT an arity error.

Part C: the MANUAL path's workflow start arity is unchanged (regression pin).
"""
from __future__ import annotations

import asyncio

import pytest


def _seed_workflow(store, wf_id: str, tenant_id: str | None) -> None:
    """Seed a minimal active workflow row so the bootstrap can resolve its tenant.

    Idempotent: the per-worker TestStore DB persists across runs, so delete any
    prior row with this id first to avoid a UNIQUE collision on re-run.
    """
    with store._conn() as c:
        store._exec(c, "DELETE FROM workflows WHERE id=?", (wf_id,))
        store._exec(
            c,
            "INSERT INTO workflows (id, name, version, status, created_by, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (wf_id, "Scheduled WF", "1.0.0", "published", "seed", tenant_id),
        )


# ═══════════════════════════════════════════════════════════════════════════
# PART A — the bootstrap activity creates a VISIBLE, tenant-stamped run
# ═══════════════════════════════════════════════════════════════════════════
def test_create_scheduled_run_mints_visible_tenant_stamped_run():
    from services.runtime.workflow import create_scheduled_run
    from services.runtime.store import Store

    store = Store()  # TestStore (SQLite) per conftest
    _seed_workflow(store, "wf_sched_visible", "fptshop")

    boot = asyncio.run(create_scheduled_run(
        "wf_sched_visible",
        {"department_scope": ["finance"], "notify_on": ["failed"]},
    ))

    # (a) returned dispatch shape carries the 3 args RunWorkflow.run expects.
    assert set(boot.keys()) >= {"run_id", "workflow_def_id", "inputs"}, boot
    run_id = boot["run_id"]
    assert run_id and run_id.startswith("run_"), boot
    assert boot["workflow_def_id"] == "wf_sched_visible", boot
    # tenant inherited from the workflow → stamped onto the run inputs' chain.
    assert boot["inputs"]["chain"] == "fptshop", boot
    # the schedule's stored default_inputs are threaded into the run.
    assert boot["inputs"]["department_scope"] == ["finance"], boot
    assert boot["inputs"]["notify_on"] == ["failed"], boot

    # (b) a real runs row exists, tenant-stamped, with the run.created audit.
    run = store.get_run(run_id)
    assert run is not None, "scheduled firing did not create a runs row"
    assert run["tenant_id"] == "fptshop", run
    assert run["status"] == "running", run

    # (c) it is VISIBLE in list_runs for its tenant (exactly like a manual run).
    items, total = store.list_runs(page=1, page_size=50, tenant_id="fptshop")
    assert any(r["run_id"] == run_id for r in items), (
        f"scheduled run {run_id} not visible in list_runs(tenant=fptshop)")
    # And an admin (tenant_id=None) sees it too.
    items_all, _ = store.list_runs(page=1, page_size=50, tenant_id=None)
    assert any(r["run_id"] == run_id for r in items_all), run_id


def test_create_scheduled_run_does_not_leak_across_tenant():
    """A scheduled run on a long_chau workflow is stamped long_chau — and is NOT
    visible to fptshop (hard tenant isolation; the bootstrap inherits the workflow's
    tenant, it never weakens the boundary)."""
    from services.runtime.workflow import create_scheduled_run
    from services.runtime.store import Store

    store = Store()
    _seed_workflow(store, "wf_sched_lc", "long_chau")

    boot = asyncio.run(create_scheduled_run("wf_sched_lc", {}))
    run_id = boot["run_id"]
    assert boot["inputs"]["chain"] == "long_chau", boot

    run = store.get_run(run_id)
    assert run["tenant_id"] == "long_chau", run

    # fptshop must NOT see a long_chau scheduled run.
    items_fpt, _ = store.list_runs(page=1, page_size=50, tenant_id="fptshop")
    assert not any(r["run_id"] == run_id for r in items_fpt), (
        "long_chau scheduled run leaked into fptshop list_runs")
    # long_chau sees its own.
    items_lc, _ = store.list_runs(page=1, page_size=50, tenant_id="long_chau")
    assert any(r["run_id"] == run_id for r in items_lc), run_id


def test_create_scheduled_run_legacy_workflow_has_empty_tenant():
    """A legacy workflow with NULL tenant yields a chain='' run — visible to all,
    the same legacy semantics list_runs/_run_visible_to already apply (no crash)."""
    from services.runtime.workflow import create_scheduled_run
    from services.runtime.store import Store

    store = Store()
    # Legacy row: NULL tenant_id (seeded via the idempotent helper with None).
    _seed_workflow(store, "wf_sched_legacy", None)
    boot = asyncio.run(create_scheduled_run("wf_sched_legacy", {}))
    assert boot["inputs"]["chain"] == "", boot
    run = store.get_run(boot["run_id"])
    # legacy runs store '' (visible to all) — never crashes on a missing tenant.
    assert (run["tenant_id"] or "") == "", run


# ═══════════════════════════════════════════════════════════════════════════
# PART B — REAL ScheduledRunWorkflow on a time-skipping WorkflowEnvironment:
# it mints the run AND starts RunWorkflow with the correct 3-arg arity (no
# "got multiple/too few positional args" arity error).
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_scheduled_bootstrap_dispatches_runworkflow_with_correct_arity():
    from temporalio import activity
    from temporalio.worker import Worker
    from services.runtime.workflow import (
        RunWorkflow, ScheduledRunWorkflow, create_scheduled_run,
    )
    from services.runtime.store import Store

    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present
        pytest.skip(f"temporalio testing unavailable: {exc}")

    store = Store()
    _seed_workflow(store, "wf_sched_e2e", "fptshop")

    captured: dict = {"runworkflow_args": None, "statuses": []}

    # RunWorkflow loads its def via this activity — return a trivial 1-step def so
    # the child RunWorkflow runs to completion (proving the dispatch arity is valid).
    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        # Record the def id RunWorkflow was started with (arg #2 of run()).
        captured["load_def_id"] = workflow_def_id
        return {
            "id": workflow_def_id,
            "steps": [{"id": "noop_step", "type": "noop"}],
        }

    @activity.defn(name="set_run_status")
    async def _srs(run_id: str, status: str, outputs=None, error=None) -> dict:
        # run_id here is arg #1 RunWorkflow.run received — capture it to prove the
        # bootstrap threaded the freshly-minted run_id as the FIRST positional arg.
        captured["statuses"].append(status)
        captured["run_id_seen_by_runworkflow"] = run_id
        if error is not None:
            captured["error"] = error
        return {"run_id": run_id, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        async with Worker(
            env.client, task_queue="agentos-default",
            workflows=[RunWorkflow, ScheduledRunWorkflow],
            activities=[create_scheduled_run, _load, _srs],
        ):
            # Start the BOOTSTRAP exactly as the Temporal Schedule action does:
            # args=[workflow_def_id, default_inputs] (NOT a single payload dict).
            boot_result = await env.client.execute_workflow(
                ScheduledRunWorkflow.run,
                args=["wf_sched_e2e", {"department_scope": ["tax"]}],
                id="sched-run-wf_sched_e2e",
                task_queue="agentos-default",
            )
            run_id = boot_result["run_id"]
            # The detached child RunWorkflow runs independently keyed by run_id.
            # Wait for it to finish so we can assert it dispatched with valid arity.
            child = env.client.get_workflow_handle(run_id)
            child_out = await child.result()

    # (1) the bootstrap created a VISIBLE, tenant-stamped run.
    assert run_id and run_id.startswith("run_"), boot_result
    run = store.get_run(run_id)
    assert run is not None and run["tenant_id"] == "fptshop", run
    items, _ = store.list_runs(page=1, page_size=50, tenant_id="fptshop")
    assert any(r["run_id"] == run_id for r in items), run_id

    # (2) RunWorkflow ran with the CORRECT 3-arg arity — it loaded the def and set
    # status SUCCEEDED (no arity error: a malformed start would have failed the
    # workflow before any activity, and run_id/def_id would never have surfaced).
    assert captured["load_def_id"] == "wf_sched_e2e", captured
    assert captured["run_id_seen_by_runworkflow"] == run_id, captured
    assert "succeeded" in captured["statuses"], captured
    assert "failed" not in captured["statuses"], captured.get("error")
    # the noop step short-circuited (skipped) — child completed cleanly.
    assert child_out["noop_step"] == {"skipped": True}, child_out


# ═══════════════════════════════════════════════════════════════════════════
# PART C — the MANUAL path workflow-start arity is unchanged (regression pin).
# ═══════════════════════════════════════════════════════════════════════════
# ═══════════════════════════════════════════════════════════════════════════
# PART D — relative-date-inputs (RD-2): a scheduled firing resolves a relative
# descriptor in default_inputs against the schedule's timezone into a concrete
# formatted date string (literal inputs pass through unchanged).
# ═══════════════════════════════════════════════════════════════════════════
def _seed_schedule(store, wf_id: str, tz: str, default_inputs: dict) -> None:
    """Seed an enabled schedule row so create_scheduled_run can read its timezone."""
    import json
    with store._conn() as c:
        store._exec(c, "DELETE FROM workflow_schedules WHERE workflow_id=?", (wf_id,))
        store._exec(
            c,
            "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, timezone, "
            "enabled, default_inputs, temporal_schedule_id, created_by, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'frt')",
            (f"sched_{wf_id}", wf_id, "0 7 * * *", tz, True,
             json.dumps(default_inputs), f"agentos-sched_{wf_id}", "seed"),
        )


def test_create_scheduled_run_resolves_relative_date_descriptor():
    import re
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from services.runtime.workflow import create_scheduled_run
    from services.runtime.store import Store
    from services.runtime.relative_date import resolve_relative, render_date

    store = Store()
    _seed_workflow(store, "wf_sched_reldate", "fptshop")
    default_inputs = {
        "from_Date": {"relative": "D-1", "format": "dd/MM/yyyy"},
        "to_Date": {"relative": "D-1", "format": "dd/MM/yyyy"},
        "region": "HCM",  # literal — must pass through untouched
    }
    _seed_schedule(store, "wf_sched_reldate", "Asia/Ho_Chi_Minh", default_inputs)

    boot = asyncio.run(create_scheduled_run("wf_sched_reldate", default_inputs))
    inputs = boot["inputs"]

    # Descriptors were resolved to concrete dd/MM/yyyy strings (NOT the raw token).
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", inputs["from_Date"]), inputs
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", inputs["to_Date"]), inputs
    assert not isinstance(inputs["from_Date"], dict), inputs
    # And they equal D-1 computed against ICT today (guard the midnight race by
    # computing the expected value with the same resolver + tz).
    now_ict = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    expected = render_date(resolve_relative("D-1", now_ict), "dd/MM/yyyy")
    assert inputs["from_Date"] == expected, (inputs["from_Date"], expected)
    # Literal input untouched; tenant chain still stamped.
    assert inputs["region"] == "HCM", inputs
    assert inputs["chain"] == "fptshop", inputs


def test_create_scheduled_run_literal_dates_unchanged():
    """A legacy schedule holding LITERAL dates (no descriptor) is unaffected."""
    from services.runtime.workflow import create_scheduled_run
    from services.runtime.store import Store

    store = Store()
    _seed_workflow(store, "wf_sched_literal", "fptshop")
    default_inputs = {"from_Date": "01/06/2026", "to_Date": "30/06/2026"}
    _seed_schedule(store, "wf_sched_literal", "Asia/Ho_Chi_Minh", default_inputs)

    boot = asyncio.run(create_scheduled_run("wf_sched_literal", default_inputs))
    assert boot["inputs"]["from_Date"] == "01/06/2026", boot
    assert boot["inputs"]["to_Date"] == "30/06/2026", boot


def test_manual_start_run_arity_unchanged():
    """The manual path (routes_runs.start_run) starts ``RunWorkflow`` with the
    3-arg arity ``args=[run_id, workflow_id, workflow_inputs]``. Pin the literal so
    a future edit that regresses the manual arity (the bug class this MR fixes for
    the scheduled path) is caught here too."""
    import inspect
    from services.api import _run_start_flow, routes_runs

    # spec run-rerun D-4: the route delegates its body to ``_run_start_flow.start_run_flow``.
    src = inspect.getsource(routes_runs.start_run) + inspect.getsource(
        _run_start_flow.start_run_flow)
    # The manual dispatch still passes the 3 positional args in one start_workflow.
    assert 'args=[run_id, req.workflow_id, workflow_inputs]' in src, (
        "manual start_run RunWorkflow dispatch arity changed unexpectedly")
    # And RunWorkflow.run still declares exactly that 3-arg signature.
    from services.runtime.workflow import RunWorkflow
    params = list(inspect.signature(RunWorkflow.run).parameters)
    assert params == ["self", "run_id", "workflow_def_id", "inputs"], params
