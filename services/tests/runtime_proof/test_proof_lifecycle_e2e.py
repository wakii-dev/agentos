"""Harness-hardening D5 (plan: docs/plans/harness-hardening-2026-06-19.html) — the
REAL create → run → succeeded lifecycle proof, with NO seed shortcut.

Why this exists (the harness gap it closes)
--------------------------------------------
Every other runtime_proof SEEDS the ``workflows`` row (``seed_workflow`` → a raw
``INSERT``) before minting a run, so none of them exercise the actual product
create → run user flow. The deployed system shipped GREEN tests while a user who
CREATED a workflow could not RUN it ("tests green but rollout unusable"). This
proof is the one that FAILS if that happens again:

  1. Create the workflow the way the PRODUCT does — the SAME API handlers a user/UI
     hits: ``routes_workflows.create_workflow`` (POST /workflows → INSERT … status
     'draft') then ``routes_workflows.publish_workflow`` (→ status 'published' + a
     ``workflow_versions`` row). NO hand-``INSERT`` of the ``workflows`` row.
  2. Run it on a REAL time-skipping ``WorkflowEnvironment`` by driving the REAL
     ``RunWorkflow`` body, where the REAL ``load_workflow_def`` activity reads the
     row the create path just persisted (canonical DB source), the REAL
     ``run_skill_spec`` activity runs the interpreter, and the REAL
     ``set_run_status`` activity writes the terminal row.
  3. ASSERT the run reaches ``status='succeeded'`` in the real ``Store`` AND carries
     a real output (the interpreter's transformed rows) — not empty, not a
     ``{_cached}`` idempotency sentinel.

The NEGATIVE companion proves D1 (no 3592× retry storm): driving ``RunWorkflow``
against a workflow_def_id that was NEVER created fails FAST and NON-RETRYABLY
(``ApplicationError`` type ``WorkflowDefNotFound``, ``non_retryable=True``) — a
counting wrapper asserts the load activity ran EXACTLY ONCE.

Harness fidelity: real ``PgStore`` on an isolated cloned PG DB (``proof_store``,
which also points ``AGENTOS_DB_URL`` at that DB so the no-arg ``Store()`` inside
each activity reads/writes the SAME database the create path + assertions use).
``temporal_env`` HARD-FAILS under ``AGENTOS_PROOF_REQUIRE_TEMPORAL=1`` if the real
engine is unavailable (never a silent skip). No commit/push; no sqlite.
"""
from __future__ import annotations

import pytest

from services.tests._inline_rows import inline_rows

from services.tests._workflow_owner_support import give_workflow_an_owner

from .conftest import run_proof_worker, seed_workers

pytestmark = pytest.mark.integration

_TENANT = "fptshop"


def _principal(tenant_id: str = _TENANT):
    """A human principal scoped to ``tenant_id`` — the create/publish routes read the
    tenant ONLY from the verified identity's chain claim (``tenant_of``)."""
    from services.api.auth import Principal
    return Principal(
        username="lifecycle.tester", email="lifecycle@local", name="Lifecycle Tester",
        roles=["platform.admin"], groups=["platform.admin"], tenant_id=tenant_id)


def _transform_skill_spec(skill_id: str) -> dict:
    """A minimal VALID ``ai_generated`` worker spec: a pure, deterministic transform
    that derives a boolean ``flag`` from the input table (no LLM, no network) — so
    the interpreter yields a real, re-readable output table (mirrors the established
    ai_generated proof)."""
    return {
        "skill_id": skill_id,
        "name": f"Worker {skill_id}",
        "version": 1,
        "skill_type": "transform",
        "inputs": [{"name": "rows", "type": "table", "source": "const"}],
        "outputs": [{"name": "clean", "type": "table"}],
        "operations": [{
            "id": "op_0", "kind": "transform", "input_ref": "rows",
            "params": {"rules": [
                {"type": "derive", "field": "flag", "value": "expr: amount > 100"},
            ]},
        }],
    }


def _minimal_runnable_definition() -> dict:
    """A minimal-but-valid runnable workflow definition: ONE ``ai_generated`` step
    that reads the run's seed table and produces a real output table."""
    return {
        "name": "Proof Lifecycle WF",
        "version": "1.0.0",
        "inputs": [],
        "steps": [{
            "id": "n1", "type": "ai_generated", "depends_on": [],
            "inputs": {"rows": "${seed_rows}"},
            "config": {"skill_spec": _transform_skill_spec("worker_n1")},
        }],
    }


