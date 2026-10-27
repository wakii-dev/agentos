"""MR-F — HITL idempotency + no-wedge + no cancel-clobber.

Spec: docs/specs/orchestration-core-prod-execution-fixes.html

Covers the three production-reliability fixes:

  * P1-8 (idempotency): a Temporal at-least-once RETRY of step creation must NOT
    create a phantom duplicate ``run_steps`` row OR a duplicate pending approval —
    ``step_started`` UPSERTs on UNIQUE(run_id, step_id) and the
    ``record_*_approval_step`` activities REUSE the existing approval.
  * P1-7 (no-wedge): the approval decide route must not 409-WEDGE a run when the
    DB decision is already terminal but the durable signal transiently failed — a
    re-decide is an idempotent signal RE-DELIVERY (covered in the API test in
    test_governance_policy_enforcement.py; the store-level reuse primitive is
    exercised here).
  * Hazard-2 (no cancel-clobber): ``set_run_status`` must NOT downgrade a TERMINAL
    status to a different terminal — a ``cancelled`` run must never become
    ``failed`` (store-level guard + a WorkflowEnvironment end-to-end cancel test).
"""
from __future__ import annotations

import pytest


def _store(pg_store, name=""):
    """Stage-2 PG fidelity: return the REAL ``PgStore`` (an isolated cloned
    cluster-PG DB from the ``pg_store`` fixture). ``name`` is retained for
    call-site compatibility but moot — each test already gets its OWN cloned DB,
    so the old per-name SQLite files are unnecessary."""
    return pg_store


def _run(store):
    # Seed the workflows FK parent (runs.workflow_id → workflows.id is a real FK on
    # PG; SQLite did not enforce it). ON CONFLICT keeps it idempotent across helper
    # re-use within a test.
    with store._conn() as c:
        c.execute(
            "INSERT INTO workflows (id, name, status) VALUES (%s, %s, %s) "
            "ON CONFLICT (id) DO NOTHING",
            ("wf.test", "wf.test", "published"),
        )
    return store.create_run(workflow_id="wf.test", workflow_version="1.0.0",
                            inputs={}, workspace="/tmp/t", initiator="tester")


# ── P1-8: step_started idempotency (UPSERT, no phantom row) ──────────────────

def test_step_started_retry_reuses_row_no_phantom(pg_store, tmp_path):
    """A retried ``step_started`` for the SAME (run_id, step_id) returns the SAME
    id and creates NO duplicate row — the UNIQUE(run_id, step_id) UPSERT."""
    store = _store(pg_store)
    run = _run(store)
    sid1 = store.step_started(run, "stepA", "ai_generated")
    sid2 = store.step_started(run, "stepA", "ai_generated")
    assert sid1 == sid2, "retry must reuse the existing step row id"
    steps = [s for s in store.list_steps(run) if s["step_id"] == "stepA"]
    assert len(steps) == 1, f"expected exactly one run_steps row, got {len(steps)}"


def test_step_started_retry_no_double_audit(pg_store, tmp_path):
    """A retried step creation must not double-emit ``step.started`` (one row, one
    lifecycle event)."""
    store = _store(pg_store)
    run = _run(store)
    store.step_started(run, "stepA", "ai_generated")
    store.step_started(run, "stepA", "ai_generated")
    audit = store.list_audit_for_run(run)
    started = [e for e in audit
               if e["event_type"] == "step.started"
               and (e.get("payload") or {}).get("step_id") == "stepA"]
    assert len(started) == 1, f"expected one step.started audit, got {len(started)}"


def test_distinct_steps_get_distinct_rows(pg_store, tmp_path):
    """Different step_ids on the same run still get their own rows (the UNIQUE key
    is the PAIR, not run_id alone)."""
    store = _store(pg_store)
    run = _run(store)
    a = store.step_started(run, "stepA", "transform")
    b = store.step_started(run, "stepB", "transform")
    assert a != b
    assert len(store.list_steps(run)) == 2


