"""tk_e2ce960988 — Platform 3 lớp: L1 idempotent/cancel guard/reconcile,
L2 playbook rules, L3 INV post_approval_stall + context_suffix."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import time

import anyio
from fastapi.testclient import TestClient  # noqa: F401 — runtime dùng qua fixtures
import pytest

from services.api import harness, harness_expand, harness_invariants, harness_staffing, harness_watch, orgs
from services.tests.test_harness import client, org_setup  # noqa: F401 — fixtures chung


def test_l11_create_trung_title_tra_existing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    from services.tests.harness_mocks import _mock_expander

    counter: list = []
    _mock_expander(monkeypatch, counter)
    r1 = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Unique T 1", "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"]})
    assert r1.status_code == 200, r1.text
    r2 = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "unique t 1", "spec": "s2\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"]})
    assert r2.status_code == 200, r2.text
    assert r2.json().get("existed") is True
    assert r2.json()["ticketId"] == r1.json()["ticketId"]  # cùng ticket, không tạo mới


def test_l12_cancel_reason_bat_buoc_va_room_guard(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    from services.api import harness_watch

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE rooms (id TEXT PRIMARY KEY, status TEXT DEFAULT 'open')")
    con.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT, "
        "sender TEXT, role TEXT, kind TEXT, payload TEXT, ts INTEGER)")
    now = int(time.time() * 1000)
    con.execute("INSERT INTO rooms (id, status) VALUES ('epic-tk_cx', 'open')")
    con.execute(
        "INSERT INTO messages (room, sender, role, kind, payload, ts) "
        "VALUES ('epic-tk_cx', 'w', 'worker', 'text', '{}', ?)", (now,))
    con.commit()
    con.close()
    monkeypatch.setattr(harness_watch, "_team_chat_db", lambda: db)
    monkeypatch.setattr(harness, "_team_chat_db", lambda: db)  # binding trong harness.py
    monkeypatch.setattr(harness_expand, "_team_chat_db", lambda: db)  # binding guard L1.2
    monkeypatch.setattr(harness_watch, "_ro_rows", lambda *_a, **_k: [])

    orgs._exec(
        "INSERT INTO tickets (id, org_id, route, title, status, worktree_id, "
        "root_task_id, created_by) VALUES (%s,%s,'quickfix','T','running',"
        "'wt_x','task_x','m@x.local')",
        ("tk_cx", org_setup),
    )

    # thiếu reason → 422
    r0 = client.post("/harness/tickets/tk_cx/cancel", json={})
    assert r0.status_code == 422
    # room có tin mới <10ph → 409 gợi ý force
    r1 = client.post("/harness/tickets/tk_cx/cancel", json={"reason": "r"})
    assert r1.status_code == 409, r1.text
    assert "force" in r1.json()["detail"]
    # force → cancel + gate_decisions audit
    r2 = client.post("/harness/tickets/tk_cx/cancel",
                     json={"reason": "chắc chắn hủy", "force": True})
    assert r2.status_code == 200, r2.text
    row = orgs._rows(
        "SELECT decided_by, action FROM gate_decisions WHERE gate_id='tk_cx/cancel' LIMIT 1")
    assert row and row[0]["action"] == "cancelled"


def test_l13_reconcile_shell_ticket(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shell ticket (rootTaskId None) — adopt root + tạo phase thiếu."""
    ticket = {"id": "tk_shell", "org_id": "org_x", "route": "quickfix",
              "status": "running", "root_task_id": None, "title": "Shell"}
    root = {"id": "task_root", "parent_id": None,
            "task_title": "TICKET tk_shell: Shell", "status": "completed",
            "spec": "[TICKET:tk_shell] spec\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban"}
    tasks = [root]  # chưa có phase nào
    created: list[dict] = []

    async def fake_fetch(_run):
        return tasks

    async def fake_mutate(method, params):
        if method == "orchestration.taskCreate":  # naming-ignore: tên method/key RPC của orca
            created.append(params)
            tasks.append({"id": f"task_new{len(created)}", "parent_id": "task_root",
                          "task_title": params["taskTitle"], "status": "ready"})
        return {}

    execs: list[tuple] = []
    monkeypatch.setattr(harness_expand, "_fetch_run_tasks", fake_fetch)
    monkeypatch.setattr(harness_expand, "_mutate", fake_mutate)
    async def fake_identity():
        return "term_portal"
    monkeypatch.setattr(harness_expand, "_portal_identity", fake_identity)
    monkeypatch.setattr(harness_expand, "_exec", lambda sql, args: execs.append((sql, args)))

    repaired = anyio.run(harness_expand.reconcile_shell_tickets, [ticket])

    assert repaired and repaired[0]["action"].startswith("recreated")
    assert len(created) == 2  # quickfix: fix + mr
    assert any("tk_shell/fix" in c["taskTitle"] for c in created)


