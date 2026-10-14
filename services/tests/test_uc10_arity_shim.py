"""UC10-succeed hardening — Stage 1 (R1): the RunWorkflow ARITY-SHIM + reaper proof.

Root cause this guards
----------------------
The OLD ``activate_flow`` Temporal Schedule started ``RunWorkflow`` with
``args=[payload]`` (ONE dict) against the real 3-arg
``RunWorkflow.run(self, run_id, workflow_def_id, inputs)``. Python raised
``TypeError: RunWorkflow.run() missing 2 required positional arguments`` BEFORE the
body — a WORKFLOW-*TASK* failure, and workflow tasks have NO max-attempts, so
Temporal retried it FOREVER (live: 20 stuck ``Running`` orphans churning the worker).

The fix (R1 / D2): sentinel defaults on the 2nd/3rd params so a legacy 1-arg firing
binds WITHOUT a TypeError and reaches the body, where the guard raises a
NON-RETRYABLE ``ApplicationError`` (type ``LegacyScheduleArity``). An ApplicationError
from ``@workflow.run`` is a FailureError → it fails the WORKFLOW EXECUTION terminally
(not the retried-forever task). A VALID 3-arg call is unaffected (no false-positive,
no new workflow command → byte-identical replay).

Tiers
-----
* PURE — ``_is_legacy_arity`` truth table. No Temporal, no PG. Always runs (the
  guaranteed forcing function even if the test-server binary is offline).
* REAL — the actual ``RunWorkflow`` on a time-skipping ``WorkflowEnvironment``
  (in-memory test server; NO external Temporal, NO PG): a legacy ``args=[{...}]``
  start fails with a non-retryable ``LegacyScheduleArity``; a valid 3-arg start
  enters the body and succeeds (proving the guard doesn't false-positive). Skips
  honestly if the test-server binary is unavailable (mirrors test_scheduled_run_dispatch).
* REAPER (D3) — ``_reap_orphan_schedule`` deletes the deterministic ``sched_<id>``
  for a firing whose workflow no longer maps to a live schedule. Mock Temporal
  client (the existing ``create_scheduled_run`` reaper path already fully covers the
  self-heal on real PG in tests/runtime_proof/test_proof_orphan_schedule.py — this
  is the focused, PG-free regression pin).

API verified via Context7 (/temporalio/sdk-python, 1.x):
  * ``temporalio.testing.WorkflowEnvironment.start_time_skipping``
  * raising ``temporalio.exceptions.ApplicationError(non_retryable=True)`` from
    ``@workflow.run`` fails the execution (surfaced client-side as
    ``temporalio.client.WorkflowFailureError`` with ``.cause`` an ``ApplicationError``).
No commit/push; no sqlite.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from services.runtime.workflow import (
    _ARITY_SENTINEL,
    _is_legacy_arity,
    _reap_orphan_schedule,
)


# ═══════════════════════════════════════════════════════════════════════════
# PURE — _is_legacy_arity truth table (no Temporal / no PG; the always-on pin)
# ═══════════════════════════════════════════════════════════════════════════
def test_is_legacy_arity_valid_three_arg_is_false():
    """A VALID 3-arg call (run_id:str, def_id set, inputs set) is NOT legacy — the
    guard must let it through so the body runs (no false-positive)."""
    assert _is_legacy_arity("run_abc123", "wf_def", {"chain": "fptshop"}) is False
    # empty inputs dict is still a real value (not the sentinel) → valid.
    assert _is_legacy_arity("run_abc123", "wf_def", {}) is False


def test_is_legacy_arity_legacy_single_dict_is_true():
    """The legacy ``args=[{...}]`` firing: run_id := the dict, def_id+inputs missing →
    sentinel. Caught via the sentinel checks (and via the non-str run_id check)."""
    legacy_payload = {"workflow_id": "wf_x", "department_scope": ["finance"]}
    # exactly how the binding looks at runtime: payload[0] → run_id, rest defaulted.
    assert _is_legacy_arity(legacy_payload, _ARITY_SENTINEL, _ARITY_SENTINEL) is True


def test_is_legacy_arity_non_str_run_id_is_true():
    """Defence-in-depth: any non-str run_id is malformed even if 3 args arrive."""
    assert _is_legacy_arity({"a": 1}, "wf_def", {}) is True
    assert _is_legacy_arity(None, "wf_def", {}) is True


def test_is_legacy_arity_missing_only_inputs_is_true():
    """A 2-arg firing (inputs missing → sentinel) is also malformed/legacy."""
    assert _is_legacy_arity("run_abc123", "wf_def", _ARITY_SENTINEL) is True


# ═══════════════════════════════════════════════════════════════════════════
# REAL — the actual RunWorkflow on a time-skipping WorkflowEnvironment
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_legacy_single_dict_start_fails_terminally_non_retryable():
    """Start ``RunWorkflow`` with the LEGACY ``args=[{...one dict...}]`` shape. The
    arity shim must FAIL the workflow TERMINALLY with a non-retryable
    ``LegacyScheduleArity`` ApplicationError — NOT hang on an infinitely-retried
    workflow-task TypeError, and NOT crash the worker."""
    from temporalio.client import WorkflowFailureError
    from temporalio.exceptions import ApplicationError
    from temporalio.worker import Worker

    from services.runtime.workflow import RunWorkflow

    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present in CI
        pytest.skip(f"temporalio testing unavailable: {exc}")

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    legacy_payload = {"workflow_id": "wf_legacy", "department_scope": ["finance"]}
    async with env:
        # NO activities registered on purpose: a legacy firing must fail in the guard
        # BEFORE any activity is reached (load_workflow_def is never dispatched).
        async with Worker(env.client, task_queue="uc10-arity",
                          workflows=[RunWorkflow]):
            with pytest.raises(WorkflowFailureError) as ei:
                await env.client.execute_workflow(
                    RunWorkflow.run,
                    args=[legacy_payload],  # ONE dict — the legacy orphan shape.
                    id="uc10-legacy-orphan-1", task_queue="uc10-arity",
                )

    cause = ei.value.cause
    assert isinstance(cause, ApplicationError), f"unexpected cause: {cause!r}"
    assert cause.type == "LegacyScheduleArity", cause.type
    assert cause.non_retryable is True, (
        "the legacy firing must fail ONCE (non-retryable) — not retry forever")


@pytest.mark.asyncio
async def test_valid_three_arg_start_enters_body_no_false_positive():
    """A VALID 3-arg start must pass the guard and ENTER the body — proving the shim
    does not false-positive. With stubbed activities the noop run completes
    SUCCEEDED (it reached load_workflow_def + set_run_status), and the failure is
    NOT ``LegacyScheduleArity``."""
    from temporalio import activity
    from temporalio.worker import Worker

    from services.runtime.workflow import RunWorkflow

    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present in CI
        pytest.skip(f"temporalio testing unavailable: {exc}")

    captured: dict = {"statuses": [], "load_def_id": None}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        captured["load_def_id"] = workflow_def_id  # proves we entered the body.
        return {"id": workflow_def_id, "steps": [{"id": "noop1", "type": "noop"}]}

    @activity.defn(name="set_run_status")
    async def _srs(run_id, status, outputs=None, error=None) -> dict:
        captured["statuses"].append(status)
        return {"run_id": run_id, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        async with Worker(env.client, task_queue="uc10-arity-ok",
                          workflows=[RunWorkflow], activities=[_load, _srs]):
            out = await env.client.execute_workflow(
                RunWorkflow.run,
                args=["run_valid_1", "wf_valid", {"chain": "fptshop"}],
                id="uc10-valid-3arg-1", task_queue="uc10-arity-ok",
            )

    # Entered the body: loaded the def with the SECOND positional arg (def id) and
    # set a terminal status — i.e. the guard evaluated False (no false-positive).
    assert captured["load_def_id"] == "wf_valid", captured
    assert "succeeded" in captured["statuses"], captured
    assert "failed" not in captured["statuses"], captured
    assert out == {} or isinstance(out, dict), out


# ═══════════════════════════════════════════════════════════════════════════
# REAPER (D3) — _reap_orphan_schedule deletes the deterministic sched_<id>
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_reaper_deletes_deterministic_schedule_for_dead_workflow(monkeypatch):
    """D3 self-heal pin: when a firing's schedule no longer maps to a live workflow,
    ``_reap_orphan_schedule`` deletes ``sched_<workflow_id>`` by its deterministic id
    (idempotent ``ScheduleHandle.delete()``), so the orphan never fires again. PG-free
    (the reaper only touches Temporal — mocked here). The full create_scheduled_run →
    reap → non-retryable WorkflowNotFound self-heal is covered on real PG in
    tests/runtime_proof/test_proof_orphan_schedule.py."""
    # get_temporal_host reads this env (config SoT) → the reaper connects (not a no-op).
    monkeypatch.setenv("AGENTOPS_TEMPORAL_HOST", "localhost:7233")

    handle = MagicMock()
    handle.delete = AsyncMock()
    client = MagicMock()
    client.get_schedule_handle = MagicMock(return_value=handle)
    monkeypatch.setattr(
        "temporalio.client.Client.connect", AsyncMock(return_value=client))

    await _reap_orphan_schedule("wf_dead_42")

    client.get_schedule_handle.assert_called_once_with("sched_wf_dead_42")
    handle.delete.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_reaper_is_noop_when_temporal_unconfigured(monkeypatch):
    """When Temporal is unconfigured (no host), the reaper is a safe no-op — it must
    not raise and must not attempt a connection."""
    monkeypatch.delenv("AGENTOPS_TEMPORAL_HOST", raising=False)
    connect = AsyncMock()
    monkeypatch.setattr("temporalio.client.Client.connect", connect)

    await _reap_orphan_schedule("wf_whatever")  # must not raise.

    connect.assert_not_awaited()
