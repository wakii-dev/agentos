"""orgs — dự án = organization (B chốt 2026-12-22): nhân viên portal thao tác
chỉ task của mình; owner quản org; registry = config, trạng thái từ orca."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_mod, auth_routes
from services.api import bot_detail, orgs
from services.api.auth_local import hash_password


@pytest.fixture(autouse=True)
def _no_real_run_create(monkeypatch: pytest.MonkeyPatch) -> None:
    """POST /orgs trong module này KHÔNG được chạm orca thật — mỗi suite chạy
    trước đây tạo 4 run rác (Alpha/Beta/Gamma/Eps). Fake mutate + identity."""
    async def fake_mutate(method: str, params: dict) -> dict:
        return {"run": {"id": "run_test_fake", "objective": params.get("objective")}}

    async def fake_identity() -> str:
        return "term_portal"

    from services.api import harness, harness_watch

    for mod in (bot_detail, harness, harness_watch):
        monkeypatch.setattr(mod, "_mutate", fake_mutate)
        monkeypatch.setattr(mod, "_portal_identity", fake_identity)
from services.api.config import get_db_url

import psycopg


def _seed_user(email: str, role: str) -> None:
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO users (email, password_hash, display_name, role) "
            "VALUES (%s,%s,%s,%s) ON CONFLICT (email) DO UPDATE SET role = EXCLUDED.role",
            (email, hash_password("pw"), email.split("@")[0], role),
        )
        conn.commit()


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    auth_routes._login_attempts.clear()
    monkeypatch.setattr(orgs, "_require_role", auth_routes._require_role)
    return TestClient(app_mod.app)


def _login(client: TestClient, monkeypatch: pytest.MonkeyPatch, email: str, role: str) -> None:
    _seed_user(email, role)
    auth_routes._login_attempts.clear()
    fetched = {"email": email, "password_hash": hash_password("pw"),
               "display_name": email.split("@")[0], "role": role}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda e: fetched if e == email else None)
    r = client.post("/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text


def test_org_vòng_đời(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.post("/orgs", json={"name": "Dự án Alpha"})
    assert r.status_code == 200, r.text
    org_id = r.json()["id"]

    _login(client, monkeypatch, "member1@x.local", "member")
    # member chưa thuộc org → không thấy
    r = client.get("/orgs")
    assert all(o["id"] != org_id for o in r.json()["orgs"])

    # owner thêm member
    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.post(f"/orgs/{org_id}/members", json={"email": "member1@x.local"})
    assert r.status_code == 200, r.text

    # member giờ thấy org
    _login(client, monkeypatch, "member1@x.local", "member")
    r = client.get("/orgs")
    assert any(o["id"] == org_id for o in r.json()["orgs"])

    # member KHÔNG được thêm người (chỉ owner)
    r = client.post(f"/orgs/{org_id}/members", json={"email": "other@x.local"})
    assert r.status_code == 403


def test_member_403_với_org_lạ(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.post("/orgs", json={"name": "Beta"})
    org_id = r.json()["id"]
    _login(client, monkeypatch, "outsider@x.local", "member")

    async def fake_any(method, params=None, **kw):
        return {"agents": [], "task": {"id": "task_x", "run_id": "r1"}}  # naming-ignore: tên method/key RPC của orca

    async def fake_dispatch(*a, **k):
        return {"id": "task_x", "run_id": "r1"}

    monkeypatch.setattr(bot_detail, "_dispatch_task", fake_dispatch)
    r = client.post("/company/tasks", json={"spec": "x\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "orgId": org_id})
    assert r.status_code == 403, r.text


def test_my_tasks_chỉ_của_mình(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """nhân viên nào yêu cầu → thấy task của mình; người khác không thấy."""
    _login(client, monkeypatch, "owner@x.local", "admin")
    org_id = client.post("/orgs", json={"name": "Gamma"}).json()["id"]
    for m in ("member1@x.local", "member2@x.local"):
        assert client.post(f"/orgs/{org_id}/members", json={"email": m}).status_code == 200

    async def fake_dispatch(spec, title, deps, run_id, bot_id=None):
        return {"id": f"task_{spec}", "run_id": run_id}

    monkeypatch.setattr(bot_detail, "_dispatch_task", fake_dispatch)

    _login(client, monkeypatch, "member1@x.local", "member")
    r = client.post("/company/tasks", json={"spec": "task-cua-1\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "orgId": org_id})
    assert r.status_code == 200, r.text
    tid1 = r.json()["task"]["taskId"]
    assert r.json()["task"]["createdBy"] == "member1@x.local"

    _login(client, monkeypatch, "member2@x.local", "member")
    r = client.post("/company/tasks", json={"spec": "task-cua-2\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "orgId": org_id})
    tid2 = r.json()["task"]["taskId"]

    # member1 chỉ thấy task của mình
    _login(client, monkeypatch, "member1@x.local", "member")
    r = client.get("/orgs/my/tasks")
    ids = {t["taskId"] for t in r.json()["tasks"]}
    assert tid1 in ids and tid2 not in ids

    # admin thấy tất cả
    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.get("/orgs/my/tasks")
    ids = {t["taskId"] for t in r.json()["tasks"]}
    assert {tid1, tid2} <= ids


def test_create_org_tạo_run_orca(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tạo org → runCreate với portal identity, run_id lưu vào org."""
    calls: list[tuple[str, dict]] = []

    async def fake_mutate(method: str, params: dict) -> dict:
        calls.append((method, params))
        return {"run": {"id": "run_org123", "objective": params.get("objective")}}

    async def fake_identity() -> str:
        return "term_portal"

    from services.api import harness, harness_watch

    for mod in (bot_detail, harness, harness_watch):
        monkeypatch.setattr(mod, "_mutate", fake_mutate)
        monkeypatch.setattr(mod, "_portal_identity", fake_identity)

    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.post("/orgs", json={"name": "Delta"})
    assert r.status_code == 200, r.text
    assert r.json()["runId"] == "run_org123"
    assert calls[0][0] == "orchestration.runCreate"
    assert calls[0][1]["from"] == "term_portal"
    rows = orgs._rows("SELECT run_id FROM organizations WHERE id=%s", (r.json()["id"],))
    assert rows[0]["run_id"] == "run_org123"