def test_l3_post_approval_stall(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """Approved mà room im >15ph → finding post_approval_stall kèm context."""
    from services.api import harness_watch

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE rooms (id TEXT PRIMARY KEY, status TEXT DEFAULT 'open')")
    con.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT, "
        "sender TEXT, role TEXT, kind TEXT, payload TEXT, ts INTEGER)")
    now = int(time.time() * 1000)
    con.execute("INSERT INTO rooms (id, status) VALUES ('epic-tk_stall3', 'open')")
    con.execute(
        "INSERT INTO messages (room, sender, role, kind, payload, ts) VALUES "
        "('epic-tk_stall3','w','worker','DONE','{\"text\":\"[DONE] mr xong\"}', ?)",
        (now - 20 * 60_000,))
    con.commit()
    con.close()
    monkeypatch.setattr(harness_watch, "_team_chat_db", lambda: db)
    monkeypatch.setattr(harness, "_team_chat_db", lambda: db)  # binding trong harness.py
    monkeypatch.setattr(harness_expand, "_team_chat_db", lambda: db)  # binding guard L1.2
    monkeypatch.setattr(harness_staffing, "_team_chat_db", lambda: db)  # binding L3
    monkeypatch.setattr(harness_watch, "_ro_rows",
                        lambda db, sql, args=(): (
                            [{"room": "epic-tk_stall3", "ts": now - 20 * 60_000}]
                            if "GROUP BY room" in sql else []))
    orgs._exec(
        "INSERT INTO tickets (id, org_id, route, title, status, worktree_id, "
        "root_task_id, created_by) VALUES (%s,%s,'fullflow','T','running',"
        "'wt_s3','task_s3','owner@x')",
        ("tk_stall3", org_setup),
    )
    orgs._exec("INSERT INTO ticket_repos (ticket_id, repo) VALUES ('tk_stall3','agentos')")
    harness_watch.record_gate_decision(
        "tk_stall3/mr", "tk_stall3", "owner@x", "approved", "ok")
    orgs._exec(
        "UPDATE gate_decisions SET created_at = now() - interval '20 minutes' "
        "WHERE gate_id='tk_stall3/mr'")

    findings = harness_watch.watchdog_findings()
    hits = [f for f in findings if f["kind"] == "post_approval_stall"]
    assert len(hits) == 1, findings
    assert "15 phút" in hits[0]["message"]
    assert "[DONE]" in hits[0]["message"]  # context_suffix đủ ngữ cảnh


def test_l2_playbook_rules_co_ver_9_phases() -> None:
    d = json.load(open("services/api/harness_playbooks.json"))
    n = sum(1 for r in ("fullflow", "quickfix", "discovery")
            for prompt in d[r].values() if "CONTRACT tk_e2ce960988" in prompt)
    assert n == 9  # mọi phase đều có 3 rule L2


def test_l1_backfill_external_gate_approvals(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """(L1 amendment OWNER 08:51) resolve gate ngoài portal → backfill
    gate_decisions decided_by người thật; idempotent không nhân bản."""
    import sqlite3
    import time as _time

    from services.api import harness_staffing

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE events (kind TEXT, payload TEXT, ts INTEGER)")
    ts = int(_time.time() * 1000)
    payload = json.dumps({"gateId": "pg-1a2b009f926-a73793", "actor": "captain"})
    con.execute("INSERT INTO events (kind, payload, ts) VALUES ('plan.approved', ?, ?)",
                (payload, ts))
    con.commit()
    con.close()
    monkeypatch.setattr(harness_staffing, "_team_chat_db", lambda: db)
    monkeypatch.setattr(harness_watch, "_team_chat_db", lambda: db)

    from services.api.harness_invariants import backfill_external_gate_approvals
    out = backfill_external_gate_approvals(db)
    assert out and out[0]["gate_id"] == "pg-1a2b009f926-a73793"
    assert out[0]["decided_by"] == "captain"
    # idempotent: lần 2 không nhân bản
    assert backfill_external_gate_approvals(db) == []
    rows = orgs._rows(
        "SELECT decided_by, action FROM gate_decisions "
        "WHERE gate_id='pg-1a2b009f926-a73793' LIMIT 1")
    assert rows and rows[0]["action"] == "approved"
    assert rows[0]["decided_by"] == "captain"