# ── P1-8: record_approval_step idempotency (no duplicate pending approval) ───

@pytest.mark.asyncio
async def test_record_approval_step_retry_no_duplicate_pending(pg_store, tmp_path, monkeypatch):
    """A retried ``record_approval_step`` activity reuses the existing pending
    approval — NO duplicate row, NO phantom step. Mirrors a Temporal at-least-once
    retry of the approval-creation activity."""
    store = _store(pg_store)
    run = _run(store)
    # Point the activity's ``Store()`` factory at our test store (the activity
    # does ``from .store import Store`` then ``Store()`` with no args → reads the
    # configured DB URL; redirect the factory itself).
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: store)
    from services.runtime.workflow import record_approval_step

    r1 = await record_approval_step(run, "appr_step", "finance.approver",
                                    "Approve X", False)
    r2 = await record_approval_step(run, "appr_step", "finance.approver",
                                    "Approve X", False)
    assert r1["approval_id"] == r2["approval_id"], "retry must reuse the approval"
    pending = store.list_approvals(status="pending", run_id=run)
    assert len(pending) == 1, f"expected one pending approval, got {len(pending)}"
    steps = [s for s in store.list_steps(run) if s["step_id"] == "appr_step"]
    assert len(steps) == 1, "retry must not create a phantom step row"


@pytest.mark.asyncio
async def test_record_approval_step_autoskip_retry_no_duplicate(pg_store, tmp_path, monkeypatch):
    """A retried AUTO-SKIP approval-step activity (decided terminal in-activity)
    must still reuse the SAME approval — not mint a second terminal one."""
    store = _store(pg_store)
    run = _run(store)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: store)
    from services.runtime.workflow import record_approval_step

    r1 = await record_approval_step(run, "skip_step", "finance.approver",
                                    "Auto", True)
    r2 = await record_approval_step(run, "skip_step", "finance.approver",
                                    "Auto", True)
    # mcp-aegis-jira-confluence R-5: a skipped approval is NOT a decision — no approvals
    # row (never "approved by system"), one skipped step row on retry.
    assert r1["approval_id"] is None and r2["approval_id"] is None
    assert [a for a in store.list_approvals(run_id=run) if a["step_id"] == "skip_step"] == []
    steps = [s for s in store.list_steps(run) if s["step_id"] == "skip_step"]
    assert [s["status"] for s in steps] == ["skipped"]


# ── P1-8: record_governed_approval_step idempotency (the PRODUCTION path) ────
# New workflows take the GOVERNED approval path (workflow.patched(...) is True for
# fresh histories) → record_governed_approval_step, NOT the legacy
# record_approval_step. Pin the reuse-on-retry of the actual production activity so
# a regression specific to the governed code path (e.g. a wrong include_terminal
# flag) is caught in CI rather than only the legacy path being covered.

@pytest.mark.asyncio
async def test_record_governed_approval_step_humanwait_retry_no_duplicate(
        pg_store, tmp_path, monkeypatch):
    """The HUMAN-WAIT branch (auto_skip=False, amount below the escalate threshold
    → normal approval, include_terminal=False reuse): a retried governed activity
    must reuse the SAME outstanding PENDING approval and leave exactly one pending
    approval + one step row — no phantom the operator must also clear."""
    store = _store(pg_store, "gov_wait.db")
    run = _run(store)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: store)
    # Force the human-wait branch: NOT auto_approve, NOT escalate, single approver.
    from services.runtime.governance_policy_store import ApprovalPolicyEffect

    def _eval(_store, _amount):
        return ApprovalPolicyEffect(auto_approve=False, escalate=False,
                                    required_approvers=1, reason="normal_approval")
    monkeypatch.setattr("services.runtime.governance_policy_store.evaluate", _eval)
    from services.runtime.workflow import record_governed_approval_step

    r1 = await record_governed_approval_step(
        run, "gov_step", "finance.approver", "Approve big", False, 1000.0, {})
    r2 = await record_governed_approval_step(
        run, "gov_step", "finance.approver", "Approve big", False, 1000.0, {})
    assert r1["approval_id"] == r2["approval_id"], "retry must reuse the approval"
    assert r1["auto_skip"] is False and r1["auto_approved"] is False
    pending = store.list_approvals(status="pending", run_id=run)
    assert len(pending) == 1, f"expected one pending approval, got {len(pending)}"
    assert pending[0]["status"] == "pending", "human-wait approval stays pending"
    steps = [s for s in store.list_steps(run) if s["step_id"] == "gov_step"]
    assert len(steps) == 1, "retry must not create a phantom step row"


