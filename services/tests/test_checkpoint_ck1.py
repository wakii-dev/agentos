"""tk_b895c72e0a/CK1 — checkpoint-per-step: template flags + advance gating
+ approve flagged phase + watchdog finding. Fixtures dùng chung test_harness."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import anyio

from services.api import harness, harness_watch, orgs
from services.tests.test_harness import client, org_setup  # noqa: F401 — fixtures chung

ORG = "org_test"


def test_template_flags_dung_so_checkpoint_cho_moi_ticket_type() -> None:
    ff = harness_watch.PHASE_TEMPLATES["fullflow"]
    qf = harness_watch.PHASE_TEMPLATES["quickfix"]
    di = harness_watch.PHASE_TEMPLATES["discovery"]
    ck = lambda t: [  # noqa: E731
        ph["key"] for ph in t if ph.get("checkpoint") or ph.get("kind") == "checkpoint"]
    assert ck(ff) == ["shape", "mr", "review"]  # shape[CK] mr[CK] review[CK]
    assert ck(qf) == ["mr"]                      # quickfix ≤1 file: chỉ mr[CK]
    assert ck(di) == ["proposal"]                # discovery: checkpoint cuối


def test_advance_chan_truoc_checkpoint_chua_approved(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Fullflow: shape (flag CK) completed mà chưa approved → build KHÔNG
    dispatch; approved → tick dispatch build."""
    from services.tests.harness_mocks import _mock_expander

    counter: list = []
    _mock_expander(monkeypatch, counter)

    async def fake_wt(_org, _ticket, _repo, _bot=""):
        return "wt_fake"
    monkeypatch.setattr(harness, "_ensure_worktree", fake_wt)
    monkeypatch.setattr(
        harness_watch, "_ro_rows",
        lambda *_a, **_k: [],  # không task live nào ngoài fake_tasks dưới
    )
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "T-CK", "spec": "s",
        "repos": ["agentos"], "botId": "sess_bot1"})
    assert r.status_code == 200, r.text
    ticket_id = r.json()["ticketId"]
    root = r.json()["rootTaskId"]

    # Fake DAG: shape completed, build ready — chưa approved
    live = {
        f"{ticket_id}/shape": "completed",
        f"{ticket_id}/build": "ready",
        f"{ticket_id}/quality_gate": "pending",
        f"{ticket_id}/mr": "pending",
        f"{ticket_id}/review": "pending",
    }
    rows = [
        {"id": f"task_{i}", "parent_id": root, "status": st,
         "task_title": k}  # k đã là full title (prefix trong live keys)
        for i, (k, st) in enumerate(live.items())
    ]
    dispatched: list[str] = []

    async def fake_tasks(_run_id):
        return rows

    async def fake_mutate(method, params):
        if method == "orchestration.dispatch":
            dispatched.append(params["task"])
        return {}

    monkeypatch.setattr(harness_watch, "_fetch_run_tasks", fake_tasks)
    monkeypatch.setattr(harness_watch, "_mutate", fake_mutate)

    anyio.run(harness_watch._sync_ticket_statuses)
    assert dispatched == []  # CK1: shape[CK] chưa approved → build bị chặn

    # Owner approve shape — record gate_decision decided_by người thật
    # (endpoint approve có test riêng trong test_harness; ở đây test gating)
    harness_watch.record_gate_decision(
        f"{ticket_id}/shape", ticket_id, "owner@x", "approved", "ok")
    print("t-approve")
    dbg = harness_watch._rows(
        "SELECT gate_id, action FROM gate_decisions WHERE ticket_id=%s", (ticket_id,))
    assert dbg and dbg[0]["gate_id"].endswith("/shape")
    anyio.run(harness_watch._sync_ticket_statuses)
    assert len(dispatched) == 1  # approved → build dispatch


def test_checkpoint_waiting_finding(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Flagged phase completed chưa approved → finding checkpoint_waiting
    (GatesBar Chờ-bạn); approved rồi → hết finding."""
    orgs._exec(
        "INSERT INTO tickets (id, org_id, route, title, status, worktree_id, "
        "root_task_id, created_by) VALUES (%s,%s,'fullflow','T','running','wt','task_r','o@x')",
        ("tk_ck_wait", org_setup),
    )
    orgs._exec("INSERT INTO ticket_repos (ticket_id, repo) VALUES ('tk_ck_wait','agentos')")
    live = [
        {"id": "t1", "status": "completed", "task_title": "tk_ck_wait/shape"},
        {"id": "t2", "status": "ready", "task_title": "tk_ck_wait/build"},
    ]
    monkeypatch.setattr(harness_watch, "_ro_rows", lambda *_a, **_k: live)
    monkeypatch.setattr(harness_watch, "_team_chat_db", lambda: None)

    findings = harness_watch.watchdog_findings()
    hits = [f for f in findings if f["kind"] == "checkpoint_waiting"]
    assert len(hits) == 1 and hits[0]["phase"] == "shape"
    assert "SLA 4h" in hits[0]["message"]

    harness_watch.record_gate_decision("tk_ck_wait/shape", "tk_ck_wait", "owner@x", "approved", "ok")
    findings = harness_watch.watchdog_findings()
    assert not [f for f in findings if f["kind"] == "checkpoint_waiting"]
