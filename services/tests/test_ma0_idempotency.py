"""MA-0 contract tests — idempotency, retry, correlation, adapters."""
from __future__ import annotations

import asyncio
import hashlib
import os

import pytest

# PG-only harness: do NOT pop AGENTOS_DB_URL at module scope — that would unset
# the per-test PostgreSQL clone at COLLECTION time and break sibling app imports.
# DB tests take the ``pg_store`` fixture (a real, per-test-isolated PostgreSQL clone)
# rather than ``Store()`` — the conftest's per-test flip clone is overridden back to
# the shared per-worker DB by the autouse env-restore, so only ``pg_store`` is truly
# isolated (the established pattern from test_ma4_governance).


def _seed_worker(store, worker_id, skill_type="action"):
    """Seed the workers FK parent (worker_invocations.worker_id → workers, RESTRICT)."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workers (worker_id, tenant_id) VALUES (?, 'frt') ON CONFLICT (worker_id) DO NOTHING",
            (worker_id,),
        )


def _seed_run(store, run_id, wf_id="wf"):
    """Seed workflows + runs FK parents so worker_invocations.run_id → runs (SET
    NULL) and contributions.run_id → runs are satisfied on real PostgreSQL."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name) VALUES (?, ?) "
            "ON CONFLICT (id) DO NOTHING",
            (wf_id, wf_id),
        )
        store._exec(
            c,
            "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
            "started_at, inputs_json, workspace) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (run_id) DO NOTHING",
            (run_id, wf_id, "1.0", "running", store._now(), store._json({}), "/tmp"),
        )


def _make_spec(**overrides):
    from services.runtime.workers.registry import Worker, Capability
    defaults = {
        "worker_id": "test_worker",
        "kind": "transform",
        "capabilities": [Capability(name="transform", description="test")],
        "risk_level": "normal",
    }
    defaults.update(overrides)
    return Worker(**defaults)


def _make_ctx(**overrides):
    from services.runtime.workers.runtime import WorkerContext
    defaults = {"run_id": "run_001", "task_id": "task_001", "attempt": 1, "workspace": "/tmp"}
    defaults.update(overrides)
    return WorkerContext(**defaults)


# ── Test 14: Fail-closed risky — missing approval ──────────────────────────

def test_risky_missing_approval(pg_store):
    """Risky action blocked when human approval is missing.

    The MA-4 fail-closed chain runs in this order: pre-action audit →
    policy_decision → idempotency_keys (per entity, when supplied) →
    human approval. To exercise the *approval* leg we must satisfy the
    earlier preconditions first.
    """
    from services.runtime.workers.runtime import WorkerRuntime, _compute_invocation_id

    store = pg_store
    runtime = WorkerRuntime(store=store)
    spec = _make_spec(risk_level="risky_action")
    ctx = _make_ctx()

    inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
    # FK parents enforced on PG: runs (for the audit/invocation), workers (RESTRICT),
    # and the worker_invocations row that policy_decisions.invocation_id references.
    _seed_run(store, ctx.run_id)
    _seed_worker(store, spec.worker_id)
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, task_id, "
            "attempt, status) VALUES (?, ?, ?, ?, ?, 'running') "
            "ON CONFLICT (invocation_id) DO NOTHING",
            (inv_id, spec.worker_id, ctx.run_id, ctx.task_id, ctx.attempt),
        )
        # Pre-condition 1: pre-action audit row.
        store._exec(
            c,
            "INSERT INTO audit_events (run_id, event_type, payload_json, created_at, tenant_id) "
            "VALUES (?, 'worker.pre_action', '{}', ?, 'frt')",
            (ctx.run_id, store._now()),
        )
        # Pre-condition 2: policy_decision (a non-deny effect is acceptable, deny is
        # not). 'require_human' is the canonical non-deny effect on PG — the legacy
        # 'escalate' value is rejected by chk_policy_decisions_effect
        # ({allow,deny,require_human}); prod normalizes escalate→require_human.
        store._exec(
            c,
            "INSERT INTO policy_decisions (invocation_id, policy_name, version, effect) "
            "VALUES (?, 'test', '1.0', 'require_human')",
            (inv_id,),
        )
        # No idempotency keys are required when ``inputs`` carries no entities.
        # Pre-condition 4 (human approval) is intentionally NOT inserted — the
        # check must surface the missing-approval state.

    result = runtime._enforce_risky_preconditions(spec, ctx, {}, inv_id)
    assert result is not None
    assert result.status == "blocked"
    assert "approval" in (result.error_detail or "").lower()


# ── Test 15: Cross-process correlation_id — WS header propagated ────────────

def test_correlation_id_ws_header():
    """BrowserWorker stores correlation_id for propagation."""
    from services.runtime.browser_worker import BrowserWorker
    from unittest.mock import MagicMock

    vault = MagicMock()
    worker = BrowserWorker(vault, correlation_id="corr_test_123")
    assert worker.correlation_id == "corr_test_123"