def test_org_tasks_member_chỉ_thấy_của_mình(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """DAG của org qua run chính: member lọc theo task_owners, owner thấy all."""
    _login(client, monkeypatch, "owner@x.local", "admin")
    org_id = client.post("/orgs", json={"name": "Eps"}, json_extra=None).json()["id"] \
        if False else client.post("/orgs", json={"name": "Eps"}).json()["id"]
    orgs._exec("UPDATE organizations SET run_id='run_org9' WHERE id=%s", (org_id,))
    for m in ("member1@x.local",):
        client.post(f"/orgs/{org_id}/members", json={"email": m})
    orgs._exec("INSERT INTO task_owners (task_id, org_id, created_by, title) "
               "VALUES ('task_m1', %s, 'member1@x.local', 'Việc m1')", (org_id,))

    async def fake_tasks(run_id: str) -> list[dict]:
        assert run_id == "run_org9"
        return [{"id": "task_m1", "status": "ready", "spec": "\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "deps": "[]"},
                {"id": "task_khac", "status": "ready", "spec": "\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "deps": "[]"}]

    monkeypatch.setattr(bot_detail, "_fetch_run_tasks", fake_tasks)

    _login(client, monkeypatch, "member1@x.local", "member")
    r = client.get(f"/orgs/{org_id}/tasks")
    ids = {t["taskId"] for t in r.json()["tasks"]}
    assert ids == {"task_m1"}  # member: chỉ task của mình

    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.get(f"/orgs/{org_id}/tasks")
    assert {t["taskId"] for t in r.json()["tasks"]} == {"task_m1", "task_khac"}


# ── team-chat rooms — captain PATCH + wake theo room ────────────────────────


def _chat_db(tmp_path, captain: str | None = None):
    import sqlite3

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE rooms (id TEXT PRIMARY KEY, worktree TEXT, status TEXT,"
        " feature TEXT, repo TEXT, meta TEXT, created_at INTEGER,"
        " captain_session_id TEXT);"
        "INSERT INTO rooms (id, status) VALUES ('epic-tk_abc','open');"
    )
    if captain:
        con.execute("UPDATE rooms SET captain_session_id=? WHERE id='epic-tk_abc'", (captain,))
    con.commit()
    con.close()
    return db


def test_patch_room_captain_ghi_db(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from services.api import chat_rooms, orgs

    async def fake_call(method, params=None, **kw):
        return {"agents": [{"orcaSessionId": "sess-9", "title": "Dev", "kind": "chat"}]}  # naming-ignore: tên method/key RPC của orca

    monkeypatch.setattr(chat_rooms.get_client(), "call", fake_call)
    monkeypatch.setattr(chat_rooms, "_chat_db", lambda: _chat_db(tmp_path))
    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.patch("/team-chat/epic-tk_abc/captain", json={"sessionId": "sess-9"})
    assert r.status_code == 200, r.text
    assert r.json()["captainSessionId"] == "sess-9"
    import sqlite3

    con = sqlite3.connect(tmp_path / "team-chat.db")
    got = con.execute(
        "SELECT captain_session_id FROM rooms WHERE id='epic-tk_abc'").fetchone()[0]
    con.close()
    assert got == "sess-9"
    # audit: set-captain là quyết định HITL → ghi gate_decisions kèm người thật
    rows = orgs._rows(
        "SELECT decided_by, action, note FROM gate_decisions WHERE gate_id='captain/epic-tk_abc'")
    assert rows and rows[0]["decided_by"] == "owner@x.local"
    assert rows[0]["action"] == "set-captain" and rows[0]["note"] == "sess-9"


def test_patch_room_captain_session_lạ_422(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """sessionId không có trong runtime orca → 422, không ghi db."""
    import sqlite3

    from services.api import chat_rooms

    async def fake_call(method, params=None, **kw):
        return {"agents": [{"orcaSessionId": "sess-9", "title": "Dev", "kind": "chat"}]}  # naming-ignore: tên method/key RPC của orca

    monkeypatch.setattr(chat_rooms.get_client(), "call", fake_call)
    monkeypatch.setattr(chat_rooms, "_chat_db", lambda: _chat_db(tmp_path))
    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.patch("/team-chat/epic-tk_abc/captain", json={"sessionId": "sess-lạ"})
    assert r.status_code == 422
    con = sqlite3.connect(tmp_path / "team-chat.db")
    got = con.execute(
        "SELECT captain_session_id FROM rooms WHERE id='epic-tk_abc'").fetchone()[0]
    con.close()
    assert got is None


def test_worktree_room_bare_backfill_captain(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Room bare argonaut tạo trước (captain NULL) → open_room_for_worktree backfill."""
    import sqlite3

    from services.api import harness_watch

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE rooms (id TEXT PRIMARY KEY, worktree TEXT, "
        "status TEXT NOT NULL DEFAULT 'open', feature TEXT, repo TEXT, "
        "meta TEXT DEFAULT '{}', created_at INTEGER)"
    )
    con.execute("INSERT INTO rooms (id, worktree, status) VALUES ('epic-bare','/tmp/wt','open')")
    con.commit()
    con.close()
    monkeypatch.setattr(harness_watch, "_team_chat_db", lambda: db)

    assert harness_watch.open_room_for_worktree(
        "epic-bare", "/tmp/wt", "agentos", "Feature lớn",
        captain_session_id="sess_b1") == "epic-bare"
    con = sqlite3.connect(db)
    rows = con.execute(
        "SELECT id, worktree, status, repo, feature, captain_session_id FROM rooms").fetchall()
    con.close()
    assert rows == [("epic-bare", "/tmp/wt", "open", "agentos", "Feature lớn", "sess_b1")]


def test_patch_room_captain_room_lạ_404(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from services.api import chat_rooms

    monkeypatch.setattr(chat_rooms, "_chat_db", lambda: _chat_db(tmp_path))
    _login(client, monkeypatch, "owner@x.local", "admin")
    assert client.patch(
        "/team-chat/khong-co/captain", json={"sessionId": "s"}).status_code == 404
    assert client.patch(
        "/team-chat/epic-tk_abc/captain", json={"sessionId": ""}).status_code == 422


def test_send_wake_captain_trước_ticket_bot(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Room có captain_session_id → wake captain (bỏ qua bot ticket)."""
    import sqlite3

    from services.api import chat_rooms

    async def fake_mutate(method: str, params: dict) -> dict:
        chat_rooms._wakes.append((method, params))  # naming-ignore: tên method RPC của orca
        return {}

    chat_rooms._wakes: list = []  # type: ignore[attr-defined]
    monkeypatch.setattr(chat_rooms, "_mutate", fake_mutate)
    monkeypatch.setattr(chat_rooms, "_chat_db", lambda: _chat_db(tmp_path, captain="sess-cap"))
    monkeypatch.setattr(chat_rooms.subprocess, "run", lambda *a, **k: None)
    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.post("/team-chat/epic-tk_abc/messages", json={"text": "làm đi"})
    assert r.status_code == 200, r.text
    assert r.json()["wakeBotId"] == "sess-cap"
    sends = [p for m, p in chat_rooms._wakes if m == "agent.send"]  # type: ignore[attr-defined]  # naming-ignore: tên method RPC của orca
    assert sends and sends[-1]["id"] == "sess-cap"


def test_send_wake_fallback_bot_ticket_epic(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Room không có captain → fallback bot gắn ticket epic (đang running)."""
    from services.api import chat_rooms, orgs

    async def fake_mutate(method: str, params: dict) -> dict:
        chat_rooms._wakes.append((method, params))  # naming-ignore: tên method RPC của orca
        return {}

    chat_rooms._wakes: list = []  # type: ignore[attr-defined]
    monkeypatch.setattr(chat_rooms, "_mutate", fake_mutate)
    monkeypatch.setattr(chat_rooms, "_chat_db", lambda: _chat_db(tmp_path))
    monkeypatch.setattr(chat_rooms.subprocess, "run", lambda *a, **k: None)
    _login(client, monkeypatch, "owner@x.local", "admin")
    org_id = client.post("/orgs", json={"name": "Zeta"}).json()["id"]
    orgs._exec(
        "INSERT INTO tickets (id, org_id, route, title, status, bot_id, created_by) "
        "VALUES ('tk_abc', %s, 'fullflow', 'F', 'running', 'sess-bot', 'o@x.local')",
        (org_id,),
    )
    r = client.post("/team-chat/epic-tk_abc/messages", json={"text": "xong chưa"})
    assert r.status_code == 200, r.text
    assert r.json()["wakeBotId"] == "sess-bot"


def test_inv5_worktree_stale_không_có_room_chat(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Watchdog INV: worktree epic có mà room chat mở khớp thiếu → finding."""
    import sqlite3

    from services.api import harness_watch, orgs as orgs_mod

    tid = "tk_wt5"
    _login(client, monkeypatch, "owner@x.local", "admin")
    org_id = client.post("/orgs", json={"name": "Theta"}).json()["id"]
    orgs_mod._exec(
        "INSERT INTO tickets (id, org_id, route, title, status, worktree_id, "
        "root_task_id, created_by) VALUES (%s,%s,'fullflow','F','running','wt_epic_1',"
        "'task_h5','o@x.local')", (tid, org_id))
    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE rooms (id TEXT PRIMARY KEY, worktree TEXT, status TEXT, "
                "feature TEXT, repo TEXT, meta TEXT, created_at INTEGER)")
    con.commit()
    monkeypatch.setattr(harness_watch, "_team_chat_db", lambda: db)
    room = f"epic-{tid.split('-')[-1]}"

    hits = [f for f in harness_watch.watchdog_findings() if f["kind"] == "worktree_stale"]
    assert hits and hits[0]["ticketId"] == tid and hits[0]["room"] == room
    assert hits[0]["severity"] == "error"

    con.execute("INSERT INTO rooms (id, worktree, status, feature, repo, meta, created_at) "
                "VALUES (?,'/tmp/wt','open','F','agentos','{}',1)", (room,))
    con.commit()
    con.close()
    hits = [f for f in harness_watch.watchdog_findings() if f["kind"] == "worktree_stale"]
    assert hits == []