def _find_application_error(exc: BaseException, type_name: str):
    """Walk the Temporal ``.cause`` chain to find an ``ApplicationError`` whose
    ``.type`` == ``type_name`` (defensive against cycles / missing links — the same
    walk ``workflow._describe_failure`` uses)."""
    from temporalio.exceptions import ApplicationError
    seen: set[int] = set()
    cur: BaseException | None = exc
    for _ in range(16):
        if cur is None or id(cur) in seen:
            break
        seen.add(id(cur))
        if isinstance(cur, ApplicationError) and getattr(cur, "type", None) == type_name:
            return cur
        cur = getattr(cur, "cause", None)
    return None


@pytest.mark.asyncio
async def test_proof_create_then_run_reaches_succeeded_with_output(
        temporal_env, proof_store, monkeypatch):
    """A workflow CREATED via the real product route runs to SUCCESS on the real
    engine with a real output — the test that FAILS if a user can't run what they
    created (NO ``workflows`` seed; the REAL ``load_workflow_def`` reads the row the
    create path persisted)."""
    from temporalio import activity  # noqa: F401 — parity import w/ sibling proofs
    from services.api import routes_workflows as rw
    from services.api.routes_workflows import (
        WorkflowCreateBody, create_workflow, publish_workflow,
    )
    from services.runtime.workflow import (
        RunWorkflow, load_workflow_def, run_skill_spec, set_run_status,
    )

    # The create/publish routes read the app store via ``_get_store``; point it at the
    # SAME isolated PG clone the activities + assertions use (proof_store rebinds
    # AGENTOS_DB_URL to this DB, so the no-arg Store() inside load_workflow_def reads
    # the row we create here).
    monkeypatch.setattr(rw, "_get_store", lambda: proof_store)
    p = _principal()

    # ── CREATE the workflow the way the product does (NO raw INSERT / seed) ──────
    created = await create_workflow(
        WorkflowCreateBody(
            name="Proof Lifecycle WF", domain="finance",
            definition=_minimal_runnable_definition()),
        p)
    wf_id = created["id"]
    assert created["status"] == "draft", created
    # O-7 (spec v3-teach-byot, handoff v3-teach-byot-byot-done.md IR-3): publish now
    # refuses a process with no owning digital employee; the product assigns it at
    # activation (POST /teach/{sid}/activate — required worker_id). This probe is
    # about create→publish→run, so it stands in for that writer; the refusal path
    # itself is pinned in test_workflow_lifecycle_api.py.
    give_workflow_an_owner(proof_store, wf_id)
    published = await publish_workflow(wf_id, p)
    # Contract: openapi WorkflowPublished.status enum == ["published"]
    # (routes_workflows.publish_workflow writes status='published').
    assert published["status"] == "published", published

    # Prove the workflow row was persisted by the REAL create+publish path (published,
    # with the runnable definition) — not a hand-seeded row.
    with proof_store._conn() as c:
        wrow = dict(proof_store._fetchone(
            c, "SELECT status, definition_json FROM workflows WHERE id=?", (wf_id,)))
    assert wrow["status"] == "published", wrow
    defn = wrow["definition_json"]
    if isinstance(defn, str):
        import json as _json
        defn = _json.loads(defn)
    assert defn.get("steps"), f"create path persisted no steps: {wrow}"

    # FK parent for worker_invocations (workers.worker_id, ON DELETE RESTRICT — enforced
    # on real PG). Seeding WORKERS is permitted; only the WORKFLOWS row must be real.
    seed_workers(proof_store, ["worker_n1"])

    # Mint the run the manual path's way (store.create_run — the SAME mint used by
    # routes_runs.start_run / create_scheduled_run; NOT a workflows seed). The
    # runs.workflow_id FK resolves to the workflow we just created.
    seed_rows = [{"amount": 50}, {"amount": 150}, {"amount": 250}]
    run_id = proof_store.create_run(
        workflow_id=wf_id, workflow_version="1.0.0",
        inputs={"chain": _TENANT, "seed_rows": seed_rows},
        workspace="/tmp/proof-lifecycle", initiator="lifecycle.tester")

    # ── RUN it on the REAL engine with ALL-REAL activities ──────────────────────
    # load_workflow_def READS the row the create path persisted; run_skill_spec runs
    # the interpreter; set_run_status writes the terminal runs row.
    async with run_proof_worker(
        temporal_env, task_queue="tq-lifecycle",
        workflows=[RunWorkflow],
        activities=[load_workflow_def, run_skill_spec, set_run_status],
    ):
        result = await temporal_env.client.execute_workflow(
            RunWorkflow.run,
            args=[run_id, wf_id, {"chain": _TENANT, "seed_rows": seed_rows}],
            id=run_id, task_queue="tq-lifecycle",
        )

    # (a) The run reached SUCCESS in the SoT (a real runs row, not an in-memory dict).
    row = proof_store.get_run(run_id)
    assert row is not None and row["status"] == "succeeded", row

    # (b) A REAL output flowed through — not empty, not a {_cached} sentinel.
    assert "n1" in result, result
    assert result["n1"].get("clean"), "created workflow produced no output rows"
    flags = {r["amount"]: r["flag"] for r in inline_rows(result["n1"]["clean"])}
    assert flags == {50: False, 150: True, 250: True}, flags

    # (c) The SoT persisted that real output (outputs_json → 'outputs'); not a sentinel.
    persisted = row.get("outputs") or {}
    assert persisted, f"run succeeded but persisted no outputs: {row}"
    assert "_cached" not in persisted, f"persisted a cache sentinel, not a real result: {persisted}"
    assert persisted.get("n1", {}).get("clean"), f"persisted output missing the step result: {persisted}"