@pytest.mark.asyncio
async def test_record_governed_approval_step_autoapprove_retry_no_duplicate(
        pg_store, tmp_path, monkeypatch):
    """The AUTO-APPROVE-BELOW-THRESHOLD branch (auto_skip=False but policy
    auto-approves, decided terminal in-activity → include_terminal=True reuse): a
    retried governed activity must reuse the SAME terminal approval, never mint a
    second — one approval, terminal ``approved``, one step row."""
    store = _store(pg_store, "gov_auto.db")
    run = _run(store)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: store)
    from services.runtime.governance_policy_store import ApprovalPolicyEffect

    def _eval(_store, _amount):
        # auto_approve True + escalate False → the policy auto-approve branch.
        return ApprovalPolicyEffect(auto_approve=True, escalate=False,
                                    required_approvers=1,
                                    reason="auto_approved_below_threshold")
    monkeypatch.setattr("services.runtime.governance_policy_store.evaluate", _eval)
    from services.runtime.workflow import record_governed_approval_step

    r1 = await record_governed_approval_step(
        run, "auto_step", "finance.approver", "Small", False, 5.0, {})
    r2 = await record_governed_approval_step(
        run, "auto_step", "finance.approver", "Small", False, 5.0, {})
    assert r1["approval_id"] == r2["approval_id"], "retry must reuse the approval"
    assert r1["auto_approved"] is True and r1["auto_skip"] is False
    for_step = [a for a in store.list_approvals(run_id=run)
                if a["step_id"] == "auto_step"]
    assert len(for_step) == 1, f"expected one approval, got {len(for_step)}"
    assert for_step[0]["status"] == "approved", "auto-approve is terminal approved"
    steps = [s for s in store.list_steps(run) if s["step_id"] == "auto_step"]
    assert len(steps) == 1, "retry must not create a phantom step row"


@pytest.mark.asyncio
async def test_record_governed_approval_step_autoskip_retry_no_duplicate(
        pg_store, tmp_path, monkeypatch):
    """The AUTO-SKIP branch (guard false → auto_skip=True, decided terminal
    in-activity → include_terminal=True reuse): a retried governed activity must
    reuse the SAME terminal approval — one approval, terminal ``approved``."""
    store = _store(pg_store, "gov_skip.db")
    run = _run(store)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: store)
    from services.runtime.workflow import record_governed_approval_step

    r1 = await record_governed_approval_step(
        run, "skip_step", "finance.approver", "Skip", True, None, {})
    r2 = await record_governed_approval_step(
        run, "skip_step", "finance.approver", "Skip", True, None, {})
    assert r1["auto_skip"] is True and r1["approval_id"] is None
    # R-5: no approvals row (never "approved by system"); the step is skipped + audited
    assert [a for a in store.list_approvals(run_id=run) if a["step_id"] == "skip_step"] == []
    steps = [s for s in store.list_steps(run) if s["step_id"] == "skip_step"]
    assert [s["status"] for s in steps] == ["skipped"]
    events = [e for e in store.list_audit_for_run(run) if e["event_type"] == "approval.skipped"]
    assert events, "the skip is audited as skipped"


# ── P1-8 (P2): approvals partial-UNIQUE rejects a duplicate PENDING at the DB ─