# ── Test 16: Cross-process correlation_id — /finish reconciles ──────────────

def test_correlation_finish_reconciles(tmp_path):
    """POST /finish reconciles worker_invocations row."""
    from fastapi.testclient import TestClient
    from uuid import uuid4

    token = "test-token-123"
    os.environ["BROWSER_WORKER_INTERNAL_TOKEN"] = token
    try:
        # verify_internal_token (services/api/auth.py) reads env at call time,
        # so no module-level patch is needed (W1-A retrofit).
        import services.api.app as app_mod

        client = TestClient(app_mod.app)
        _store = app_mod._store

        inv_id = f"test_inv_{uuid4().hex[:12]}"
        with _store._conn() as c:
            # worker_invocations.worker_id has an FK → workers (enforced on PG;
            # SQLite leaves it unenforced). Seed the referenced worker first.
            _store._exec(
                c,
                "INSERT INTO workers (worker_id, tenant_id) VALUES ('test', 'frt') "
                "ON CONFLICT (worker_id) DO NOTHING",
                (),
            )
            _store._exec(
                c,
                "INSERT INTO worker_invocations "
                "(invocation_id, worker_id, run_id, task_id, attempt, status, started_at) "
                "VALUES (?, 'test', NULL, 'task_1', 1, 'running', ?) "
                "ON CONFLICT (invocation_id) DO NOTHING",
                (inv_id, _store._now()),
            )

        resp = client.post(
            f"/internal/worker-invocations/{inv_id}/finish",
            json={"output": {"done": True}, "evidence_refs": [], "correlation_id": "c1"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        assert resp.json()["invocation_id"] == inv_id

        with _store._conn() as c:
            row = _store._fetchone(
                c, "SELECT status FROM worker_invocations WHERE invocation_id=?", (inv_id,)
            )
        assert row is not None
        r = dict(row)
        assert r["status"] == "succeeded"
    finally:
        os.environ.pop("BROWSER_WORKER_INTERNAL_TOKEN", None)


# ── Test 17: Retry — same invocation_id returns the REAL persisted output ────

def test_retry_same_invocation_cached(pg_store):
    """Same invocation_id (same run+task+attempt) returns the REAL prior output.

    MR-D / P0-5: the at-least-once idempotency cache must return the actual
    persisted output on a cache hit — NOT a {_cached:True} sentinel that drops
    the real activity output (silent data loss on any Temporal retry). The
    adapter is NOT re-invoked (idempotent), but the value handed back equals the
    first computed output, so a downstream step reading it sees real data.
    """
    from services.runtime.workers.runtime import WorkerRuntime, _compute_invocation_id
    from services.runtime.activities import REGISTRY

    call_count = [0]

    async def _counting_activity(ctx, **kwargs):
        call_count[0] += 1
        return {"count": call_count[0], "rows": [{"id": 1}, {"id": 2}]}

    REGISTRY["_test_count"] = _counting_activity
    try:
        store = pg_store
        _seed_run(store, "run_001")
        _seed_worker(store, "test_worker")
        runtime = WorkerRuntime(store=store)
        spec = _make_spec()
        ctx = _make_ctx()
        inputs = {"_adapter_type": "activity", "_activity_name": "_test_count"}

        # First call
        r1 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert r1.status == "succeeded"
        assert call_count[0] == 1
        first_output = r1.output
        assert first_output == {"count": 1, "rows": [{"id": 1}, {"id": 2}]}

        # Second call with same context → cache hit returns the REAL output, not
        # a {_cached:True} sentinel, and does NOT re-invoke the adapter.
        r2 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert r2.status == "succeeded"
        assert "_cached" not in (r2.output or {})
        assert r2.output == first_output  # same real output both times
        assert call_count[0] == 1  # Not called again

        # output_json is persisted on the invocation row.
        inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT output_json FROM worker_invocations WHERE invocation_id=?",
                (inv_id,))
        assert row is not None
        import json as _json
        assert _json.loads(dict(row)["output_json"]) == first_output
    finally:
        REGISTRY.pop("_test_count", None)


# ── Test 17b: Legacy row (output_json NULL) → re-run, not empty sentinel ─────

def test_cache_hit_null_output_json_reruns(pg_store):
    """A succeeded invocation row written before MR-D has output_json IS NULL.

    A cache hit on such a legacy row must FALL BACK to re-running (recompute +
    re-persist) rather than returning an empty/sentinel result that downstream
    would treat as data. Data-preserving by construction.
    """
    from services.runtime.workers.runtime import (
        WorkerRuntime, WorkerContext, _compute_invocation_id,
    )
    from services.runtime.activities import REGISTRY

    call_count = [0]

    async def _counting_activity(ctx, **kwargs):
        call_count[0] += 1
        return {"computed": call_count[0]}

    REGISTRY["_test_legacy"] = _counting_activity
    try:
        store = pg_store
        runtime = WorkerRuntime(store=store)
        spec = _make_spec()
        ctx = WorkerContext(run_id="run_legacy", task_id="task_legacy", attempt=1, workspace="/tmp")
        inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
        # FK parents: the legacy row's worker_id='legacy' + run_id, and the worker
        # spec.worker_id used by the re-run's invocation start.
        _seed_run(store, ctx.run_id)
        _seed_worker(store, "legacy")
        _seed_worker(store, spec.worker_id)

        # Simulate a legacy SUCCEEDED row: status=succeeded but output_json NULL.
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO worker_invocations "
                "(invocation_id, worker_id, run_id, task_id, attempt, status, "
                "output_hash, output_json, started_at, finished_at) "
                "VALUES (?, 'legacy', ?, ?, 1, 'succeeded', 'deadbeef', NULL, ?, ?)",
                (inv_id, ctx.run_id, ctx.task_id, store._now(), store._now()),
            )

        inputs = {"_adapter_type": "activity", "_activity_name": "_test_legacy"}
        r = asyncio.run(runtime.invoke(spec, ctx, inputs))
        # Re-ran (recomputed) instead of returning empty — real data, not a sentinel.
        assert r.status == "succeeded"
        assert r.output == {"computed": 1}
        assert call_count[0] == 1
        # output_json is now persisted (self-healed the legacy row on re-run).
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT output_json FROM worker_invocations WHERE invocation_id=?",
                (inv_id,))
        import json as _json
        assert _json.loads(dict(row)["output_json"]) == {"computed": 1}
    finally:
        REGISTRY.pop("_test_legacy", None)


