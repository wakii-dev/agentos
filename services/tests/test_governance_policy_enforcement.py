"""Governance-policy enforcement — thresholds + N-approver quorum.

Spec: docs/specs/governance-policy-enforcement.html

Covers:
  * evaluate(): auto / escalate / quorum rules, escalate-precedence, None-amount,
    store-fault → conservative.
  * decide_approval quorum: N=2 1/2 pending → 2nd distinct approved+terminal,
    dup approver no double-count, reject terminal, N=1 first approve terminal.
  * create_approval persists required_approvers / escalated / amount + exposes
    them in get/list and the augmented view (terminal/approvals/required).
  * API POST /approvals/{id}/decide: partial approve → 200 pending, no signal;
    terminal → resume/signal path.
  * in-process executor enforcement: amount<threshold → auto-approved (no wait);
    amount>=escalation → escalated + requires human; no amount → normal.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest


def _make_store(tmp_path=None, name="gov.db"):
    # PG-only: the conftest per-test isolation fixture points AGENTOS_DB_URL at a
    # fresh migrated PG clone for each test; Store() (no arg) binds to it. The
    # tmp_path/name params are kept for call-site compatibility — no SQLite file is
    # created.
    from services.runtime.store import Store
    return Store()


def _set_policy(store, *, auto_below=0.0, escalation=0.0, max_approvers=1):
    from services.runtime import governance_policy_store as gps
    gps.set_policy(store, auto_approve_below=auto_below,
                   escalation_threshold=escalation, max_approvers=max_approvers)


def _create_run(store):
    # Seed the workflows FK parent (runs.workflow_id REFERENCES workflows(id)).
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                    "ON CONFLICT (id) DO NOTHING", ("wf.test", "wf.test", "published"))
    return store.create_run(workflow_id="wf.test", workflow_version="1.0.0",
                            inputs={}, workspace="/tmp/t", initiator="tester")


# ── evaluate() ───────────────────────────────────────────────────────────────

def test_evaluate_auto_approve_below(tmp_path):
    from services.runtime.governance_policy_store import evaluate
    store = _make_store(tmp_path)
    _set_policy(store, auto_below=1000.0, escalation=0.0, max_approvers=1)
    eff = evaluate(store, 500.0)
    assert eff.auto_approve is True
    assert eff.escalate is False
    assert eff.required_approvers == 1


def test_evaluate_not_auto_at_or_above_threshold(tmp_path):
    from services.runtime.governance_policy_store import evaluate
    store = _make_store(tmp_path)
    _set_policy(store, auto_below=1000.0, max_approvers=1)
    # equal to threshold → NOT below → no auto-approve.
    assert evaluate(store, 1000.0).auto_approve is False
    assert evaluate(store, 1500.0).auto_approve is False


def test_evaluate_escalate_at_or_above(tmp_path):
    from services.runtime.governance_policy_store import evaluate
    store = _make_store(tmp_path)
    _set_policy(store, escalation=5000.0, max_approvers=1)
    assert evaluate(store, 5000.0).escalate is True
    assert evaluate(store, 9000.0).escalate is True
    assert evaluate(store, 4999.0).escalate is False


def test_evaluate_escalate_precedence_over_auto(tmp_path):
    from services.runtime.governance_policy_store import evaluate
    store = _make_store(tmp_path)
    # Overlapping/misconfigured bands: auto_below very high, escalation low. A high
    # amount is both "below auto" and "at/above escalation" → escalate must win.
    _set_policy(store, auto_below=100000.0, escalation=5000.0, max_approvers=1)
    eff = evaluate(store, 6000.0)
    assert eff.escalate is True
    assert eff.auto_approve is False  # safety: high amount never auto-approves


def test_evaluate_quorum_is_amount_independent(tmp_path):
    from services.runtime.governance_policy_store import evaluate
    store = _make_store(tmp_path)
    _set_policy(store, max_approvers=3)
    assert evaluate(store, None).required_approvers == 3
    assert evaluate(store, 1.0).required_approvers == 3


def test_evaluate_required_floored_at_one(tmp_path):
    from services.runtime.governance_policy_store import evaluate
    store = _make_store(tmp_path)
    _set_policy(store, max_approvers=0)
    assert evaluate(store, None).required_approvers == 1


def test_evaluate_none_amount_no_thresholds(tmp_path):
    from services.runtime.governance_policy_store import evaluate
    store = _make_store(tmp_path)
    _set_policy(store, auto_below=1000.0, escalation=5000.0, max_approvers=2)
    eff = evaluate(store, None)
    assert eff.auto_approve is False
    assert eff.escalate is False
    assert eff.required_approvers == 2  # quorum still applies


def test_evaluate_zero_thresholds_disable(tmp_path):
    from services.runtime.governance_policy_store import evaluate
    store = _make_store(tmp_path)
    _set_policy(store, auto_below=0.0, escalation=0.0, max_approvers=1)
    eff = evaluate(store, 999999.0)
    assert eff.auto_approve is False
    assert eff.escalate is False


def test_evaluate_store_fault_conservative():
    from services.runtime.governance_policy_store import evaluate

    class _Boom:
        def _conn(self):
            raise RuntimeError("db down")

    eff = evaluate(_Boom(), 10.0)
    assert eff.auto_approve is False
    assert eff.escalate is False
    assert eff.required_approvers == 1
    assert "conservative" in eff.reason


# ── decide_approval quorum ───────────────────────────────────────────────────

def test_quorum_two_distinct_approvers(tmp_path):
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {}, required_approvers=2)

    r1 = store.decide_approval(appr, "approved", decided_by="u1")
    assert r1["terminal"] is False
    assert r1["status"] == "pending"
    assert r1["approvals"] == 1
    assert r1["required"] == 2

    r2 = store.decide_approval(appr, "approved", decided_by="u2")
    assert r2["terminal"] is True
    assert r2["status"] == "approved"
    assert r2["approvals"] == 2


def test_quorum_duplicate_approver_no_double_count(tmp_path):
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {}, required_approvers=2)
    store.decide_approval(appr, "approved", decided_by="u1")
    dup = store.decide_approval(appr, "approved", decided_by="u1")
    assert dup["terminal"] is False
    assert dup["approvals"] == 1  # still 1/2 — no double count
    assert dup["status"] == "pending"


def test_quorum_reject_is_terminal(tmp_path):
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {}, required_approvers=3)
    r = store.decide_approval(appr, "rejected", decided_by="u1", comment="no")
    assert r["terminal"] is True
    assert r["status"] == "rejected"


def test_required_one_first_approve_terminal_backcompat(tmp_path):
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {})  # default required=1
    r = store.decide_approval(appr, "approved", decided_by="u1")
    assert r["terminal"] is True
    assert r["status"] == "approved"
    assert r["required"] == 1


def test_create_approval_persists_quorum_fields(tmp_path):
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {"k": "v"},
                                 required_approvers=2, escalated=True, amount=4200.5)
    got = store.get_approval(appr)
    assert got["required_approvers"] == 2
    assert got["required"] == 2
    assert got["escalated"] is True
    assert got["amount"] == 4200.5
    assert got["approvals"] == 0
    assert got["terminal"] is False
    # list exposes the same augmented shape
    listed = store.list_approvals(run_id=run)
    assert listed[0]["required"] == 2
    assert listed[0]["escalated"] is True


def test_required_floored_in_create(tmp_path):
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {}, required_approvers=0)
    r = store.decide_approval(appr, "approved", decided_by="u1")
    assert r["required"] == 1
    assert r["terminal"] is True


def test_signatures_recorded(tmp_path):
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {}, required_approvers=2)
    store.decide_approval(appr, "approved", decided_by="u1", comment="ok1")
    store.decide_approval(appr, "approved", decided_by="u2", comment="ok2")
    got = store.get_approval(appr)
    sigs = got["signatures"]
    assert len(sigs) == 2
    assert {s["approver"] for s in sigs} == {"u1", "u2"}
    assert all(s["decision"] == "approved" for s in sigs)


def test_decide_unknown_approval_returns_none(tmp_path):
    store = _make_store(tmp_path)
    assert store.decide_approval("appr_nope", "approved", decided_by="u1") is None


def test_redecide_already_approved_is_noop_not_resignal(tmp_path):
    """Re-deciding an ALREADY-terminal approval must be a hard no-op: the
    signal-gating ``terminal`` flag is False (so the run is never resumed twice),
    the row status is unchanged, and no extra signature is appended.

    This is the double-signal race: two concurrent distinct-approver requests on
    an N=1 approval both pass the API's out-of-transaction status pre-check, then
    serialize on the row lock — the first transitions terminal (signals), the
    second sees an already-approved row and must NOT re-signal."""
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {})  # required=1
    first = store.decide_approval(appr, "approved", decided_by="u1")
    assert first["terminal"] is True  # this call transitioned terminal → signal once
    assert first["settled"] is True

    # A second, DISTINCT approver decides the now-approved approval.
    second = store.decide_approval(appr, "approved", decided_by="u2")
    assert second["terminal"] is False  # NOT a second signal
    assert second["settled"] is True
    assert second["status"] == "approved"
    assert second["approvals"] == 1  # u2's vote was NOT counted/appended
    got = store.get_approval(appr)
    assert len(got["signatures"]) == 1  # row untouched


def test_redecide_rejected_then_approve_is_noop(tmp_path):
    """A reject is immediately terminal; a later approve must not re-open it."""
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {}, required_approvers=2)
    rej = store.decide_approval(appr, "rejected", decided_by="u1", comment="no")
    assert rej["terminal"] is True
    later = store.decide_approval(appr, "approved", decided_by="u2")
    assert later["terminal"] is False  # rejected is final; no re-signal
    assert later["status"] == "rejected"
    got = store.get_approval(appr)
    assert got["status"] == "rejected"
    assert len(got["signatures"]) == 1


def test_human_decide_on_auto_approved_is_noop(tmp_path):
    """A policy auto-approve (system:policy, terminal) followed by a stray human
    decide must not re-signal or change the outcome."""
    store = _make_store(tmp_path)
    run = _create_run(store)
    appr = store.create_approval(run, "step", "role", {}, required_approvers=1)
    store.decide_approval(appr, "approved", decided_by="system:policy")
    stray = store.decide_approval(appr, "rejected", decided_by="human1", comment="late")
    assert stray["terminal"] is False
    assert stray["status"] == "approved"  # auto-approve stands
    assert store.get_approval(appr)["status"] == "approved"


def test_api_redecide_terminal_redelivers_signal_no_wedge(api_client, monkeypatch):
    """MR-F / P1-7 (no-wedge): a re-decide of an ALREADY-terminal approval no
    longer hard-409s. The DB decision and the durable Temporal signal are two
    writes that can split — a prior decide can have set the row terminal while the
    follow-up signal failed transiently, wedging the run awaiting a signal it will
    never get. The OLD 409 made that wedge UNRECOVERABLE. Now a re-decide is an
    idempotent SIGNAL RE-DELIVERY: it returns 200 and RE-SENDS the approve signal
    so the operator can unblock the run. (No double-RESUME of the run results,
    because the workflow re-confirms terminal with the store — the single source of
    truth — before resuming, making the duplicate signal a no-op at the consumer.)"""
    from services.api.app import get_store
    store = get_store()
    _seed_wf(store)  # PG flip: satisfy runs_workflow_id_fkey
    run = store.create_run(workflow_id="wf.test", workflow_version="1.0.0",
                           inputs={}, workspace="/tmp/t", initiator="tester")
    appr = store.create_approval(run, "step", "finance.approver", {},
                                 required_approvers=1)
    signalled = {"count": 0}

    async def _fake_signal(topic, payload):
        signalled["count"] += 1

    monkeypatch.setattr("services.api.app.bus.signal", _fake_signal)
    r1 = api_client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                         headers=_hdr("admin.platform"))
    assert r1.status_code == 200
    assert signalled["count"] == 1  # terminal → signalled once
    # Re-decide of the now-terminal approval: returns 200 (NOT a 409 wedge) and
    # re-delivers the terminal signal so a transient-signal-fail run can recover.
    r2 = api_client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                         headers=_hdr("finance.approver"))
    assert r2.status_code == 200, r2.text
    # The re-delivery carries the row's terminal status, NOT this voter's input.
    assert r2.json()["status"] == "approved"
    assert r2.json()["terminal"] is True
    assert signalled["count"] == 2  # re-delivered (idempotent at the workflow)
    # The store row itself was NOT re-flipped / double-counted (no extra signature).
    got = store.get_approval(appr)
    assert got["status"] == "approved"
    assert len(got["signatures"]) == 1


# ── API decide endpoint ──────────────────────────────────────────────────────

@pytest.fixture
def api_client():
    from fastapi.testclient import TestClient
    from services.api.app import app
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed_wf(store, wf_id: str = "wf.test") -> None:
    """Seed the parent ``workflows`` row so the ``runs_workflow_id_fkey`` FK is
    satisfied on the PG-flip lane. The API tests below create runs via the app's
    ``get_store()`` singleton, which is the real PgStore under the flip (PG
    enforces the FK; the legacy SQLite TestStore — used by the _make_store tests in
    this file — did not). Dialect-safe via ``store._exec``; ``ON CONFLICT (id) DO
    NOTHING`` is valid on both dialects; status='active' satisfies the PG CHECK."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
            "ON CONFLICT (id) DO NOTHING",
            (wf_id, wf_id, "published"),
        )