def test_create_approval_duplicate_pending_rejected_at_data_layer(pg_store, tmp_path):
    """The partial UNIQUE(run_id, step_id) WHERE status='pending' index is the
    data-layer idempotency key behind the duplicate-pending half of P1-8. A second
    create_approval for the SAME (run_id, step_id) while the first is still pending
    must NOT mint a second pending row — ON CONFLICT DO NOTHING falls back to the
    existing pending approval (closing the find_open_approval→create_approval
    TOCTOU even if both callers raced past the pre-check)."""
    store = _store(pg_store, "appr_unique.db")
    run = _run(store)
    a1 = store.create_approval(run, "step", "role", {})
    a2 = store.create_approval(run, "step", "role", {})  # would be a phantom
    assert a1 == a2, "duplicate pending create must reuse the existing approval"
    pending = store.list_approvals(status="pending", run_id=run)
    assert len(pending) == 1, f"expected one pending approval, got {len(pending)}"


def test_create_approval_on_conflict_emits_exactly_one_audit(pg_store, tmp_path):
    """MR-L / P1-8 — exactly ONE ``approval.created`` per REAL row. A second
    create_approval for the same (run_id, step_id) is ON-CONFLICT-SKIPPED (the
    partial UNIQUE index) and must return the existing id WITHOUT a second
    ``approval.created`` audit for the never-inserted phantom id. The old code
    audited unconditionally → a phantom ``approval.created`` for an approval_id that
    has no row."""
    store = _store(pg_store, "appr_audit.db")
    run = _run(store)
    a1 = store.create_approval(run, "step", "role", {})
    a2 = store.create_approval(run, "step", "role", {})  # ON-CONFLICT skipped
    assert a1 == a2
    created = [e for e in store.list_audit_for_run(run)
               if e["event_type"] == "approval.created"
               and (e.get("payload") or {}).get("step_id") == "step"]
    assert len(created) == 1, (
        f"expected exactly one approval.created audit, got {len(created)}")
    # The single audit must reference the REAL (inserted) row, never a phantom id.
    assert created[0]["payload"]["approval_id"] == a1


def test_create_approval_allows_pending_after_terminal(pg_store, tmp_path):
    """The PARTIAL index constrains only PENDING rows: once an approval is terminal
    a NEW pending approval for the same step is allowed (a legitimate re-request),
    so the index never blocks a real second cycle."""
    store = _store(pg_store, "appr_partial.db")
    run = _run(store)
    a1 = store.create_approval(run, "step", "role", {})
    store.decide_approval(a1, "rejected", decided_by="u1")
    a2 = store.create_approval(run, "step", "role", {})
    assert a2 != a1, "a fresh pending approval is allowed once the prior is terminal"
    pending = store.list_approvals(status="pending", run_id=run)
    assert len(pending) == 1 and pending[0]["approval_id"] == a2


# ── P1-7: find_open_approval reuse primitive (no-wedge backing) ──────────────

def test_find_open_approval_reuse_primitive(pg_store, tmp_path):
    """find_open_approval returns the pending row to reuse; once terminal it is no
    longer 'open' (default) but is still reachable with include_terminal."""
    store = _store(pg_store)
    run = _run(store)
    appr = store.create_approval(run, "step", "role", {})
    found = store.find_open_approval(run, "step")
    assert found is not None and found["approval_id"] == appr
    store.decide_approval(appr, "approved", decided_by="u1")
    assert store.find_open_approval(run, "step") is None  # no longer pending
    again = store.find_open_approval(run, "step", include_terminal=True)
    assert again is not None and again["approval_id"] == appr


# ── P1-7: signal-delivery state (mark pending / delivered / reconciler scan) ──

def test_mark_signal_pending_then_listed_for_reconciler(pg_store, tmp_path):
    """A terminal approval whose durable signal failed is marked
    ``signal_pending`` and surfaces in ``list_pending_signal_approvals`` (the
    reconciler's scan) — the no-wedge recovery backing for MR-L / P1-7."""
    store = _store(pg_store, "sig_pending.db")
    run = _run(store)
    appr = store.create_approval(run, "step", "role", {})
    store.decide_approval(appr, "approved", decided_by="u1")
    # No pending signals yet (delivery has not failed).
    assert store.list_pending_signal_approvals() == []
    store.mark_signal_pending(appr, error="temporal blip")
    pending = store.list_pending_signal_approvals()
    assert len(pending) == 1 and pending[0]["approval_id"] == appr
    assert pending[0]["status"] == "approved"


