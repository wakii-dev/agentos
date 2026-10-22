"""MA-0 contract tests — WorkerRuntime lifecycle, idempotency, policy gate.

PG-only (Stage 3): the former ``_make_store`` SQLite helper is replaced by the
real ``pg_store`` fixture. The two seed helpers below create the FK parent rows
that real PostgreSQL enforces but the old SQLite ``TestStore`` ignored.
"""
from __future__ import annotations

import asyncio
import hashlib

import pytest


def _seed_run_and_worker(store, *, run_id="run_001", worker_id="test_worker"):
    """Seed the FK parents real PostgreSQL enforces (the SQLite TestStore did not):
    a ``workflows`` + ``runs`` row for ``run_id`` and an ``workers`` row for
    ``worker_id`` — so ``worker_invocations`` (worker_id→workers RESTRICT, run_id→runs)
    and the runtime's ``_record_invocation_start`` INSERT are FK-valid."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                       "ON CONFLICT (id) DO NOTHING", ("wf_ma0", "ma0 runtime test"))
        store._exec(c, "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
                       "started_at, inputs_json, workspace) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                       "ON CONFLICT (run_id) DO NOTHING",
                    (run_id, "wf_ma0", "1.0.0", "running", store._now(),
                     store._json({}), "/tmp/test"))
        store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (%s, 'frt') ON CONFLICT (worker_id) DO NOTHING", (worker_id,))


def _seed_invocation(store, inv_id, *, run_id="run_001", worker_id="test_worker",
                     task_id="task_001", attempt=1):
    """Seed the ``worker_invocations`` parent row for ``inv_id`` (and its runs+worker
    parents) so a test that directly INSERTs a ``policy_decisions`` row — or whose
    ``invoke()`` persists an evaluated decision before ``_record_invocation_start``
    — satisfies ``policy_decisions.invocation_id → worker_invocations`` (a real-PG FK
    the SQLite shim ignored). status='running' so ``invoke()`` does not treat the
    pre-seeded row as a succeeded cache hit."""
    _seed_run_and_worker(store, run_id=run_id, worker_id=worker_id)
    with store._conn() as c:
        store._exec(c, "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, "
                       "task_id, attempt, status) VALUES (%s,%s,%s,%s,%s,'running') "
                       "ON CONFLICT (invocation_id) DO NOTHING",
                    (inv_id, worker_id, run_id, task_id, attempt))


def _make_runtime(store):
    from services.runtime.workers.runtime import WorkerRuntime
    return WorkerRuntime(store=store)


def _make_spec(**overrides):
    from services.runtime.workers.registry import Worker, Capability
    defaults = {
        "worker_id": "test_worker",
        "kind": "transform",
        "capabilities": [Capability(name="transform", description="test")],
        "owner_role": "platform.test",
        "risk_level": "normal",
    }
    defaults.update(overrides)
    return Worker(**defaults)


def _make_ctx(**overrides):
    from services.runtime.workers.runtime import WorkerContext
    defaults = {
        "run_id": "run_001",
        "task_id": "task_001",
        "attempt": 1,
        "workspace": "/tmp/test",
    }
    defaults.update(overrides)
    return WorkerContext(**defaults)


# ── Test 1: WorkerRuntime invoke happy path ──────────────────────────────────

def test_invoke_happy_path(pg_store):
    """WorkerRuntime.invoke succeeds with activity adapter."""
    from services.runtime.workers.runtime import WorkerRuntime, WorkerContext
    from services.runtime.activities import REGISTRY

    # Register a simple test activity
    async def _test_activity(ctx, **kwargs):
        return {"result": "ok"}

    REGISTRY["_test_happy"] = _test_activity
    try:
        store = pg_store
        _seed_run_and_worker(store)
        runtime = _make_runtime(store)
        spec = _make_spec()
        ctx = _make_ctx()
        inputs = {"_adapter_type": "activity", "_activity_name": "_test_happy"}
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert result.status == "succeeded"
        assert result.output == {"result": "ok"}
        assert result.invocation_id is not None
    finally:
        REGISTRY.pop("_test_happy", None)


# ── Test 2: Idempotent resolve — cached succeed ────────────────────────────

def test_idempotent_cached_succeed(pg_store):
    """Cached succeeded invocation returns the REAL persisted output, no re-exec.

    MR-D / P0-5: the cache hit deserializes ``output_json`` and hands back the
    actual prior output — NOT a ``{_cached:True}`` sentinel. The adapter
    (``nonexistent``) is never dispatched, proving the short-circuit holds while
    still returning real data.
    """
    import json
    from services.runtime.workers.runtime import WorkerRuntime, _compute_invocation_id

    store = pg_store
    _seed_run_and_worker(store)
    runtime = _make_runtime(store)
    spec = _make_spec()
    ctx = _make_ctx()

    inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
    persisted = {"total": 42, "rows": [{"id": "a"}, {"id": "b"}]}
    # Pre-insert a succeeded invocation WITH its real output persisted (output_json).
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, task_id, "
            "attempt, status, output_hash, output_json) "
            "VALUES (?, ?, ?, ?, ?, 'succeeded', 'abc', ?)",
            (inv_id, spec.worker_id, ctx.run_id, ctx.task_id, ctx.attempt,
             json.dumps(persisted)),
        )

    inputs = {"_adapter_type": "activity", "_activity_name": "nonexistent"}
    result = asyncio.run(runtime.invoke(spec, ctx, inputs))
    assert result.status == "succeeded"
    assert "_cached" not in (result.output or {})
    assert result.output == persisted


# ── Test 3: Idempotent resolve — running same attempt resumes ───────────────

def test_idempotent_running_resumes(pg_store):
    """Running invocation with same attempt does NOT return cached (resumes)."""
    from services.runtime.workers.runtime import WorkerRuntime, _compute_invocation_id
    from services.runtime.activities import REGISTRY

    async def _resume_activity(ctx, **kwargs):
        return {"resumed": True}

    REGISTRY["_test_resume"] = _resume_activity
    try:
        store = pg_store
        _seed_run_and_worker(store)
        runtime = _make_runtime(store)
        spec = _make_spec()
        ctx = _make_ctx()

        inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
        # Pre-insert a running invocation (not succeeded)
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, task_id, "
                "attempt, status) VALUES (?, ?, ?, ?, ?, 'running')",
                (inv_id, spec.worker_id, ctx.run_id, ctx.task_id, ctx.attempt),
            )

        inputs = {"_adapter_type": "activity", "_activity_name": "_test_resume"}
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))
        # Should execute (not return cached) since status was 'running'
        assert result.status == "succeeded"
        assert result.output == {"resumed": True}
    finally:
        REGISTRY.pop("_test_resume", None)


# ── Test 4: Idempotent resolve — failed retries with attempt+=1 ─────────────

def test_idempotent_failed_retry_new_attempt():
    """Failed invocation with new attempt gets a new invocation_id."""
    from services.runtime.workers.runtime import _compute_invocation_id

    inv1 = _compute_invocation_id("run_1", "task_1", 1)
    inv2 = _compute_invocation_id("run_1", "task_1", 2)
    assert inv1 != inv2  # Different attempt → different invocation_id


# ── Test 5: Schema validation pass ─────────────────────────────────────────

def test_schema_validation_pass(pg_store):
    """Input schema validation passes with correct data."""
    from services.runtime.workers.runtime import WorkerRuntime
    from services.runtime.activities import REGISTRY

    async def _schema_ok(ctx, **kwargs):
        return {"done": True}

    REGISTRY["_test_schema_ok"] = _schema_ok
    try:
        store = pg_store
        _seed_run_and_worker(store)
        runtime = _make_runtime(store)
        spec = _make_spec()
        ctx = _make_ctx()
        inputs = {
            "_adapter_type": "activity",
            "_activity_name": "_test_schema_ok",
            "_input_schema_ref": "tax.transform_cqt.input.v1",
            "run_id": "run_001",
            "task_id": "task_001",
            "source_files": ["/tmp/a.csv"],
        }
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert result.status == "succeeded"
    finally:
        REGISTRY.pop("_test_schema_ok", None)


# ── Test 6: Schema validation fail ─────────────────────────────────────────

def test_schema_validation_fail(pg_store):
    """Input schema validation fails with missing required field."""
    store = pg_store
    _seed_run_and_worker(store)
    runtime = _make_runtime(store)
    spec = _make_spec()
    ctx = _make_ctx()
    inputs = {
        "_adapter_type": "activity",
        "_input_schema_ref": "tax.transform_cqt.input.v1",
        # Missing run_id, task_id, source_files
    }
    result = asyncio.run(runtime.invoke(spec, ctx, inputs))
    assert result.status == "failed"
    assert "validation failed" in result.error.lower() or "Input validation" in result.error


# ── Test 7: Output schema validation pass ───────────────────────────────────

def test_output_schema_validation_pass(pg_store):
    """Output schema validation passes with correct output."""
    from services.runtime.activities import REGISTRY

    async def _out_ok(ctx, **kwargs):
        return {
            "run_id": "run_001",
            "task_id": "task_001",
            "transformed_path": "/tmp/out.csv",
            "row_count": 10,
        }

    REGISTRY["_test_out_ok"] = _out_ok
    try:
        store = pg_store
        _seed_run_and_worker(store)
        runtime = _make_runtime(store)
        spec = _make_spec()
        ctx = _make_ctx()
        inputs = {
            "_adapter_type": "activity",
            "_activity_name": "_test_out_ok",
            "_output_schema_ref": "tax.transform_cqt.output.v1",
        }
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert result.status == "succeeded"
    finally:
        REGISTRY.pop("_test_out_ok", None)


# ── Test 8: Output schema validation fail ───────────────────────────────────

def test_output_schema_validation_fail(pg_store):
    """Output schema validation fails with wrong output shape."""
    from services.runtime.activities import REGISTRY

    async def _out_bad(ctx, **kwargs):
        return {"wrong_field": True}

    REGISTRY["_test_out_bad"] = _out_bad
    try:
        store = pg_store
        _seed_run_and_worker(store)
        runtime = _make_runtime(store)
        spec = _make_spec()
        ctx = _make_ctx()
        inputs = {
            "_adapter_type": "activity",
            "_activity_name": "_test_out_bad",
            "_output_schema_ref": "tax.transform_cqt.output.v1",
        }
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert result.status == "failed"
        assert "Output validation" in result.error or "validation" in result.error.lower()
    finally:
        REGISTRY.pop("_test_out_bad", None)


# ── Test 9: Policy gate EVALUATES sensitive — no blind allow (P1-10) ────────

def test_policy_gate_evaluates_sensitive_no_blind_allow(pg_store):
    """MR-E P1-10: a SENSITIVE action with NO prior policy decision is now
    EVALUATED by the DSL policy engine (not blindly self-allowed). With no policy
    matching this worker, the evaluated effect is ``allow`` — but a policy_decisions
    row is recorded with the EVALUATED reason (NOT the old ``auto-allow`` blind
    grant), proving the gate ran real evaluation."""
    from services.runtime.activities import REGISTRY
    from services.runtime.workers.runtime import _compute_invocation_id

    call_order = []

    async def _policy_activity(ctx, **kwargs):
        call_order.append("adapter")
        return {"ok": True}

    REGISTRY["_test_policy"] = _policy_activity
    try:
        store = pg_store
        runtime = _make_runtime(store)
        spec = _make_spec(risk_level="sensitive")
        ctx = _make_ctx()
        # The gate persists the evaluated decision BEFORE _record_invocation_start,
        # so seed the worker_invocations parent for policy_decisions' FK on real PG.
        _seed_invocation(store, _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt))
        inputs = {"_adapter_type": "activity", "_activity_name": "_test_policy"}
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))

        # No policy targets this benign sensitive worker → evaluated allow → runs.
        assert result.status == "succeeded"
        assert call_order == ["adapter"]

        # A policy_decisions row was recorded with the EVALUATED effect.
        with store._conn() as c:
            row = store._fetchone(c, "SELECT effect, reason FROM policy_decisions WHERE invocation_id=?",
                                  (result.invocation_id,))
        assert row is not None
        d = dict(row) if isinstance(row, dict) else {"effect": row[0], "reason": row[1]}
        assert d["effect"] == "allow"
        # NOT the old blind "auto-allow" reason — it carries the evaluation reason.
        assert d["reason"] != "auto-allow"
    finally:
        REGISTRY.pop("_test_policy", None)


def test_policy_gate_blocks_high_value_sensitive(pg_store):
    """A SENSITIVE action whose input TRIPS a registered deny policy
    (``high_value_approval_v1``: amount > 100,000,000) is BLOCKED — proving the
    gate enforces a matching policy instead of blind-allowing."""
    from services.runtime.activities import REGISTRY
    from services.runtime.workers.runtime import _compute_invocation_id

    call_order = []

    async def _policy_activity(ctx, **kwargs):
        call_order.append("adapter")
        return {"ok": True}

    REGISTRY["_test_policy_hv"] = _policy_activity
    try:
        store = pg_store
        runtime = _make_runtime(store)
        spec = _make_spec(risk_level="sensitive")
        ctx = _make_ctx()
        # The gate persists the evaluated deny BEFORE _record_invocation_start →
        # seed the worker_invocations parent for policy_decisions' FK on real PG.
        _seed_invocation(store, _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt))
        inputs = {
            "_adapter_type": "activity",
            "_activity_name": "_test_policy_hv",
            "amount": 200_000_000,  # > 100M → high_value_approval_v1 denies
        }
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert result.status == "blocked"
        assert result.error_code == "precondition_missing"
        assert call_order == []  # adapter must NOT have run
        with store._conn() as c:
            row = store._fetchone(c, "SELECT effect FROM policy_decisions WHERE invocation_id=?",
                                  (result.invocation_id,))
        assert row is not None
        effect = row["effect"] if isinstance(row, dict) else row[0]
        assert effect == "deny"
    finally:
        REGISTRY.pop("_test_policy_hv", None)


# ── Test 9b: Policy gate ALLOWS sensitive WITH a prior allow decision ───────

def test_policy_gate_allows_sensitive_with_prior_allow(pg_store):
    """A SENSITIVE action proceeds ONLY when an explicit ``allow`` decision exists
    for its invocation (the governance path having cleared it)."""
    from services.runtime.activities import REGISTRY
    from services.runtime.workers.runtime import _compute_invocation_id

    call_order = []

    async def _policy_activity(ctx, **kwargs):
        call_order.append("adapter")
        return {"ok": True}

    REGISTRY["_test_policy_ok"] = _policy_activity
    try:
        store = pg_store
        runtime = _make_runtime(store)
        spec = _make_spec(risk_level="sensitive")
        ctx = _make_ctx()
        inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
        # Seed the worker_invocations parent so the prior-allow policy_decisions
        # INSERT below is valid against its FK on real PG.
        _seed_invocation(store, inv_id)
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO policy_decisions (invocation_id, policy_name, version, effect) "
                "VALUES (?, 'gov', '1.0', 'allow')",
                (inv_id,),
            )
        inputs = {"_adapter_type": "activity", "_activity_name": "_test_policy_ok"}
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert result.status == "succeeded"
        assert call_order == ["adapter"]  # the adapter ran
    finally:
        REGISTRY.pop("_test_policy_ok", None)


# ── Test 10: Policy gate denies → blocked ──────────────────────────────────

def test_policy_gate_denies_blocked(pg_store):
    """Policy gate deny effect → status=blocked, adapter never invoked."""
    from services.runtime.workers.runtime import _compute_invocation_id

    store = pg_store
    runtime = _make_runtime(store)
    spec = _make_spec(risk_level="sensitive")
    ctx = _make_ctx()

    inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
    # Seed the worker_invocations parent so the deny policy_decisions INSERT is
    # valid against its FK on real PG.
    _seed_invocation(store, inv_id)
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO policy_decisions (invocation_id, policy_name, version, effect) "
            "VALUES (?, 'test', '1.0', 'deny')",
            (inv_id,),
        )

    inputs = {"_adapter_type": "activity", "_activity_name": "should_not_run"}
    result = asyncio.run(runtime.invoke(spec, ctx, inputs))
    assert result.status == "blocked"
    assert "denied" in result.error.lower()


# ── Test 11: Fail-closed risky — missing pre-action audit ──────────────────

def test_risky_missing_pre_action_audit(pg_store):
    """Risky action blocked when pre-action audit is missing."""
    from services.runtime.workers.runtime import _compute_invocation_id

    store = pg_store
    runtime = _make_runtime(store)
    spec = _make_spec(risk_level="risky_action")
    ctx = _make_ctx()

    inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
    # Seed the worker_invocations parent so the (allow) policy_decisions INSERT is
    # valid against its FK on real PG.
    _seed_invocation(store, inv_id)
    # Insert policy decision (allow) but NO audit event
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO policy_decisions (invocation_id, policy_name, version, effect) "
            "VALUES (?, 'test', '1.0', 'allow')",
            (inv_id,),
        )

    inputs = {"_adapter_type": "activity"}
    result = asyncio.run(runtime.invoke(spec, ctx, inputs))
    assert result.status == "blocked"
    assert "pre-action audit" in result.error.lower()


# ── Test 12: Fail-closed risky — missing policy decision ───────────────────

def test_risky_missing_policy_decision(pg_store):
    """Risky action blocked when policy decision is missing.

    MA-4 ordering: pre-action audit must exist first, then policy_decision.
    To exercise the *policy* leg we seed the audit row and leave the
    policy_decisions table empty.
    """
    store = pg_store
    runtime = _make_runtime(store)
    spec = _make_spec(risk_level="risky_action")
    ctx = _make_ctx()

    from services.runtime.workers.runtime import _compute_invocation_id

    inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO audit_events (run_id, event_type, payload_json, created_at, tenant_id) "
            "VALUES (?, 'worker.pre_action', '{}', ?, 'frt')",
            (ctx.run_id, store._now()),
        )

    result = runtime._enforce_risky_preconditions(spec, ctx, {}, inv_id)
    assert result is not None
    assert result.status == "blocked"
    assert "policy decision" in (result.error_detail or "").lower()


# ── Test 13: Fail-closed risky — missing idempotency key per entity ────────

def test_risky_missing_idempotency_key(pg_store):
    """Risky action blocked when idempotency key per entity is missing."""
    from services.runtime.workers.runtime import _compute_invocation_id

    store = pg_store
    runtime = _make_runtime(store)
    spec = _make_spec(risk_level="risky_action")
    ctx = _make_ctx()

    inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
    # Seed the worker_invocations parent so the (allow) policy_decisions INSERT is
    # valid against its FK on real PG.
    _seed_invocation(store, inv_id)
    # Insert policy decision + audit event
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO policy_decisions (invocation_id, policy_name, version, effect) "
            "VALUES (?, 'test', '1.0', 'allow')",
            (inv_id,),
        )
        store._exec(
            c,
            "INSERT INTO audit_events (run_id, event_type, payload_json, created_at, tenant_id) "
            "VALUES (?, 'worker.pre_action', '{}', ?, 'frt')",
            (ctx.run_id, store._now()),
        )

    # Entities specified but no idempotency keys registered
    inputs = {
        "_adapter_type": "activity",
        "_entities": [{"type": "invoice", "id": "INV-001"}],
    }
    result = runtime._enforce_risky_preconditions(spec, ctx, inputs, inv_id)
    assert result is not None
    assert result.status == "blocked"
    assert "idempotency key" in result.error.lower()
