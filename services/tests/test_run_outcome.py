"""AD-S5-4 (OQ-G3): a run rejected at an approval ends ``succeeded`` with the business
``outcome = rejected`` (+ which approval, by whom, why) — written by the ONE run-status
writer (``Store.set_run_status``) of both engines, surfaced by the v2 run view.

Red when reverted: without ``run_outcome`` the run row has no outcome and the golden
assertion ``run.outcome == rejected`` (INC-14.1, HR-12) cannot be observed.
"""
from __future__ import annotations

import pytest

from services.runtime.run_outcome import derive_outcome


def _seed_run(store, wf_id: str) -> str:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                    "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))
    return store.create_run(workflow_id=wf_id, workflow_version="", inputs={},
                            workspace="", initiator="user:requester")


def _outcome(store, run_id: str) -> tuple:
    with store._conn() as c:
        row = store._fetchone(c, "SELECT status, outcome, outcome_detail FROM runs "
                              "WHERE run_id = %s", (run_id,))
    return row["status"], row["outcome"], row["outcome_detail"]


def test_a_rejected_approval_ends_succeeded_with_outcome_rejected(pg_store):
    run_id = _seed_run(pg_store, "wf_outcome_rejected")
    appr = pg_store.create_approval(run_id, "s02_approval", "hr.approver", {})
    pg_store.decide_approval(appr, "rejected", "hr.approver", "Thiếu chứng từ")
    pg_store.set_run_status(run_id, "succeeded", outputs={"s02_approval": {
        "status": "rejected"}})
    status, outcome, detail = _outcome(pg_store, run_id)
    assert (status, outcome) == ("succeeded", "rejected")
    assert detail["approval_id"] == appr and detail["step_id"] == "s02_approval"
    assert detail["decided_by"] == "hr.approver" and detail["reason"] == "Thiếu chứng từ"
    assert detail["decided_at"]


def test_an_approved_run_is_completed_and_a_failed_run_has_no_outcome(pg_store):
    ok = _seed_run(pg_store, "wf_outcome_ok")
    appr = pg_store.create_approval(ok, "s02_approval", "hr.approver", {})
    pg_store.decide_approval(appr, "approved", "hr.approver", None)
    pg_store.set_run_status(ok, "succeeded", outputs={})
    assert _outcome(pg_store, ok)[1:] == ("completed", None)
    bad = _seed_run(pg_store, "wf_outcome_failed")
    pg_store.set_run_status(bad, "failed", error="boom")
    assert _outcome(pg_store, bad)[1] is None


def test_the_governance_marker_is_a_rejection_too():
    outcome, detail = derive_outcome(None, {"rejected_step": "s03", "reason":
                                            "governance_rejected"})
    assert outcome == "rejected"
    assert detail["step_id"] == "s03" and detail["reason"] == "governance_rejected"
    assert derive_outcome(None, {"s01": {}}) == ("completed", None)


@pytest.mark.parametrize("outcome", ["rejected", "completed", None])
def test_the_v2_run_view_surfaces_the_outcome(outcome):
    from services.api._v2_shapes import run_detail

    detail = {"step_id": "s02_approval", "decided_by": "hr.approver"} if outcome else None
    view = run_detail({"run_id": "r1", "status": "succeeded", "outcome": outcome,
                       "outcome_detail": detail}, [])
    assert view["outcome"] == outcome and view["outcome_detail"] == detail


def test_the_decider_display_name_is_frozen_at_signing_and_surfaced(pg_store):
    """The card shows WHO decided (account display name), not the required role."""
    run_id = _seed_run(pg_store, "wf_decider_name")
    appr = pg_store.create_approval(run_id, "s02_approval", "hr.approver", {})
    pg_store.decide_approval(appr, "rejected", "approver.a", "Sai số liệu",
                             decided_by_name="Nguyen Van A")
    view = pg_store.get_approval(appr)
    assert view["decided_by"] == "approver.a" and view["decided_by_name"] == "Nguyen Van A"
    assert view["signatures"][-1]["name"] == "Nguyen Van A"
    assert pg_store.list_approvals(run_id=run_id)[0]["decided_by_name"] == "Nguyen Van A"
    pg_store.set_run_status(run_id, "succeeded", outputs={})
    assert _outcome(pg_store, run_id)[2]["decided_by_name"] == "Nguyen Van A"


def test_a_legacy_signature_without_name_falls_back_to_none():
    from services.runtime.approval_decider import decider_name

    sigs = [{"approver": "a", "decision": "approved"},
            {"approver": "b", "name": " B Name ", "decision": "rejected"}]
    assert decider_name(sigs, "a") is None
    assert decider_name(sigs, "b") == "B Name"
    assert decider_name(sigs, None) is None and decider_name(None, "b") is None