def test_mark_signal_delivered_clears_pending(pg_store, tmp_path):
    """Once the reconciler re-delivers, ``mark_signal_delivered`` clears the flag so
    the row is no longer scanned (and stamps the delivery timestamp)."""
    store = _store(pg_store, "sig_delivered.db")
    run = _run(store)
    appr = store.create_approval(run, "step", "role", {})
    store.decide_approval(appr, "approved", decided_by="u1")
    store.mark_signal_pending(appr)
    assert len(store.list_pending_signal_approvals()) == 1
    store.mark_signal_delivered(appr)
    assert store.list_pending_signal_approvals() == []
    row = store.get_approval(appr)
    assert row.get("signal_delivered_at"), "delivery timestamp must be stamped"


def test_list_pending_signal_excludes_non_terminal(pg_store, tmp_path):
    """The reconciler scan only returns TERMINAL approvals — a still-pending row
    flagged signal_pending (it should never be, but defense-in-depth) is excluded so
    the reconciler never resumes a run on a non-terminal decision."""
    store = _store(pg_store, "sig_nonterminal.db")
    run = _run(store)
    appr = store.create_approval(run, "step", "role", {})  # status='pending'
    store.mark_signal_pending(appr)
    assert store.list_pending_signal_approvals() == []


# ── P1-7: _deliver_approval_signal no-wedge recovery (app-level) ─────────────

@pytest.mark.asyncio
async def test_deliver_signal_failure_marks_pending_and_503(pg_store, tmp_path, monkeypatch):
    """When Temporal is REQUIRED and the approve-signal delivery RAISES, the decide
    path must (1) mark the row ``signal_pending`` for the reconciler AND (2) fail
    LOUD with a 503 ``SIGNAL_QUEUED`` — never a silent 200 that wedges the run."""
    from fastapi import HTTPException

    import services.api.app as app_mod

    store = _store(pg_store, "deliver_503.db")
    run = _run(store)
    appr_id = store.create_approval(run, "step", "finance.approver", {})
    store.decide_approval(appr_id, "approved", decided_by="u1")
    appr = store.get_approval(appr_id)

    # A fake Temporal client whose every signal path RAISES (transient blip).
    class _FailClient:
        async def start_workflow(self, *a, **k):
            raise RuntimeError("temporal frontend unavailable")

        def get_workflow_handle(self, _run_id):
            raise RuntimeError("temporal frontend unavailable")

    async def _fake_get_client():
        return _FailClient()

    monkeypatch.setattr(app_mod, "_store", store)
    monkeypatch.setattr(app_mod, "_get_temporal_client", _fake_get_client)
    monkeypatch.setattr(app_mod, "get_require_temporal", lambda: True)

    with pytest.raises(HTTPException) as ei:
        await app_mod._deliver_approval_signal(
            appr_id, appr, "approved", "u1", None, None, None)
    assert ei.value.status_code == 503
    assert ei.value.detail.get("error") == "SIGNAL_QUEUED"
    # The row is queued for the reconciler.
    pending = store.list_pending_signal_approvals()
    assert len(pending) == 1 and pending[0]["approval_id"] == appr_id
    # Observability: the failure is recorded (with the cause) so an operator /
    # the reconciler history can see WHY the signal was queued — not just a
    # silent pending flag.
    sig_failed = [e for e in store.list_audit_for_run(run)
                  if e["event_type"] == "approval.signal_failed"]
    assert len(sig_failed) == 1, "expected one approval.signal_failed audit"
    assert sig_failed[0]["payload"]["approval_id"] == appr_id
    assert sig_failed[0]["payload"].get("queued") is True
    assert sig_failed[0]["payload"].get("error")  # the cause is captured


