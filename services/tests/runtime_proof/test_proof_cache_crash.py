"""MR-Q / G-1 — RUNTIME proof: an at-least-once crash AFTER a fetch's output was
persisted returns the REAL persisted output on retry, NOT a ``{_cached:True}``
sentinel (P0-5 / MR-D).

Fix under proof
---------------
Temporal activities run AT-LEAST-ONCE: the side-effects of attempt 1 can commit
(the ``worker_invocations`` row is written ``succeeded`` with the fetch output)
and then the activity can still CRASH before its result is acked → Temporal
retries. The OLD cache returned a ``{_cached:True}`` sentinel on the retry —
SILENTLY DROPPING the real fetched data, so a downstream reconciliation operated
on nothing. The fix (``WorkerRuntime._check_cached_invocation``) persists the REAL
output to ``output_json`` and, on a same-invocation_id retry, deserializes and
returns THAT — the actual prior data.

What this proves AT RUNTIME
---------------------------
A real Temporal activity (on a time-skipping ``WorkflowEnvironment``) calls the
REAL ``WorkerRuntime.invoke`` (which persists ``output_json``) and then RAISES —
mimicking the side-effect-committed-but-ack-lost crash. Temporal RETRIES the
activity. On the retry the SAME invocation_id hits ``_check_cached_invocation``,
which returns the REAL persisted fetch payload — asserted from the activity's
final return value (the workflow result) AND the SoT row. Never a sentinel.
"""
from __future__ import annotations

import pytest

from .conftest import run_proof_worker, seed_workers, seed_workflow

pytestmark = pytest.mark.integration


# A real fetch payload the first attempt persists; the retry MUST return THIS,
# not a {_cached:True} sentinel.
_REAL_FETCH_OUTPUT = {"rows": [{"invoice": "A-1", "amount": 1000},
                               {"invoice": "A-2", "amount": 2500}],
                      "source": "live-portal"}


class _FetchHandler:
    """A ClassAdapter handler standing in for a live fetch worker — returns a real
    (non-empty) payload so WorkerRuntime persists it to ``output_json``."""

    async def execute(self, spec, ctx, inputs) -> dict:
        return dict(_REAL_FETCH_OUTPUT)


# A module-level workflow (Temporal forbids @workflow.run on a local class). It
# dispatches the proof's ``fetch_then_crash`` activity under a retry policy so the
# at-least-once retry actually happens.
from datetime import timedelta  # noqa: E402

from temporalio import workflow  # noqa: E402
from temporalio.common import RetryPolicy  # noqa: E402


@workflow.defn(name="CacheCrashProofWorkflow")
class CacheCrashProofWorkflow:
    @workflow.run
    async def run(self) -> dict:
        return await workflow.execute_activity(
            "fetch_then_crash", {},
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=RetryPolicy(
                maximum_attempts=3, initial_interval=timedelta(seconds=1)),
        )


@pytest.mark.asyncio
async def test_proof_cache_crash_returns_real_output_on_retry(
        temporal_env, proof_store):
    """Attempt 1 persists the fetch output then CRASHES; Temporal retries; attempt
    2 returns the REAL persisted output via the MR-D cache (never a sentinel)."""
    from temporalio import activity

    from services.runtime.workers.runtime import WorkerContext, WorkerRuntime
    from services.runtime.workers.registry import Worker, Capability

    seed_workflow(proof_store, "wf-cache")  # runs.workflow_id FK parent (PG-enforced)
    seed_workers(proof_store, ["proof_fetch_worker"])  # worker_invocations FK parent
    run_id = proof_store.create_run(
        workflow_id="wf-cache", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/proof-cache",
        initiator="tester")

    attempts: list[int] = []

    @activity.defn(name="fetch_then_crash")
    async def _fetch_then_crash(payload: dict) -> dict:
        # The Temporal attempt drives the crash-once behaviour; the WorkerRuntime
        # invocation uses a FIXED ctx.attempt so the cache key is STABLE across the
        # crash + retry (the at-least-once same-invocation_id replay this fix
        # targets).
        info_attempt = activity.info().attempt
        attempts.append(info_attempt)

        spec = Worker(
            worker_id="proof_fetch_worker", display_name="An Proof",
            capabilities=[Capability(name="fetch.proof")],
            owner_role="finance.operator", risk_level="normal")
        ctx = WorkerContext(
            run_id=run_id, task_id="fetch_step", attempt=1,
            tenant_id="fptshop", workspace="/tmp/proof-cache")
        rt = WorkerRuntime(store=proof_store)
        result = await rt.invoke(
            spec, ctx,
            {"_adapter_type": "class", "_handler_class": _FetchHandler})

        if info_attempt == 1:
            # Side-effect (output_json) is now COMMITTED; crash before the ack so
            # Temporal retries — the at-least-once hazard.
            raise RuntimeError("simulated at-least-once crash AFTER persist")
        # Attempt 2: WorkerRuntime returned the cache hit — surface it.
        return {"status": result.status, "outputs": result.outputs,
                "invocation_id": result.invocation_id}

    async with run_proof_worker(
        temporal_env, task_queue="tq-cache",
        workflows=[CacheCrashProofWorkflow],
        activities=[_fetch_then_crash],
    ):
        result = await temporal_env.client.execute_workflow(
            CacheCrashProofWorkflow.run, id="run-cache-crash",
            task_queue="tq-cache",
        )

    # The activity genuinely retried (at-least-once): attempt 1 crashed, attempt 2
    # ran.
    assert attempts[:2] == [1, 2], f"expected a real Temporal retry, got {attempts}"

    # THE FIX: attempt 2 returned the REAL persisted fetch payload — not a
    # {_cached:True} sentinel, not empty.
    assert result["status"] == "succeeded", result
    out = result["outputs"]
    assert "_cached" not in out, f"cache returned a sentinel, dropping data: {out}"
    assert out.get("source") == "live-portal", out
    assert out.get("rows") == _REAL_FETCH_OUTPUT["rows"], out

    # The SoT row is succeeded with a real re-readable output_json (the cache
    # source of truth).
    import json
    with proof_store._conn() as c:
        row = proof_store._fetchone(
            c,
            "SELECT status, output_json FROM worker_invocations "
            "WHERE run_id=? AND task_id='fetch_step'",
            (run_id,))
    r = dict(row)
    assert r["status"] == "succeeded", r
    persisted = json.loads(r["output_json"])
    assert persisted["rows"] == _REAL_FETCH_OUTPUT["rows"], persisted
