"""MR-Q / G-1 — runtime-proof harness fixtures.

The board's biggest honest coverage gap was: "the orchestration verdicts are
static, code-grounded; there is NO end-to-end proof on a real ``temporalio``
``WorkflowEnvironment``." This package closes that gap — every proof here drives
the ACTUAL ``RunWorkflow`` / ``ScheduledRunWorkflow`` body (and, where the fix
lives in an activity, the REAL activity body) on a live time-skipping Temporal
test server, then asserts the **source-of-truth ROW outcome** in a real
``Store`` (a real ``PgStore`` on an isolated cloned cluster-PG DB — Stage 3
PG-only sweep; SQLite removed) — not an
in-memory dict.

Two fixtures + one helper, shared by every ``test_proof_*.py``:

  * ``temporal_env`` — a real ``WorkflowEnvironment.start_time_skipping()``.

      **Never-silently-pass guard (the whole point of G-1).** Under
      ``AGENTOPS_PROOF_REQUIRE_TEMPORAL=1`` a binary-unavailable error becomes a
      HARD FAIL (``pytest.fail``), so a CI lane that sets the flag can NEVER go
      green by skipping the real engine. With the flag UNSET (offline dev) the
      same error degrades to an honest ``pytest.skip`` so a laptop without the
      downloaded test-server binary is not blocked.

  * ``proof_store`` — a real ``PgStore`` on an isolated per-test cloned cluster-PG
    DB (parent-conftest ``pg_store``), AND it points ``AGENTOPS_DB_URL`` at that
    DB's DSN for the duration of the
    test so an activity that constructs ``Store()`` with NO args (the production
    pattern — ``governance_decide`` / ``create_scheduled_run`` / ``set_run_status``)
    reads/writes the SAME database the assertions read. Without this the activity
    would build a separate ``Store()`` and the proof would assert against an empty
    DB.

  * ``run_proof_worker`` — an async context-manager helper that stands up a real
    ``temporalio.worker.Worker`` against ``env.client`` for given workflows +
    activities (a thin wrapper so each proof does not re-implement the boilerplate).

All proofs are marked ``@pytest.mark.integration`` (the established lane for
real-engine tests, registered in pyproject.toml) so they RUN in this environment
(the binary is available) but stay out of the DB-free fast subset.
"""
from __future__ import annotations

import contextlib
import os

import pytest
import pytest_asyncio


def _require_real_temporal() -> bool:
    """``AGENTOPS_PROOF_REQUIRE_TEMPORAL=1`` (CI proof lane) → a missing test
    server is a HARD FAIL, never a silent skip. Anything else (unset / 0) keeps
    the honest offline-dev skip."""
    return os.environ.get("AGENTOPS_PROOF_REQUIRE_TEMPORAL", "").strip() in (
        "1", "true", "True", "yes")


def _unavailable(reason: str) -> None:
    """Skip (offline dev) OR hard-fail (proof lane) on a missing real engine.

    Under the flag this is a ``pytest.fail`` — so the CI proof lane can never
    pass by skipping the real WorkflowEnvironment (G-1's core invariant: zero
    silent skips when the engine is required)."""
    if _require_real_temporal():
        pytest.fail(
            f"AGENTOPS_PROOF_REQUIRE_TEMPORAL=1 but the real Temporal engine is "
            f"unavailable: {reason}. The proof lane MUST run on the real engine — "
            f"refusing to silently skip.")
    pytest.skip(f"real Temporal engine unavailable (offline dev): {reason}")


@pytest_asyncio.fixture
async def temporal_env():
    """A real time-skipping ``WorkflowEnvironment`` (downloads/runs the Temporal
    test server). Honest-skip offline; HARD-FAIL when the proof lane requires it."""
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present in CI
        _unavailable(f"temporalio.testing import failed: {exc}")
    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # offline / binary truly unavailable
        _unavailable(f"start_time_skipping() failed: {exc}")
    try:
        yield env
    finally:
        await env.shutdown()