def test_api_partial_approve_no_signal(api_client, monkeypatch):
    from services.api.app import get_store
    store = get_store()
    _seed_wf(store)  # PG flip: satisfy runs_workflow_id_fkey
    run = store.create_run(workflow_id="wf.test", workflow_version="1.0.0",
                           inputs={}, workspace="/tmp/t", initiator="tester")
    appr = store.create_approval(run, "step", "finance.approver", {},
                                 required_approvers=2)

    signalled = {"count": 0}

    async def _fake_signal(topic, payload):
        signalled["count"] += 1

    monkeypatch.setattr("services.api.app.bus.signal", _fake_signal)

    resp = api_client.post(f"/approvals/{appr}/decide",
                           json={"status": "approved"}, headers=_hdr("admin.platform"))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "pending"
    assert body["approvals"] == 1
    assert body["required"] == 2
    assert signalled["count"] == 0  # partial → NO signal


def test_api_terminal_approve_signals(api_client, monkeypatch):
    from services.api.app import get_store
    store = get_store()
    _seed_wf(store)  # PG flip: satisfy runs_workflow_id_fkey
    run = store.create_run(workflow_id="wf.test", workflow_version="1.0.0",
                           inputs={}, workspace="/tmp/t", initiator="tester")
    appr = store.create_approval(run, "step", "finance.approver", {},
                                 required_approvers=2)

    signalled = {"count": 0, "payload": None}

    async def _fake_signal(topic, payload):
        signalled["count"] += 1
        signalled["payload"] = payload

    monkeypatch.setattr("services.api.app.bus.signal", _fake_signal)

    # 1st approver → partial, no signal.
    api_client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_hdr("admin.platform"))
    assert signalled["count"] == 0
    # 2nd DISTINCT approver → terminal → signals.
    resp = api_client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                           headers=_hdr("finance.approver"))
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"
    assert signalled["count"] == 1
    assert signalled["payload"]["terminal"] is True