@pytest.mark.asyncio
async def test_deliver_signal_success_marks_delivered(pg_store, tmp_path, monkeypatch):
    """A SUCCESSFUL approve-signal delivery clears signal_pending + stamps
    signal_delivered_at (the happy path of the MR-L / P1-7 bookkeeping)."""
    import services.api.app as app_mod

    store = _store(pg_store, "deliver_ok.db")
    run = _run(store)
    appr_id = store.create_approval(run, "step", "finance.approver", {})
    store.decide_approval(appr_id, "approved", decided_by="u1")
    appr = store.get_approval(appr_id)

    signalled: list[tuple] = []

    class _OkClient:
        async def start_workflow(self, name, *, args, id, task_queue,
                                 start_signal=None, start_signal_args=None, **k):
            signalled.append((id, start_signal, tuple(start_signal_args or ())))

    async def _fake_get_client():
        return _OkClient()

    monkeypatch.setattr(app_mod, "_store", store)
    monkeypatch.setattr(app_mod, "_get_temporal_client", _fake_get_client)
    monkeypatch.setattr(app_mod, "get_require_temporal", lambda: True)

    out = await app_mod._deliver_approval_signal(
        appr_id, appr, "approved", "u1", None, None, None)
    assert out is not None
    assert signalled and signalled[0][1] == "approve", "signal-with-start used"
    assert store.list_pending_signal_approvals() == []
    assert store.get_approval(appr_id).get("signal_delivered_at")


@pytest.mark.asyncio
async def test_reconciler_loop_redelivers_pending_signal(pg_store, tmp_path, monkeypatch):
    """The background reconciler re-delivers a queued (signal_pending) approval and
    clears the flag once delivered — the actual no-wedge RECOVERY (MR-L / P1-7).
    Exercises one guarded iteration of the loop body via the shared
    ``_signal_workflow_approve`` + store bookkeeping the loop uses."""
    import services.api.app as app_mod

    store = _store(pg_store, "reconcile.db")
    run = _run(store)
    appr_id = store.create_approval(run, "step", "finance.approver", {})
    store.decide_approval(appr_id, "approved", decided_by="u1")
    store.mark_signal_pending(appr_id, error="initial delivery failed")
    assert len(store.list_pending_signal_approvals()) == 1

    redelivered: list[str] = []

    class _OkClient:
        async def start_workflow(self, name, *, args, id, task_queue,
                                 start_signal=None, start_signal_args=None, **k):
            redelivered.append(id)

    monkeypatch.setattr(app_mod, "_store", store)

    # Drive ONE sweep's work directly (the loop's per-row body): list pending →
    # re-deliver via the shared signal helper → mark delivered.
    client = _OkClient()
    for appr in store.list_pending_signal_approvals():
        payload = {"approval_id": appr["approval_id"], "status": appr["status"],
                   "terminal": True}
        await app_mod._signal_workflow_approve(client, appr["run_id"], payload)
        store.mark_signal_delivered(appr["approval_id"])

    assert redelivered == [run], "the queued signal was re-delivered to the run"
    assert store.list_pending_signal_approvals() == [], "flag cleared after delivery"


# ── Hazard-2: set_run_status terminal guard (cancelled not clobbered) ────────

def test_set_run_status_cancelled_not_clobbered_by_failed(pg_store, tmp_path):
    """A run set to ``cancelled`` must NOT be downgraded to ``failed`` by a later
    write (the workflow's CancelledError-driven except). The store guard makes the
    ``failed`` write a no-op."""
    store = _store(pg_store)
    run = _run(store)
    store.set_run_status(run, "cancelled", error="Cancelled by user")
    assert store.get_run(run)["status"] == "cancelled"
    # The workflow's run-level except later tries to write failed — must be a no-op.
    store.set_run_status(run, "failed", error="Activity task failed")
    assert store.get_run(run)["status"] == "cancelled", (
        "cancelled must survive a late failed write")
    assert store.get_run(run)["error"] == "Cancelled by user"