# ── Test 17c: at-least-once retry preserves fetched rows downstream ──────────

def test_at_least_once_retry_preserves_fetch_rows(pg_store):
    """A fetch step that is retried (same invocation_id) must NOT lose its rows.

    Temporal-retry-shaped: the first invocation persists N rows; the retry hits
    the idempotency cache and must hand the SAME N rows back so a downstream
    reconciliation step operates on real data, never on an empty sentinel.
    """
    from services.runtime.workers.runtime import WorkerRuntime
    from services.runtime.activities import REGISTRY

    fetched_rows = [{"invoice": f"INV-{i:03d}", "amount": i * 100} for i in range(17)]

    async def _fetch_activity(ctx, **kwargs):
        return {"rows": fetched_rows, "count": len(fetched_rows)}

    REGISTRY["_test_fetch"] = _fetch_activity
    try:
        store = pg_store
        _seed_run(store, "run_fetch")
        _seed_worker(store, "test_worker")
        runtime = WorkerRuntime(store=store)
        spec = _make_spec()
        ctx = _make_ctx(run_id="run_fetch", task_id="fetch_invoices")
        inputs = {"_adapter_type": "activity", "_activity_name": "_test_fetch"}

        r1 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert r1.status == "succeeded"
        assert r1.output["count"] == 17

        # Simulated at-least-once retry (same run+task+attempt → same invocation_id).
        r2 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert r2.status == "succeeded"
        # The downstream reconciliation reads r2.output["rows"] — it MUST see all
        # 17 rows on the retry, not an empty {_cached:True} sentinel.
        assert r2.output.get("rows") == fetched_rows
        assert r2.output.get("count") == 17
    finally:
        REGISTRY.pop("_test_fetch", None)


# ── Test 18: Retry — deterministic invocation_id ────────────────────────────

def test_deterministic_invocation_id():
    """invocation_id is sha256(run_id:task_id:attempt)[:32]."""
    from services.runtime.workers.runtime import _compute_invocation_id

    inv = _compute_invocation_id("run_abc", "task_xyz", 1)
    expected = hashlib.sha256(b"run_abc:task_xyz:1").hexdigest()[:32]
    assert inv == expected

    # Same inputs → same output
    inv2 = _compute_invocation_id("run_abc", "task_xyz", 1)
    assert inv == inv2

    # Different attempt → different id
    inv3 = _compute_invocation_id("run_abc", "task_xyz", 2)
    assert inv != inv3


# ── Test 19: Idempotency keys per business entity ──────────────────────────

def test_idempotency_keys_per_entity(pg_store):
    """Resubmit 37 invoices, retry only re-tries pending 17."""
    from services.runtime.workers.idempotency import (
        compute_key, register_pending, mark_succeeded, check_existing,
    )

    store = pg_store

    # Register 37 invoice keys
    keys = []
    for i in range(37):
        k = compute_key("run_1", "resubmit", "submit", "invoice", f"INV-{i:03d}")
        register_pending(k, f"inv_{i}", store=store)
        keys.append(k)

    # Mark 20 as succeeded
    for k in keys[:20]:
        mark_succeeded(k, "hash_ok", store=store)

    # Check: 20 succeeded, 17 still pending
    pending = []
    for k in keys:
        row = check_existing(k, store=store)
        assert row is not None
        if row["status"] == "pending":
            pending.append(k)

    assert len(pending) == 17