def test_api_reject_terminal_signals(api_client, monkeypatch):
    from services.api.app import get_store
    store = get_store()
    _seed_wf(store)  # PG flip: satisfy runs_workflow_id_fkey
    run = store.create_run(workflow_id="wf.test", workflow_version="1.0.0",
                           inputs={}, workspace="/tmp/t", initiator="tester")
    appr = store.create_approval(run, "step", "finance.approver", {},
                                 required_approvers=3)
    signalled = {"count": 0}

    async def _fake_signal(topic, payload):
        signalled["count"] += 1

    monkeypatch.setattr("services.api.app.bus.signal", _fake_signal)
    resp = api_client.post(f"/approvals/{appr}/decide",
                           json={"status": "rejected"}, headers=_hdr("admin.platform"))
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "rejected"
    assert signalled["count"] == 1  # reject is terminal → signal


# ── in-process executor enforcement ──────────────────────────────────────────

class _WF:
    approver_role = "finance.approver"


def _approval_step(amount_expr=None, guard=None):
    from services.runtime.dsl import ApprovalBranch, WorkflowStep
    return WorkflowStep(
        id="appr_step", type="approval", approver_role="finance.approver",
        guard=guard, amount_expr=amount_expr, payload={"summary": "do it"},
        on_approve=ApprovalBranch(activity="noop", inputs={"reason": "approved"}),
        on_reject=ApprovalBranch(activity="noop", inputs={"reason": "rejected"}),
    )