def test_set_run_status_succeeded_not_clobbered(pg_store, tmp_path):
    """A terminal ``succeeded`` is likewise not overwritten by a stray terminal."""
    store = _store(pg_store)
    run = _run(store)
    store.set_run_status(run, "succeeded", outputs={"ok": True})
    store.set_run_status(run, "failed", error="late")
    assert store.get_run(run)["status"] == "succeeded"


def test_set_run_status_nonterminal_transitions_still_apply(pg_store, tmp_path):
    """The guard must NOT block legitimate non-terminal transitions."""
    store = _store(pg_store)
    run = _run(store)  # created as 'running'
    store.set_run_status(run, "awaiting_approval")
    assert store.get_run(run)["status"] == "awaiting_approval"
    store.set_run_status(run, "running")
    assert store.get_run(run)["status"] == "running"
    store.set_run_status(run, "succeeded", outputs={"ok": True})
    assert store.get_run(run)["status"] == "succeeded"


def test_set_run_status_idempotent_same_terminal_rewrite(pg_store, tmp_path):
    """Re-writing the SAME terminal status (an idempotent retry) is allowed."""
    store = _store(pg_store)
    run = _run(store)
    store.set_run_status(run, "cancelled", error="Cancelled by user")
    store.set_run_status(run, "cancelled", error="Cancelled by user")
    assert store.get_run(run)["status"] == "cancelled"


# ── Hazard-2: end-to-end cancel keeps the run cancelled (WorkflowEnvironment) ─

async def _drive_cancel_proof(env, store, run_id):
    """Shared body of the cancel proof on a given ``WorkflowEnvironment``.

    Stands up a Worker on the REAL ``RunWorkflow`` body, parks the run at
    awaiting_approval (a guard-false approval whose ``approval_is_terminal`` never
    resolves → ``_await_terminal`` blocks on ``workflow.wait_condition``), writes
    ``cancelled`` to the REAL store FIRST (mirroring the cancel route — the genuine
    guarded UPDATE), then cancels the durable workflow. Returns the final run row so
    the caller asserts the cancel SURVIVED the workflow's CancelledError-driven
    unwind (the dedicated ``except CancelledError`` branch + store guard prevent the
    clobber to ``failed``).

    Works on BOTH a time-skipping env (offline fast lane) and a real Temporal
    service (the integration proof): the block point is a ``wait_condition`` for a
    signal that never arrives — there is NO timer to skip — so the workflow parks
    until cancelled on either backend, the faithful prod scenario (a run cancelled
    while awaiting_approval)."""
    import asyncio as _aio
    from temporalio import activity
    from temporalio.worker import Worker

    awaiting = _aio.Event()  # set when the workflow reaches awaiting_approval

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        # A single approval step with a guard that is FALSE → auto_skip is False →
        # the workflow creates a real approval and BLOCKS on _await_terminal.
        return {"id": workflow_def_id,
                "steps": [{"id": "appr", "type": "approval",
                           "approver_role": "finance.approver",
                           "guard": "needs_approval == true",
                           "payload": {"summary": "Approve me"}}]}

    # A fresh workflow takes the GOVERNED approval path (workflow.patched(...) is
    # True for new histories) → record_governed_approval_step + _await_terminal.
    @activity.defn(name="record_governed_approval_step")
    async def _record(rid, step_id, role, summary, auto_skip,
                      amount=None, payload=None) -> dict:
        return {"approval_id": "appr_block_1", "auto_skip": False,
                "auto_approved": False, "required_approvers": 1, "escalated": False}

    @activity.defn(name="approval_is_terminal")
    async def _is_terminal(approval_id) -> dict:
        return {"terminal": False, "status": "pending"}  # never resolves

    @activity.defn(name="set_run_status")
    async def _srs(rid, status, outputs=None, error=None) -> dict:
        # Drive the REAL guarded store write (the production seam under test).
        store.set_run_status(rid, status, outputs=outputs, error=error)
        if store.get_run(rid)["status"] == "awaiting_approval":
            awaiting.set()
        return {"run_id": rid, "status": status}

    from services.runtime.workflow import RunWorkflow

    async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                      activities=[_load, _record, _is_terminal, _srs]):
        handle = await env.client.start_workflow(
            RunWorkflow.run, args=[run_id, "wf-1", {"needs_approval": True}],
            id=run_id, task_queue="tq")
        # Wait until the workflow is genuinely parked at awaiting_approval.
        await _aio.wait_for(awaiting.wait(), timeout=30)
        assert store.get_run(run_id)["status"] == "awaiting_approval"
        # The cancel ROUTE writes 'cancelled' to the DB FIRST (authoritative,
        # the real guarded UPDATE), then cancels the durable workflow.
        store.set_run_status(run_id, "cancelled", error="Cancelled by user")
        await handle.cancel()
        with pytest.raises(Exception):
            # A cancelled workflow surfaces a cancellation failure to the caller.
            await handle.result()
    return store.get_run(run_id)