def seed_workflow(store, wf_id: str, *, tenant_id: str = "fptshop",
                  name: str = "proof-workflow") -> None:
    """Seed a runnable, tenant-owned ``workflows`` row so the ``runs.workflow_id``
    FK (→ ``workflows.id``, ``ON DELETE RESTRICT`` — ENFORCED on real PG) is
    satisfied before a proof mints a run, and so activities that read the owning
    workflow (tenant / definition) resolve.

    The former SQLite ``TestStore`` did not enforce this FK, so the proofs minted
    runs with no parent ``workflows`` row; on real Postgres the parent must exist
    first. ``definition_json`` is JSONB → bound via ``store._json`` (a psycopg
    ``Json`` adapter), NOT a ``json.dumps`` string (which a text param cannot cast
    into jsonb). Idempotent: ``ON CONFLICT (id) DO NOTHING`` (``workflows.id`` PK)."""
    definition = {"id": wf_id, "name": name, "version": "1.0.0", "inputs": [],
                  "steps": [{"id": "noop1", "type": "noop", "depends_on": []}]}
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, version, definition_json, status, "
            "tenant_id) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING",
            (wf_id, name, "1.0.0", store._json(definition), "active", tenant_id),
        )


def seed_agents(store, agent_ids, *, archetype: str = "transform") -> None:
    """Seed minimal ``agents`` rows so the ``agent_invocations.agent_id`` FK
    (→ ``agents.agent_id``, ``ON DELETE RESTRICT`` — ENFORCED on real PG) is
    satisfied when a proof's ``run_agent_spec`` / ``AgentRuntime`` persists an
    invocation row for an ``ai_generated`` step. The former SQLite ``TestStore``
    did not enforce the FK, so the proofs ran specs whose agent ids were never in
    ``agents``. ``status`` is bound to the CHECK-valid ``active``; idempotent via
    ``ON CONFLICT (agent_id) DO NOTHING``."""
    with store._conn() as c:
        for aid in agent_ids:
            store._exec(
                c,
                "INSERT INTO agents (agent_id, display_name, archetype, status) "
                "VALUES (?, ?, ?, ?) ON CONFLICT (agent_id) DO NOTHING",
                (aid, aid, archetype, "active"),
            )


@pytest.fixture
def proof_store(pg_store, monkeypatch):
    """A real ``PgStore`` on an isolated cloned cluster-PG DB whose DSN is ALSO set
    as ``AGENTOPS_DB_URL`` so a no-arg ``Store()`` inside a production activity body
    (``governance_decide`` / ``create_scheduled_run`` / ``set_run_status``) resolves
    to the SAME database the assertions read.

    PG-only sweep (Stage 3): replaces the former file-backed SQLite ``TestStore``.
    ``pg_store`` is the parent-conftest fixture — a per-test ``CREATE DATABASE …
    TEMPLATE`` clone on the real migrated schema, dropped on teardown — so each
    proof gets its own throwaway PG DB. Requesting ``pg_store`` here also makes the
    autouse per-test flip-isolation clone a no-op (it skips when ``pg_store`` is in
    the fixture set), so there is exactly ONE DB per proof and the proofs run on
    real Postgres (not SQLite)."""
    monkeypatch.setenv("AGENTOPS_DB_URL", pg_store.dsn)
    return pg_store


@contextlib.asynccontextmanager
async def run_proof_worker(env, *, task_queue, workflows, activities,
                           max_concurrent_activities=None):
    """Stand up a real ``Worker`` against ``env.client`` for a proof.

    Thin wrapper over ``temporalio.worker.Worker`` so each proof does not
    re-implement the worker boilerplate (the established pattern from
    test_temporal_dag_order_divergence.py / test_fetch_queue_routing.py)."""
    from temporalio.worker import Worker

    kwargs = {}
    if max_concurrent_activities is not None:
        kwargs["max_concurrent_activities"] = max_concurrent_activities
    async with Worker(env.client, task_queue=task_queue, workflows=workflows,
                      activities=activities, **kwargs):
        yield
