"""bot_detail — gates feed + tasks per bot + chat history (đọc live orca)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_mod, auth_routes
from services.api import bot_detail, company_gates
from services.api.auth_local import hash_password


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    auth_routes._login_attempts.clear()
    # orchestration.db giả: 1 pending gate + dispatch ghép bot
    orch = tmp_path / "orchestration.db"
    con = __import__("sqlite3").connect(orch)
    con.executescript(
        """
        CREATE TABLE decision_gates (id TEXT, task_id TEXT, question TEXT,
          options TEXT DEFAULT '[]', status TEXT, created_at TEXT);
        INSERT INTO decision_gates VALUES ('g1','t1','Duyệt plan?','["ok","no"]','pending','2026-12-22');
        CREATE TABLE runs (id TEXT);
        INSERT INTO runs VALUES ('r1');
        CREATE TABLE dispatch_contexts (task_id TEXT, run_id TEXT,
          assignee_orca_session_id TEXT, status TEXT,
          dispatched_at TEXT, completed_at TEXT, last_failure TEXT);
        INSERT INTO dispatch_contexts (task_id, run_id, assignee_orca_session_id, status) VALUES ('t1','r1','d1','dispatched');
        """
    )
    con.commit()
    con.close()
    monkeypatch.setenv("ORCA_ORCHESTRATION_DB", str(orch))
    monkeypatch.delenv("ORCA_SESSION_DOMAIN_DB", raising=False)

    async def fake_gates() -> list[dict]:
        return [
            {
                "gateId": "g1",
                "runId": "r1",
                "taskId": "t1",
                "question": "Duyệt plan?",
                "options": ["ok", "no"],
                "createdAt": "2026-12-22",
            }
        ]

    async def fake_tasks(run_id: str) -> list[dict]:
        assert run_id == "r1"
        return [
            {
                "id": "t1",
                "spec": "spec dài\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
                "task_title": "Item 42",
                "status": "dispatched",
                "deps": "[]",
                "result": None,
            }
        ]

    async def fake_agents(method, params=None, **kw):  # naming-ignore: tên method/key RPC của orca
        assert method == "agent.list"  # naming-ignore: tên method/key RPC của orca
        return {
            "agents": [  # naming-ignore: tên method/key RPC của orca
                {
                    "orcaSessionId": "d1",
                    "title": "Dev",
                    "agent": "claude",  # naming-ignore: tên method/key RPC của orca
                    "kind": "chat",
                    "state": "working",
                }
            ]
        }

    monkeypatch.setattr(company_gates, "_fetch_gates", fake_gates)
    monkeypatch.setattr(bot_detail, "_fetch_run_tasks", fake_tasks)
    monkeypatch.setattr(bot_detail.get_client(), "call", fake_agents)  # naming-ignore: tên method/key RPC của orca

    fetched = {
        "email": "m@x.local",
        "password_hash": hash_password("pw"),
        "display_name": "m",
        "role": "member",
    }
    monkeypatch.setattr(
        auth_routes, "_fetch_user", lambda email: fetched if email == "m@x.local" else None
    )
    c = TestClient(app_mod.app)
    r = c.post("/auth/login", json={"email": "m@x.local", "password": "pw"})
    assert r.status_code == 200, r.text
    return c


def test_gates_ghép_bot(client: TestClient) -> None:
    body = client.get("/company/gates").json()
    assert body["count"] == 1
    g = body["gates"][0]
    assert g["gateId"] == "g1"
    assert g["botId"] == "d1"  # dispatch_contexts ghép
    assert g["botName"] == "Dev"  # agent.list title  # naming-ignore: tên method/key RPC của orca


def test_tasks_theo_bot(client: TestClient) -> None:
    body = client.get("/bots/d1/tasks").json()
    assert len(body["tasks"]) == 1
    t = body["tasks"][0]
    assert t["taskId"] == "t1"
    assert t["title"] == "Item 42"
    assert t["dispatchStatus"] == "dispatched"


def test_tasks_bot_không_có_dispatch(client: TestClient) -> None:
    body = client.get("/bots/khong-ton-tai/tasks").json()
    assert body["tasks"] == []


def test_history_401_khi_chưa_đăng_nhập() -> None:
    c = TestClient(app_mod.app)
    assert c.get("/bots/d1/chat/history").status_code == 401
    assert c.get("/company/gates").status_code == 401


def test_history_parse_transcript(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # session domain giả → native id → transcript giả
    sd = tmp_path / "agent-session-domain.db"  # naming-ignore: tên method/key RPC của orca
    con = __import__("sqlite3").connect(sd)
    con.execute("CREATE TABLE agent_session_records (session_id TEXT, record_json TEXT)")  # naming-ignore: tên method/key RPC của orca
    record = json.dumps(
        {
            "providerHandleChain": [
                {"handle": {"sessionId": "native-1"}},
                {"handle": {"sessionId": "native-2"}},
            ]
        }
    )
    con.execute("INSERT INTO agent_session_records VALUES ('d1', ?)", (record,))  # naming-ignore: tên method/key RPC của orca
    con.commit()
    con.close()
    proj = tmp_path / "projects" / "bots-x"
    proj.mkdir(parents=True)
    rows = [
        {"type": "user", "message": {"content": "chào bot"}, "timestamp": "2026-12-22T01:00:00Z"},
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "nhận được"},
                    {"type": "tool_use", "name": "Bash"},
                ]
            },
            "timestamp": "2026-12-22T01:00:01Z",
        },
        {
            "type": "user",
            "isMeta": True,
            "message": {"content": "meta noise"},
            "timestamp": "2026-12-22T01:00:02Z",
        },
        {"type": "system", "message": {"content": "noise"}, "timestamp": "2026-12-22T01:00:03Z"},
    ]
    (proj / "native-1.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    monkeypatch.setenv("ORCA_SESSION_DOMAIN_DB", str(sd))
    monkeypatch.setenv("CLAUDE_PROJECTS_DIR", str(tmp_path / "projects"))
    c = TestClient(app_mod.app)
    auth_routes._login_attempts.clear()
    fetched = {
        "email": "m@x.local",
        "password_hash": hash_password("pw"),
        "display_name": "m",
        "role": "member",
    }
    monkeypatch.setattr(
        auth_routes, "_fetch_user", lambda email: fetched if email == "m@x.local" else None
    )
    assert c.post("/auth/login", json={"email": "m@x.local", "password": "pw"}).status_code == 200
    body = c.get("/bots/d1/chat/history").json()
    assert body["provider"] == "claude"
    msgs = body["messages"]
    assert [m["who"] for m in msgs] == ["me", "worker"]
    assert msgs[0]["text"] == "chào bot"
    assert msgs[1]["text"] == "nhận được"  # tool_use block bị lọc


@pytest.fixture()
def admin_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: TestClient) -> TestClient:
    """Client đăng nhập admin (gate.approve chỉ admin)."""
    import sqlite3 as sq
    orch = bot_detail._orchestration_db()
    con = sq.connect(orch)
    con.execute("CREATE TABLE IF NOT EXISTS decision_gates (id TEXT, task_id TEXT, question TEXT)")
    try:
        con.execute("ALTER TABLE decision_gates ADD COLUMN run_id TEXT DEFAULT 'r1'")
    except sq.OperationalError:
        pass  # cột đã có từ fixture client
    con.execute("INSERT INTO decision_gates (id, task_id, question) VALUES ('g1','t1','Duyệt?')")
    con.commit(); con.close()
    auth_routes._login_attempts.clear()
    fetched = {"email": "a@x.local", "password_hash": hash_password("pw"),
               "display_name": "a", "role": "admin"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "a@x.local" else None)
    r = client.post("/auth/login", json={"email": "a@x.local", "password": "pw"})
    assert r.status_code == 200, r.text
    return client


def test_resolve_direct_term_handle(admin_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Coordinator terminal → gateResolve trực tiếp với from + run + envelope."""
    calls: list[tuple[str, dict, dict | None]] = []

    async def fake_mutate(method: str, params: dict) -> dict:
        calls.append((method, params, None))
        return {}

    async def fake_gates_public() -> list[dict]:
        return []

    async def fake_call(method, params=None, **kw):
        # gateList RPC xác nhận gate còn pending
        assert method == "orchestration.gateList"
        return {"gates": [{"id": "g1", "status": "pending"}]}

    monkeypatch.setattr(company_gates, "_mutate", fake_mutate)
    monkeypatch.setattr(company_gates.get_client(), "call", fake_call)
    # run_coordinator_handles vào db giả
    import sqlite3 as sq
    orch = bot_detail._orchestration_db()
    con = sq.connect(orch)
    con.execute("CREATE TABLE IF NOT EXISTS run_coordinator_handles "
                "(run_id TEXT, terminal_handle TEXT, first_bound_at TEXT)")
    con.execute("INSERT INTO run_coordinator_handles VALUES ('r1','term_abc','2026-12-22')")
    con.commit(); con.close()

    r = admin_client.post("/company/gates/g1/resolve", json={"resolution": "approve"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "direct"
    assert calls[0][0] == "orchestration.gateResolve"
    assert calls[0][1]["from"] == "term_abc"
    assert calls[0][1]["run"] == "r1"


def test_resolve_relay_qua_chat(admin_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Coordinator chat session → portal nhắn bot tự resolve (orca cấm nêu tên chat)."""
    sent: list[dict] = []

    async def fake_relay(session_id, gate_id, question, resolution):
        sent.append({"session": session_id, "gate": gate_id, "res": resolution})

    async def fake_call(method, params=None, **kw):
        return {"gates": [{"id": "g1", "status": "pending"}]}

    monkeypatch.setattr(company_gates, "_relay_via_chat", fake_relay)
    monkeypatch.setattr(bot_detail.get_client(), "call", fake_call)
    import sqlite3 as sq
    orch = bot_detail._orchestration_db()
    con = sq.connect(orch)
    con.execute("CREATE TABLE IF NOT EXISTS run_coordinator_handles "
                "(run_id TEXT, terminal_handle TEXT, first_bound_at TEXT)")
    con.execute("INSERT INTO run_coordinator_handles VALUES "
                "('r1','orca_session_id:bot-xyz','2026-12-22')")
    con.commit(); con.close()

    r = admin_client.post("/company/gates/g1/resolve", json={"resolution": "approve"})
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "relayed"
    assert sent[0]["session"] == "bot-xyz"


def test_resolve_403_member(client: TestClient) -> None:
    """gate.approve chỉ admin — member bị 403."""
    r = client.post("/company/gates/g1/resolve", json={"resolution": "approve"})
    assert r.status_code == 403


def test_resolve_404_gate_lạ(admin_client: TestClient) -> None:
    r = admin_client.post("/company/gates/khong-ton-tai/resolve", json={"resolution": "ok"})
    assert r.status_code == 404


def test_dispatch_task_direct(admin_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Giao việc: runUse + taskCreate với deps JSON-string (đúng luật orca)."""
    calls: list[tuple[str, dict]] = []

    async def fake_mutate(method: str, params: dict) -> dict:
        calls.append((method, params))
        if method == "orchestration.taskCreate":
            return {"task": {"id": "task_new", "task_title": "Việc mới",
                             "status": "pending", "run_id": "r1"}}
        return {}

    monkeypatch.setattr(bot_detail, "_mutate", fake_mutate)

    async def fake_identity() -> str:
        return "term_portal"

    monkeypatch.setattr(bot_detail, "_portal_identity", fake_identity)

    r = admin_client.post("/company/tasks",
                          json={"spec": "làm việc X\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "title": "Việc mới",
                                "deps": ["task_a", "task_b"], "runId": "r1"})
    assert r.status_code == 200, r.text
    body = r.json()["task"]
    assert body["taskId"] == "task_new"
    methods = [m for m, _ in calls]
    assert methods == ["orchestration.runUse", "orchestration.taskCreate"]
    create = calls[1][1]
    assert create["callerTerminalHandle"] == "term_portal"
    assert create["deps"] == '["task_a", "task_b"]'  # server yêu cầu JSON string


def test_dispatch_422_không_spec(admin_client: TestClient) -> None:
    r = admin_client.post("/company/tasks", json={"title": "x"})
    assert r.status_code == 422


def test_dispatch_401_chưa_đăng_nhập() -> None:
    c = TestClient(app_mod.app)
    assert c.post("/company/tasks", json={"spec": "x\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban"}).status_code == 401


def test_dispatch_gán_bot_dung_dispatch(admin_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Giao việc kèm botId → taskCreate rồi orchestration.dispatch to=orca_session_id."""
    calls: list[tuple[str, dict]] = []

    async def fake_mutate(method: str, params: dict) -> dict:
        calls.append((method, params))
        if method == "orchestration.taskCreate":
            return {"task": {"id": "task_new2", "task_title": "Việc cho bot",
                             "status": "pending", "run_id": "r1"}}
        return {}

    async def fake_call(method, params=None, **kw):
        assert method == "agent.list"  # naming-ignore: tên method/key RPC của orca
        return {"agents": [{"orcaSessionId": "d1", "title": "Dev", "kind": "chat"}]}  # naming-ignore: tên method/key RPC của orca

    monkeypatch.setattr(bot_detail, "_mutate", fake_mutate)
    monkeypatch.setattr(bot_detail.get_client(), "call", fake_call)

    async def fake_identity() -> str:
        return "term_portal"

    monkeypatch.setattr(bot_detail, "_portal_identity", fake_identity)

    r = admin_client.post("/company/tasks",
                          json={"spec": "việc của Dev\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "runId": "r1", "botId": "d1"})
    assert r.status_code == 200, r.text
    assert r.json()["task"]["dispatched"] is True
    methods = [m for m, _ in calls]
    assert methods == ["orchestration.runUse", "orchestration.taskCreate", "orchestration.dispatch"]
    disp = calls[2][1]
    assert disp["to"] == "orca_session_id:d1"
    assert disp["task"] == "task_new2"


def test_dispatch_bot_lạ_404(admin_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """botId không có trong agent.list → 404, không đụng tới session người khác."""  # naming-ignore: tên RPC của orca
    async def fake_call(method, params=None, **kw):
        return {"agents": [{"orcaSessionId": "d1", "title": "Dev", "kind": "chat"}]}  # naming-ignore: tên method/key RPC của orca

    monkeypatch.setattr(bot_detail.get_client(), "call", fake_call)
    r = admin_client.post("/company/tasks",
                          json={"spec": "x\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "runId": "r1", "botId": "khong-ton-tai"})
    assert r.status_code == 404


def _mk_tc_db(tmp_path: Path) -> Path:
    """team-chat.db giả với 1 plan-gate pending."""
    import sqlite3

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE gates (id TEXT PRIMARY KEY, kind TEXT DEFAULT 'plan',
          worktree TEXT, status TEXT DEFAULT 'pending', plan TEXT,
          created_at INTEGER, resolved_at INTEGER);
        INSERT INTO gates (id, kind, worktree, status, plan, created_at)
          VALUES ('pg1','plan','/wt/repo','pending','[TICKET:tk_abc123def4] sua title button', 123);
        """
    )
    con.commit()
    con.close()
    return db


def test_gates_gom_plan_gate_pending(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B chốt portal là nơi điều hành duy nhất — plan-gate bot phải hiện 'Cần bạn'."""
    db = _mk_tc_db(tmp_path)
    monkeypatch.setattr(company_gates, "_team_chat_db", lambda: db)
    r = client.get("/company/gates")
    assert r.status_code == 200, r.text
    pg = next(g for g in r.json()["gates"] if g["gateId"] == "pg1")
    assert pg["kind"] == "plan"
    assert pg["options"] == ["Duyệt"]
    assert "[PLAN] /wt/repo" in pg["question"]
    assert pg["runId"] is None


def test_resolve_plan_gate_duyệt_ghi_audit(
    admin_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    from services.api import orgs

    db = _mk_tc_db(tmp_path)
    monkeypatch.setattr(company_gates, "_team_chat_db", lambda: db)
    calls: list = []

    async def fake_bin(worktree: str) -> None:
        calls.append(worktree)
        # mô phỏng effect team-orch: bin tự ghi approved vào gates Wakii
        import sqlite3
        con = sqlite3.connect(db)
        con.execute("UPDATE gates SET status='approved' WHERE id='pg1'")
        con.commit()
        con.close()

    monkeypatch.setattr(company_gates, "_resolve_via_team_orch", fake_bin)
    r = admin_client.post("/company/gates/pg1/resolve", json={"resolution": "Duyệt"})
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "plan-gate"
    # (tk_b81ffb666d/F1) approve phải đi qua bin team-orch, đúng worktree của gate
    assert calls == ["/wt/repo"]

    con = sqlite3.connect(db)
    row = con.execute("SELECT status FROM gates WHERE id='pg1'").fetchone()
    con.close()
    assert row[0] == "approved"

    # audit: confirmed_by người thật (B chốt)
    rows = orgs._rows(
        "SELECT decided_by, action, ticket_id FROM gate_decisions WHERE gate_id='pg1'")
    assert rows and rows[0]["decided_by"] == "a@x.local"
    assert rows[0]["action"] == "Duyệt"
    assert rows[0]["ticket_id"] == "tk_abc123def4"  # trích từ [TICKET:...] trong plan


def test_resolve_plan_gate_wake_bot(
    admin_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Duyệt plan-gate phải wake bot ticket (bot done/idle không tự dậy — live tk_b98d8e286e)."""
    db = _mk_tc_db(tmp_path)
    monkeypatch.setattr(company_gates, "_team_chat_db", lambda: db)
    from services.api import orgs

    monkeypatch.setattr(orgs, "_rows", lambda q, p: [{"bot_id": "bot-1"}])
    sent: list[tuple[str, dict]] = []

    async def fake_mutate(method: str, params: dict) -> None:
        sent.append((method, params))

    monkeypatch.setattr(company_gates, "_mutate", fake_mutate)

    async def fake_bin(worktree: str) -> None:
        pass  # (tk_b81ffb666d/F1) approve qua seam — test không spawn bin thật

    monkeypatch.setattr(company_gates, "_resolve_via_team_orch", fake_bin)
    r = admin_client.post("/company/gates/pg1/resolve", json={"resolution": "Duyệt"})
    assert r.status_code == 200, r.text
    assert r.json()["wakeBotId"] == "bot-1"
    assert sent and sent[0][0] == "agent.send" and sent[0][1]["id"] == "bot-1"  # naming-ignore: tên method/key RPC của orca
    assert "ĐÃ DUYỆT" in sent[0][1]["text"]
    assert "tk_abc123def4" in sent[0][1]["text"]


def test_resolve_plan_gate_từ_chối_rejected(
    admin_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Từ chối plan-gate phải ghi 'rejected' (không mở lane ghi của bot) + wake BỊ TỪ CHỐI."""
    db = _mk_tc_db(tmp_path)
    monkeypatch.setattr(company_gates, "_team_chat_db", lambda: db)
    from services.api import orgs

    monkeypatch.setattr(orgs, "_rows", lambda q, p: [{"bot_id": "bot-1"}])
    sent: list[tuple[str, dict]] = []

    async def fake_mutate(method: str, params: dict) -> None:
        sent.append((method, params))

    monkeypatch.setattr(company_gates, "_mutate", fake_mutate)
    r = admin_client.post("/company/gates/pg1/resolve", json={"resolution": "Từ chối"})
    assert r.status_code == 200, r.text
    import sqlite3

    con = sqlite3.connect(db)
    row = con.execute("SELECT status FROM gates WHERE id='pg1'").fetchone()
    con.close()
    assert row[0] == "rejected"
    assert sent and "BỊ TỪ CHỐI" in sent[0][1]["text"]


def test_resolve_plan_gate_reject_giữ_sql(
    admin_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(tk_b81ffb666d/F1) reject không gọi team-orch (bin chỉ có approve) — SQL rejected."""
    import sqlite3

    db = _mk_tc_db(tmp_path)
    monkeypatch.setattr(company_gates, "_team_chat_db", lambda: db)
    calls: list = []

    async def fake_bin(worktree: str) -> None:
        calls.append(worktree)

    monkeypatch.setattr(company_gates, "_resolve_via_team_orch", fake_bin)
    r = admin_client.post("/company/gates/pg1/resolve", json={"resolution": "không đạt"})
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "plan-gate"
    assert calls == []  # reject không đụng bin
    con = sqlite3.connect(db)
    row = con.execute("SELECT status FROM gates WHERE id='pg1'").fetchone()
    con.close()
    assert row[0] == "rejected"


def test_resolve_via_team_orch_lỗi_502(
    admin_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(tk_b81ffb666d/F1) bin team-orch lỗi → 502, KHÔNG ghi approved."""

    from fastapi import HTTPException

    async def broken_bin(worktree: str) -> None:
        raise HTTPException(502, "team-orch gate-resolve lỗi (exit 3): fail-loud giả lập")

    db = _mk_tc_db(tmp_path)
    monkeypatch.setattr(company_gates, "_team_chat_db", lambda: db)
    monkeypatch.setattr(company_gates, "_resolve_via_team_orch", broken_bin)
    r = admin_client.post("/company/gates/pg1/resolve", json={"resolution": "Duyệt"})
    assert r.status_code == 502, r.text
    import sqlite3
    con = sqlite3.connect(db)
    row = con.execute("SELECT status FROM gates WHERE id='pg1'").fetchone()
    con.close()
    assert row[0] == "pending"  # bin lỗi → gate giữ pending


def test_resolve_via_team_orch_gọi_đúng_bin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(tk_b81ffb666d/F1) seam chạy đúng bin + argv: gate-resolve --plan --worktree <wt>."""
    import asyncio

    recorded: dict = {}

    class FakeProc:
        returncode = 0

        async def communicate(self):
            return b"team-orch: plan-gate CLOSED", b""

    def fake_exec(bin_path, *args, **kw):
        recorded["argv"] = [bin_path, *args]
        fut = asyncio.get_event_loop().create_future()
        fut.set_result(FakeProc())
        return fut

    monkeypatch.setattr(company_gates.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setenv("AGENTOS_TEAM_ORCH_BIN", "/fake/team-orch")
    asyncio.run(company_gates._resolve_via_team_orch("/wt/x"))
    assert recorded["argv"] == ["/fake/team-orch", "gate-resolve", "--plan",
                                "--worktree", "/wt/x"]


def test_gates_plan_gate_ghép_ticket_bot(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(tk_9dee3b2bac) plan-gate có nhãn ticket → payload điền ticketId + botId + room."""
    from services.api import orgs

    db = tmp_path / "team-chat-ctx.db"
    import sqlite3
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE gates (id TEXT PRIMARY KEY, kind TEXT DEFAULT 'plan',
          worktree TEXT, status TEXT DEFAULT 'pending', plan TEXT,
          created_at INTEGER, resolved_at INTEGER);
        INSERT INTO gates (id, kind, worktree, status, plan, created_at)
          VALUES ('pgc','plan','/wt/c','pending','[TICKET:tk_cafe1] sua nut', 5);
        """
    )
    con.commit()
    con.close()
    monkeypatch.setattr(company_gates, "_team_chat_db", lambda: db)
    orgs._exec(
        "INSERT INTO organizations (id, name, run_id, created_by) VALUES (%s,%s,%s,%s)",
        ("org_ctx", "Ctx", "run_ctx", "a@x.local"),
    )
    orgs._exec(
        "INSERT INTO tickets (id, org_id, route, title, status, created_by, bot_id) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s)",
        ("tk_cafe1", "org_ctx", "quickfix", "Ctx", "open", "a@x.local", "sess_ctx"),
    )
    r = client.get("/company/gates")
    assert r.status_code == 200, r.text
    pg = next(g for g in r.json()["gates"] if g["gateId"] == "pgc")
    assert pg["ticketId"] == "tk_cafe1"
    assert pg["botId"] == "sess_ctx"
    assert pg["room"] == "design"  # quickfix worktree trống → #design


def test_assert_db_user_version_f3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(tk_48e3955135/F3) PRAGMA user_version: v0 skip — v<12 raise — v>=12 qua."""
    import sqlite3

    from services.api.bot_detail import _assert_db_user_version, _ro_rows

    db = tmp_path / "t.db"
    con = sqlite3.connect(db)
    con.execute("PRAGMA user_version=0")
    con.commit()

    # v0: kit chưa đánh version → skip không raise
    _assert_db_user_version(db)

    # v11 (< 12): raise RuntimeError fail-loud
    con.execute("PRAGMA user_version=11")
    con.commit()
    with pytest.raises(RuntimeError, match="user_version=11"):
        _assert_db_user_version(db)

    # v12: qua
    con.execute("PRAGMA user_version=12")
    con.commit()
    _assert_db_user_version(db)
    con.close()

    # _ro_rows propagate: db version thấp → RuntimeError (không nuốt thành [])
    con = sqlite3.connect(db)
    con.execute("PRAGMA user_version=11")
    con.commit()
    con.close()
    with pytest.raises(RuntimeError):
        _ro_rows(db, "SELECT 1")