@pytest.mark.asyncio
async def test_cancel_run_stays_cancelled_not_failed(pg_store, tmp_path):
    """OPPORTUNISTIC FAST LANE — the cancel proof on a TIME-SKIPPING
    ``WorkflowEnvironment`` (downloads/runs an offline test server). Skips when the
    test server is unavailable (offline CI without the binary). The RUNNABLE proof
    that never silently skips is ``test_cancel_run_stays_cancelled_integration``
    below (marked ``integration``, runs against a real Temporal service in CI).

    cancelling a run while it is genuinely BLOCKED (awaiting a human approval
    signal) must leave the run ``cancelled`` — NOT ``failed`` — even though the
    workflow body's run-level except sees the Temporal ``CancelledError`` (an
    ``Exception`` subclass that the generic ``except Exception`` WOULD have caught
    and clobbered to ``failed``). The dedicated ``except CancelledError`` branch +
    the store guard together prevent the clobber.

    Finding-3 hardening: the ``set_run_status`` activity is backed by a REAL
    TestStore (the SAME guarded UPDATE prod uses), so the seam between the workflow
    cancel-unwind and ``store.set_run_status`` is exercised end-to-end — not a local
    re-implementation of the guard."""
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present
        pytest.skip(f"temporalio testing unavailable: {exc}")

    store = _store(pg_store, "cancel_e2e.db")
    run_id = _run(store)  # created as 'running'
    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        final = await _drive_cancel_proof(env, store, run_id)

    # The run stayed cancelled — the workflow's except did NOT clobber it to failed
    # (asserted against the REAL store, the genuine guarded UPDATE).
    assert final["status"] == "cancelled", (
        f"expected cancelled, got {final['status']!r}")
    assert final["error"] == "Cancelled by user"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_cancel_run_stays_cancelled_integration(pg_store, tmp_path, temporal_env):
    """RUNNABLE cancel proof (MR-L / P3-1) — the SAME end-to-end cancel scenario on
    a REAL ``WorkflowEnvironment`` from the ``temporal_env`` fixture (a live
    Temporal service via ``AGENTOS_TEMPORAL_HOST`` in CI, else a local dev server,
    else honest skip). The dedicated ``temporal-cancel-e2e`` CI job points
    ``AGENTOS_TEMPORAL_HOST`` at a Temporal service so this proof actually RUNS —
    the pipeline goes RED if a cancelled run ends ``failed`` instead of
    ``cancelled``, instead of the time-skipping path silently skipping offline."""
    store = _store(pg_store, "cancel_e2e_integration.db")
    run_id = _run(store)  # created as 'running'
    final = await _drive_cancel_proof(temporal_env, store, run_id)
    assert final["status"] == "cancelled", (
        f"expected cancelled, got {final['status']!r}")
    assert final["error"] == "Cancelled by user"