def _exec_ctx(store, tmp_path, vars_):
    from services.runtime.executor import Executor, ExecutionContext
    ex = Executor(store=store, workspace_root=str(tmp_path / "ws"))
    run = _create_run(store)
    ctx = ExecutionContext(run_id=run, workspace=Path(tmp_path / "ws"),
                           store=store, inputs={}, vars=dict(vars_),
                           initiator="tester")
    return ex, ctx


def test_executor_auto_approves_below_threshold(tmp_path):
    from services.runtime.executor import RunStatus
    from services.runtime.executor_governance import handle_approval
    store = _make_store(tmp_path)
    _set_policy(store, auto_below=1000.0, max_approvers=1)
    ex, ctx = _exec_ctx(store, tmp_path, {"logic_result": {"total_flagged": 500}})

    res = asyncio.new_event_loop().run_until_complete(
        handle_approval(ex, _WF(),
                        _approval_step(amount_expr="${logic_result.total_flagged}"),
                        ctx, RunStatus))
    assert res["status"] == "approved"
    # the created approval is terminal-approved by system:policy, no human waited.
    appr = store.list_approvals(run_id=ctx.run_id)[0]
    assert appr["status"] == "approved"
    assert appr["decided_by"] == "system:policy"


def test_executor_escalates_above_threshold_requires_human(tmp_path):
    from services.runtime.executor import RunStatus
    from services.runtime.executor_governance import handle_approval
    store = _make_store(tmp_path)
    _set_policy(store, escalation=100.0, max_approvers=1)
    ex, ctx = _exec_ctx(store, tmp_path, {"logic_result": {"total_flagged": 500}})

    async def _drive():
        task = asyncio.ensure_future(
            handle_approval(ex, _WF(),
                            _approval_step(amount_expr="${logic_result.total_flagged}"),
                            ctx, RunStatus))
        for _ in range(50):
            await asyncio.sleep(0)
            if store.list_approvals(run_id=ctx.run_id):
                break
        appr = store.list_approvals(run_id=ctx.run_id)[0]
        assert appr["status"] == "pending"  # still needs a human
        assert appr["escalated"] is True
        from services.runtime.bus import bus
        store.decide_approval(appr["approval_id"], "approved", decided_by="human1")
        await bus.signal(f"approval:{appr['approval_id']}",
                         {"approval_id": appr["approval_id"], "status": "approved",
                          "terminal": True})
        return await task

    res = asyncio.new_event_loop().run_until_complete(_drive())
    assert res["status"] == "approved"


def test_executor_no_amount_normal_human_approval(tmp_path):
    from services.runtime.executor import RunStatus
    from services.runtime.executor_governance import handle_approval
    store = _make_store(tmp_path)
    _set_policy(store, auto_below=1000.0, escalation=2000.0, max_approvers=1)
    ex, ctx = _exec_ctx(store, tmp_path, {})  # no logic_result → amount None

    async def _drive():
        task = asyncio.ensure_future(
            handle_approval(ex, _WF(), _approval_step(), ctx, RunStatus))
        for _ in range(50):
            await asyncio.sleep(0)
            if store.list_approvals(run_id=ctx.run_id):
                break
        appr = store.list_approvals(run_id=ctx.run_id)[0]
        assert appr["status"] == "pending"  # no amount → normal human gate
        assert appr["escalated"] is False
        assert appr["amount"] is None
        from services.runtime.bus import bus
        store.decide_approval(appr["approval_id"], "approved", decided_by="human1")
        await bus.signal(f"approval:{appr['approval_id']}",
                         {"approval_id": appr["approval_id"], "status": "approved",
                          "terminal": True})
        return await task

    res = asyncio.new_event_loop().run_until_complete(_drive())
    assert res["status"] == "approved"