@pytest.mark.asyncio
async def test_proof_run_uncreated_workflow_fails_fast_non_retryable(
        temporal_env, proof_store):
    """NEGATIVE companion (D1): running a workflow_def_id that was NEVER created fails
    FAST and NON-RETRYABLY — ``load_workflow_def`` raises ``ApplicationError`` type
    ``WorkflowDefNotFound`` (``non_retryable=True``) and is attempted EXACTLY ONCE
    (no 3592× storm). Proves the missing-def retry-storm class can never silently
    pass the harness again."""
    from temporalio import activity
    from temporalio.client import WorkflowFailureError
    from services.runtime.workflow import RunWorkflow, load_workflow_def, set_run_status

    missing_def = "wf_never_created_d5_negative_zzz"
    run_id = "run_d5_negative_fabricated"  # no runs row — set_run_status no-ops on a
    #                                        missing row (guarded UPDATE → 0 rows).

    # Count the REAL load attempts WITHOUT re-implementing the not-found logic: a thin
    # wrapper (named load_workflow_def) increments a counter, then delegates to the
    # REAL activity body (reads the empty proof DB → raises WorkflowDefNotFound).
    load_calls = {"n": 0}

    @activity.defn(name="load_workflow_def")
    async def _counting_load(workflow_def_id: str) -> dict:
        load_calls["n"] += 1
        return await load_workflow_def(workflow_def_id)

    with pytest.raises(WorkflowFailureError) as ei:
        async with run_proof_worker(
            temporal_env, task_queue="tq-d5neg",
            workflows=[RunWorkflow],
            activities=[_counting_load, set_run_status],
        ):
            await temporal_env.client.execute_workflow(
                RunWorkflow.run,
                args=[run_id, missing_def, {"chain": _TENANT}],
                id=run_id, task_queue="tq-d5neg",
            )

    # FAIL-FAST: exactly ONE load attempt — the non_retryable flag prevented the storm.
    assert load_calls["n"] == 1, (
        f"expected 1 load attempt (non-retryable), got {load_calls['n']} — retry storm!")

    # The failure carries the typed, non-retryable WorkflowDefNotFound (D1).
    app_err = _find_application_error(ei.value, "WorkflowDefNotFound")
    assert app_err is not None, f"no WorkflowDefNotFound in cause chain: {ei.value!r}"
    assert app_err.non_retryable is True, f"WorkflowDefNotFound must be non-retryable: {app_err!r}"

    # No phantom runs row was created for the uncreated workflow.
    with proof_store._conn() as c:
        n = dict(proof_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM runs WHERE run_id=?", (run_id,)))["n"]
    assert n == 0, f"a run row was created for an uncreated workflow: {n}"
