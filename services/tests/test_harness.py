"""harness — ràng buộc cứng quy trình (B chốt 2026-12-22):
- DAG do code sinh theo template route (canonical expander)
- repos ⊆ org_repos (bot không đụng repo ngoài project)
- fullflow = worktree riêng
- watchdog phát hiện quickfix song song + fullflow thiếu worktree
- gate_decisions audit ghi vết quyết định HITL."""
from __future__ import annotations

import json

import psycopg
import pytest
import time
from fastapi.testclient import TestClient

from services.api import app as app_mod, auth_routes
from services.tests.harness_mocks import _mock_expander
from services.api import bot_detail, harness, harness_staffing, harness_watch, orgs
from services.api import tick_cache as tick_cache_mod
from services.api.auth_local import hash_password
from services.api.config import get_db_url

TK = "tk_h"  # prefix để dọn dữ liệu test trong dev PG


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    auth_routes._login_attempts.clear()
    monkeypatch.setattr(orgs, "_require_role", auth_routes._require_role)
    monkeypatch.setattr(harness, "_require_role", auth_routes._require_role)
    return TestClient(app_mod.app)


@pytest.fixture(autouse=True)
def _clean_tickets() -> None:
    # (tk_508ff2bdc8) tick cache module-level — phải sạch giữa các test
    tick_cache_mod.clear_run_tasks_cache()
    yield
    tick_cache_mod.clear_run_tasks_cache()
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM ticket_repos WHERE ticket_id LIKE %s", (f"{TK}%",))
        cur.execute("DELETE FROM gate_decisions WHERE ticket_id LIKE %s", (f"{TK}%",))
        cur.execute("DELETE FROM tickets WHERE id LIKE %s", (f"{TK}%",))
        conn.commit()


def _login(client: TestClient, monkeypatch: pytest.MonkeyPatch, email: str, role: str) -> None:
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO users (email, password_hash, display_name, role) "
            "VALUES (%s,%s,%s,%s) ON CONFLICT (email) DO UPDATE SET role = EXCLUDED.role",
            (email, hash_password("pw"), email.split("@")[0], role),
        )
        conn.commit()
    auth_routes._login_attempts.clear()
    fetched = {"email": email, "password_hash": hash_password("pw"),
               "display_name": email.split("@")[0], "role": role}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda e: fetched if e == email else None)
    r = client.post("/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text


@pytest.fixture()
def org_setup(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> str:
    """Org có run orca + 1 repo 'agentos'. runCreate của /orgs được mock."""
    calls: list[tuple[str, dict]] = []

    async def fake_org_mutate(method: str, params: dict) -> dict:
        calls.append((method, params))
        return {"run": {"id": "run_h_org"}}

    async def fake_identity() -> str:
        return "term_portal"

    monkeypatch.setattr(bot_detail, "_mutate", fake_org_mutate)
    monkeypatch.setattr(bot_detail, "_portal_identity", fake_identity)

    _login(client, monkeypatch, "owner@x.local", "admin")
    r = client.post("/orgs", json={"name": "HarnessOrg"})
    org_id = r.json()["id"]

    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO repos (id, name, url) VALUES ('r1','agentos','') "
                    "ON CONFLICT (id) DO NOTHING")
        conn.commit()
    assert client.post(f"/orgs/{org_id}/repos", json={"repoId": "r1"}).status_code == 200
    orgs._exec("UPDATE organizations SET run_id='run_h_org' WHERE id=%s", (org_id,))
    orgs._exec(
        "INSERT INTO org_bots (org_id, orca_session_id, title) VALUES (%s,'sess_bot1','bot 1') "
        "ON CONFLICT DO NOTHING",
        (org_id,),
    )
    return org_id


def test_quickfix_expander_chuỗi_phase_dúng_template(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Sửa title",
        "spec": "sửa title button\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    assert r.status_code == 200, r.text
    body = r.json()

    # template quickfix = fix + mr; DAG chuỗi root → fix → mr
    assert [p["phase"] for p in body["phases"]] == ["fix", "mr"]
    assert body["rootTaskId"] == "task_h1"
    assert [p["taskId"] for p in body["phases"]] == ["task_h2", "task_h3"]

    creates = [p for m, p in counter if m == "orchestration.taskCreate"]
    assert creates[0]["taskTitle"].startswith(f"TICKET {body['ticketId']}")
    # phase 1 KHÔNG có deps root (root = container, không ai complete nó)
    assert "deps" not in creates[1] or json.loads(creates[1]["deps"]) == []
    assert creates[1]["parent"] == body["rootTaskId"]
    assert json.loads(creates[2]["deps"]) == ["task_h2"]
    # spec phase mang directive room — quickfix không worktree → #design
    assert "room #design" in creates[1]["spec"]

    # dispatch phase đầu cho bot, inject: true (đánh thức bot done/idle)
    dispatches = [p for m, p in counter if m == "orchestration.dispatch"]
    assert dispatches == [{
        "task": "task_h2", "run": "run_h_org", "to": "orca_session_id:sess_bot1",
        "from": "term_portal", "inject": True}]
    assert body["dispatched"] is True

    # runUse bind connection trước khi tạo task
    assert counter[0][0] == "orchestration.runUse"


def test_quickfix_không_botId_dag_để_ready(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Chưa có bot gắn org (org_bots là slice sau) → task ready, ticket open."""
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Không bot",
        "spec": "spec\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["dispatched"] is False
    dispatches = [p for m, p in counter if m == "orchestration.dispatch"]
    assert dispatches == []
    rows = orgs._rows("SELECT status FROM tickets WHERE id=%s", (body["ticketId"],))
    assert rows[0]["status"] == "open"


def test_botId_lạ_404(client: TestClient, monkeypatch: pytest.MonkeyPatch,
                      org_setup: str) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "X", "spec": "x\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"], "botId": "sess_khongton tai"})
    assert r.status_code == 404, r.text
    assert counter == []


def test_repo_ngoài_org_bị_chặn_trước_khi_đụng_orca(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "X",
        "spec": "x\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["repo-nguoi-khac"]})
    assert r.status_code == 403, r.text
    assert "repo ngoài organization" in r.json()["detail"]
    assert counter == []  # không đụng orca


def test_route_lạ_422(client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "auto", "title": "X", "spec": "x\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"]})
    assert r.status_code == 422, r.text
    assert counter == []


def test_member_ngoài_org_403(client: TestClient, monkeypatch: pytest.MonkeyPatch,
                              org_setup: str) -> None:
    _login(client, monkeypatch, "stranger@x.local", "member")
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "X", "spec": "x\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"]})
    assert r.status_code == 403, r.text


def test_fullflow_tạo_worktree_riêng(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)

    async def fake_ensure(org_id: str, ticket_id: str, repo: str, bot_id: str = "") -> str:
        harness._exec("UPDATE tickets SET worktree_id=%s WHERE id=%s",
                      ("wt_epic_1", ticket_id))
        return "wt_epic_1"

    monkeypatch.setattr(harness, "_ensure_worktree", fake_ensure)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Feature lớn",
        "spec": "làm feature\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["worktreeId"] == "wt_epic_1"
    assert [p["phase"] for p in body["phases"]] == [
        "shape", "build", "quality_gate", "mr", "review"]
    # worktree_id ghi vào tickets (watchdog INV2 đọc từ đây)
    rows = orgs._rows("SELECT worktree_id FROM tickets WHERE id=%s", (body["ticketId"],))
    assert rows[0]["worktree_id"] == "wt_epic_1"


def test_watchdog_phát_hiện_quickfix_song_song(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    for i in (1, 2):
        orgs._exec(
            "INSERT INTO tickets (id, org_id, route, title, status, worktree_id, "
            "root_task_id, created_by) VALUES (%s,%s,'quickfix',%s,'running','',%s,"
            "'owner@x.local')",
            (f"{TK}q{i}", org_setup, f"t{i}", f"task_h{i}"),
        )
        orgs._exec("INSERT INTO ticket_repos (ticket_id, repo) VALUES (%s,'agentos')",
                   (f"{TK}q{i}",))
    monkeypatch.setattr(
        harness_watch, "_ro_rows",
        lambda *_a, **_k: [{"id": "task_h1"}, {"id": "task_h2"}])

    findings = harness_watch.watchdog_findings()
    hits = [f for f in findings if f["kind"] == "quickfix_parallel"]
    assert hits, findings
    assert hits[0]["orgId"] == org_setup
    assert hits[0]["repo"] == "agentos"
    assert "2 quickfix chạy song song" in hits[0]["message"]


def test_watchdog_fullflow_thiếu_worktree(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    orgs._exec(
        "INSERT INTO tickets (id, org_id, route, title, status, worktree_id, "
        "root_task_id, created_by) VALUES (%s,%s,'fullflow','F','running','','task_h9',"
        "'owner@x.local')",
        (f"{TK}full", org_setup),
    )
    findings = harness_watch.watchdog_findings()
    hits = [f for f in findings if f["kind"] == "missing_worktree"]
    assert hits and hits[0]["ticketId"] == f"{TK}full"


def test_worktree_mở_room_team_chat(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """B chốt: tạo worktree epic = mở room team-chat gắn worktree."""
    import sqlite3

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE rooms (id TEXT PRIMARY KEY, worktree TEXT, "
        "status TEXT NOT NULL DEFAULT 'open', feature TEXT, repo TEXT, "
        "meta TEXT DEFAULT '{}', created_at INTEGER)"
    )
    con.commit()
    con.close()
    monkeypatch.setattr(harness_staffing, "_team_chat_db", lambda: db)

    room_id = harness_watch.open_room_for_worktree(
        "epic-abc123", "/tmp/wt/epic", "agentos", "Feature lớn", captain_session_id="sess_b1")
    assert room_id == "epic-abc123"
    assert harness_watch.open_room_for_worktree(
        "epic-abc123", "/tmp/wt/epic", "agentos", "Feature lớn") == "epic-abc123"

    con = sqlite3.connect(db)
    rows = con.execute("SELECT id, worktree, status, repo, captain_session_id FROM rooms").fetchall()
    con.close()
    assert rows == [("epic-abc123", "/tmp/wt/epic", "open", "agentos", "sess_b1")]


def test_quickfix_đang_chạy_409_ticket_mới(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """B chốt tuần tự: đang có quickfix running cùng repo → intake từ chối 409."""
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r1 = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Ticket 1",
        "spec": "s1\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    assert r1.status_code == 200, r1.text  # dispatched → running
    # orchestration db thật: root ticket 1 (task_h1) đang live (ready/dispatched)
    root1 = r1.json()["rootTaskId"]
    monkeypatch.setattr(harness_watch, "_ro_rows", lambda *_a, **_k: [{"id": root1}])

    r2 = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Ticket 2",
        "spec": "s2\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"]})
    assert r2.status_code == 409, r2.text
    assert "tuần tự" in r2.json()["detail"]
    # ticket 2 không tồn dư trong registry
    rows = orgs._rows("SELECT id FROM tickets WHERE title='Ticket 2'")
    assert rows == []
    # ticket 1 vẫn nguyên
    rows = orgs._rows("SELECT id, status FROM tickets WHERE id=%s", (r1.json()["ticketId"],))
    assert rows[0]["status"] == "running"


def test_cancel_ticket_xoá_task_chưa_chạy(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """Hủy ticket: task pending/ready bị xoá khỏi DAG, dispatched/completed giữ."""
    import sqlite3

    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Sẽ hủy",
        "spec": "spec\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"]})  # không botId → ticket open, DAG ready/pending
    assert r.status_code == 200, r.text
    body = r.json()
    task_ids = [body["rootTaskId"]] + [p["taskId"] for p in body["phases"]]

    # orchestration db giả chứa đúng các task này
    orch = tmp_path / "orchestration.db"
    con = sqlite3.connect(orch)
    con.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, status TEXT DEFAULT 'pending')")
    for tid in task_ids:
        con.execute("INSERT INTO tasks (id, status) VALUES (?, 'ready')", (tid,))
    con.commit()
    con.close()
    monkeypatch.setenv("ORCA_ORCHESTRATION_DB", str(orch))

    async def fake_tasks(run_id: str) -> list[dict]:
        return [{"id": tid, "status": "ready", "parent_id": body["rootTaskId"]}
                for tid in task_ids]

    monkeypatch.setattr(harness, "_fetch_run_tasks", fake_tasks)

    r = client.post(f"/harness/tickets/{body['ticketId']}/cancel",
                    json={"reason": "test cancel có lý do"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "cancelled"
    assert sorted(out["cancelledTasks"]) == sorted(task_ids)

    con = sqlite3.connect(orch)
    left = con.execute("SELECT count(*) FROM tasks").fetchone()[0]
    con.close()
    assert left == 0

    rows = orgs._rows("SELECT status FROM tickets WHERE id=%s", (body["ticketId"],))
    assert rows[0]["status"] == "cancelled"


def test_cancel_ticket_người_lạ_403(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Của owner",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"]})
    tid = r.json()["ticketId"]
    _login(client, monkeypatch, "member1@x.local", "member")
    # member1 vào org nhưng không phải người tạo
    client.post(f"/orgs/{org_setup}/members", json={"email": "member1@x.local"})
    _login(client, monkeypatch, "member1@x.local", "member")
    r = client.post(f"/harness/tickets/{tid}/cancel",
                    json={"reason": "người lạ thử hủy"})
    assert r.status_code == 403, r.text


def test_ticket_hội_tụ_trạng_thái_theo_dag(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Watchdog poll hội tụ ticket: mọi phase completed → done; failed → failed."""
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Hội tụ",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"]})
    body = r.json()
    root = body["rootTaskId"]
    orgs._exec("UPDATE tickets SET status='running' WHERE id=%s", (body["ticketId"],))

    async def fake_tasks(run_id: str) -> list[dict]:
        return [
            {"id": root, "status": "ready", "parent_id": None},
            {"id": body["phases"][0]["taskId"], "status": "completed", "parent_id": root},
            {"id": body["phases"][1]["taskId"], "status": "completed", "parent_id": root},
        ]

    monkeypatch.setattr(tick_cache_mod, "_fetch_run_tasks", fake_tasks)
    monkeypatch.setattr(harness_watch, "_ro_rows", lambda *_a, **_k: [])
    import anyio

    anyio.run(harness_watch._sync_ticket_statuses)

    rows = orgs._rows("SELECT status FROM tickets WHERE id=%s", (body["ticketId"],))
    assert rows[0]["status"] == "done"
    # root container cũng được hoàn — khỏi 'ready' vĩnh viễn trong DAG orca
    root_updates = [p for m, p in counter if m == "orchestration.taskUpdate"
                    and p.get("id") == root]
    assert root_updates and root_updates[0]["status"] == "completed"


def test_org_bots_vòng_đời(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    r = client.get(f"/orgs/{org_setup}/bots")
    ids = [b["id"] for b in r.json()["bots"]]
    assert "sess_bot1" in ids
    # member thấy bots nhưng không gắn được
    client.post(f"/orgs/{org_setup}/members", json={"email": "member1@x.local"})
    _login(client, monkeypatch, "member1@x.local", "member")
    assert client.get(f"/orgs/{org_setup}/bots").status_code == 200
    assert client.post(f"/orgs/{org_setup}/bots",
                       json={"botId": "sess_x"}).status_code == 403
    # ticket giao bot chưa gắn org → 404
    _mock_expander(monkeypatch, [])
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "X", "spec": "x\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"], "botId": "sess_chua_gan"})
    assert r.status_code == 404, r.text


def test_gate_decision_audit_ghi_vết(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness.record_gate_decision("gate_h1", f"{TK}1", "member1@x.local", "approved", "ok")
    # cùng gate_id quyết định lại → upsert (giữ vết mới nhất, confirmed_by người thật)
    harness.record_gate_decision("gate_h1", f"{TK}1", "owner@x.local", "override", "đổi ý")
    rows = orgs._rows(
        "SELECT decided_by, action FROM gate_decisions WHERE gate_id='gate_h1'")
    assert rows[0]["decided_by"] == "owner@x.local"
    assert rows[0]["action"] == "override"


def test_org_repo_gắn_từ_orca_checkout(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Gắn repo org từ checkout orca thật (repo.list) — repos registry upsert path."""
    from services.api import bot_detail

    async def fake_repo_list(method: str, params: dict, timeout_s: int = 8) -> dict:
        assert method == "repo.list"
        return {"repos": [{
            "id": "orca-uuid-1", "path": "/Users/x/agentos", "displayName": "agentos",
            "gitRemoteIdentity": {"remoteUrl": "https://git.example/agentos.git"},
        }]}

    class FakeClient:
        async def call(self, method: str, params: dict, timeout_s: int = 8) -> dict:
            return await fake_repo_list(method, params, timeout_s)

    from services.api import orca_projects

    monkeypatch.setattr(bot_detail, "get_client", lambda: FakeClient())
    monkeypatch.setattr(orca_projects, "get_client", lambda: FakeClient())

    # proxy repo.list
    r = client.get("/orca/repos")
    assert r.status_code == 200, r.text
    assert r.json()["repos"][0]["orcaRepoId"] == "orca-uuid-1"
    assert r.json()["repos"][0]["path"] == "/Users/x/agentos"

    # gắn vào org
    r = client.post(f"/orgs/{org_setup}/repos", json={"orcaRepoId": "orca-uuid-1"})
    assert r.status_code == 200, r.text
    repo_id = r.json()["repoId"]
    rows = orgs._rows(
        "SELECT name, path, orca_repo_id FROM repos WHERE id=%s", (repo_id,)
    )
    assert rows[0]["name"] == "agentos"
    assert rows[0]["path"] == "/Users/x/agentos"
    assert rows[0]["orca_repo_id"] == "orca-uuid-1"

    # gắn lần 2 → upsert, không nhân bản
    r = client.post(f"/orgs/{org_setup}/repos", json={"orcaRepoId": "orca-uuid-1"})
    assert r.status_code == 200
    assert r.json()["repoId"] == repo_id
    rows = orgs._rows("SELECT count(*) AS n FROM repos WHERE orca_repo_id='orca-uuid-1'")
    assert rows[0]["n"] == 1

    # orcaRepoId lạ → 404
    r = client.post(f"/orgs/{org_setup}/repos", json={"orcaRepoId": "orca-lå"})
    assert r.status_code == 404, r.text

    # _org_repos của harness nhìn thấy repo mới (theo name)
    assert "agentos" in harness._org_repos(org_setup)


def test_xoá_org_chặn_và_sạch(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Owner xoá org: chặn khi còn ticket running; xoá xong cascade sạch."""
    from services.api.config import get_db_url
    import psycopg

    # tạo org rỗng để xoá
    r = client.post("/orgs", json={"name": "Org tạm"})
    oid = r.json()["id"]

    # member lạ → 403
    _login(client, monkeypatch, "stranger@x.local", "member")
    r = client.delete(f"/orgs/{oid}")
    assert r.status_code == 403, r.text

    _login(client, monkeypatch, "owner@x.local", "admin")

    # org_setup đang có ticket running (từ fixture? chưa — tạo 1) → chặn xoá org_setup
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Đang chạy",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"]})
    tk = r.json()["ticketId"]
    orgs._exec("UPDATE tickets SET status='running' WHERE id=%s", (tk,))
    r = client.delete(f"/orgs/{org_setup}")
    assert r.status_code == 409, r.text

    # cancel rồi xoá org tạm (không ticket) → ok, cascade sạch
    r = client.delete(f"/orgs/{oid}")
    assert r.status_code == 200, r.text
    rows = orgs._rows("SELECT id FROM organizations WHERE id=%s", (oid,))
    assert rows == []
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM org_members WHERE org_id=%s", (oid,))
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM org_bots WHERE org_id=%s", (oid,))
        assert cur.fetchone()[0] == 0


def test_phase_mang_playbook_trong_spec(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "PB",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    assert r.status_code == 200, r.text
    creates = [p for m, p in counter if m == "orchestration.taskCreate"]
    assert "PLAYBOOK: Sửa đúng phạm vi spec" in creates[1]["spec"]
    # (tk_00ce88a6da) playbook mr generic + dòng MR_TARGET trong spec
    assert "PLAYBOOK: Tạo nhánh mới (không commit trên nhánh target)" in creates[2]["spec"]
    assert "MR_TARGET: default branch của remote" in creates[2]["spec"]


def test_advance_tự_dispatch_phase_sau(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """fix completed + mr ready + ticket có bot → sync tự dispatch mr cho bot."""
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Advance",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    assert r.status_code == 200, r.text
    body = r.json()
    root = body["rootTaskId"]
    fix_id, mr_id = body["phases"][0]["taskId"], body["phases"][1]["taskId"]

    async def fake_tasks(run_id: str) -> list[dict]:
        return [
            {"id": root, "status": "ready", "parent_id": None,
             "task_title": f"TICKET {body['ticketId']}: x"},
            {"id": fix_id, "status": "completed", "parent_id": root,
             "task_title": f"{body['ticketId']}/fix — Fix nhanh"},
            {"id": mr_id, "status": "ready", "parent_id": root,
             "task_title": f"{body['ticketId']}/mr — Branch + commit"},
        ]

    monkeypatch.setattr(tick_cache_mod, "_fetch_run_tasks", fake_tasks)
    monkeypatch.setattr(harness_watch, "_ro_rows", lambda *_a, **_k: [])

    import anyio
    anyio.run(harness_watch._sync_ticket_statuses)

    dispatches = [p for m, p in counter if m == "orchestration.dispatch"]
    # dispatch 1 lúc tạo + 1 advance cho mr
    adv = [d for d in dispatches if d.get("task") == mr_id]
    assert adv, counter
    assert adv[0]["to"] == "orca_session_id:sess_bot1"
    assert adv[0]["inject"] is True

    # ticket chưa hội tụ done (mr mới dispatch) — không đổi trạng thái sớm
    rows = orgs._rows("SELECT status FROM tickets WHERE id=%s", (body["ticketId"],))
    assert rows[0]["status"] == "running"


def test_advance_không_chạy_khi_ticket_không_bot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "No bot",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"]})
    body = r.json()
    orgs._exec("UPDATE tickets SET status='running' WHERE id=%s", (body["ticketId"],))
    root = body["rootTaskId"]

    async def fake_tasks(run_id: str) -> list[dict]:
        return [
            {"id": root, "status": "ready", "parent_id": None},
            {"id": body["phases"][0]["taskId"], "status": "completed", "parent_id": root,
             "task_title": f"{body['ticketId']}/fix — Fix"},
            {"id": body["phases"][1]["taskId"], "status": "ready", "parent_id": root,
             "task_title": f"{body['ticketId']}/mr — MR"},
        ]

    monkeypatch.setattr(tick_cache_mod, "_fetch_run_tasks", fake_tasks)
    monkeypatch.setattr(harness_watch, "_ro_rows", lambda *_a, **_k: [])
    import anyio
    anyio.run(harness_watch._sync_ticket_statuses)
    dispatches = [p for m, p in counter if m == "orchestration.dispatch"]
    assert dispatches == []  # không bot gắn → không advance, chỉ hội tụ status


def test_advance_tick_once_nuốt_lỗi_orca(monkeypatch: pytest.MonkeyPatch) -> None:
    """Server-side tick không chết vì orca giật — log + tick sau thử lại."""
    import anyio
    from services.api.bot_detail import OrcaRpcError

    calls: list[str] = []

    async def boom() -> None:
        calls.append("boom")
        raise OrcaRpcError("socket closed")

    async def ok() -> None:
        calls.append("ok")

    monkeypatch.setattr(harness_watch, "_sync_ticket_statuses", boom)
    monkeypatch.setattr(harness_watch, "_rows", lambda *a, **k: [{"id": "t"}])  # (tk_508ff2bdc8) early-exit cần ticket running
    anyio.run(harness_watch.advance_tick_once)
    monkeypatch.setattr(harness_watch, "_sync_ticket_statuses", ok)
    anyio.run(harness_watch.advance_tick_once)
    assert calls == ["boom", "ok"]  # lỗi nuốt, nhịp sau vẫn chạy


def test_app_boot_có_tick_loop() -> None:
    """Startup hook wire đúng: advance_tick_loop chạy trong api process."""
    assert hasattr(app_mod, "_start_advance_tick")
    assert hasattr(harness_watch, "advance_tick_loop")
    import inspect
    src = inspect.getsource(app_mod._start_advance_tick)
    assert "advance_tick_loop" in src


def test_retry_phase_failed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Giao lại: phase failed reset ready + dispatch lại bot, ticket → running."""
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Retry me",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    body = r.json()
    tid = body["ticketId"]
    orgs._exec("UPDATE tickets SET status='failed' WHERE id=%s", (tid,))
    root = body["rootTaskId"]

    async def fake_tasks(run_id: str) -> list[dict]:
        return [
            {"id": root, "status": "ready", "parent_id": None},
            {"id": "task_h1", "status": "completed", "parent_id": root,
             "task_title": f"{tid}/fix — Fix"},
            {"id": "task_h2", "status": "failed", "parent_id": root,
             "task_title": f"{tid}/mr — MR"},
        ]

    monkeypatch.setattr(harness, "_fetch_run_tasks", fake_tasks)
    r2 = client.post(f"/harness/tickets/{tid}/retry")
    assert r2.status_code == 200, r2.text
    assert r2.json()["retriedTasks"] == ["task_h2"]
    updates = [p for m, p in counter if m == "orchestration.taskUpdate"]
    assert updates and updates[0]["id"] == "task_h2" and updates[0]["status"] == "ready"
    dispatches = [p for m, p in counter if m == "orchestration.dispatch"]
    assert dispatches and dispatches[-1]["task"] == "task_h2"
    assert dispatches[-1]["to"] == "orca_session_id:sess_bot1"
    assert dispatches[-1]["inject"] is True
    assert orgs._rows("SELECT status FROM tickets WHERE id=%s", (tid,))[0]["status"] == "running"


def test_retry_chỉ_nhận_ticket_failed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Running",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"]})
    tid = r.json()["ticketId"]
    r2 = client.post(f"/harness/tickets/{tid}/retry")
    assert r2.status_code == 409


def test_retry_409_khi_dag_không_có_phase_failed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "No failed phase",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    body = r.json()
    tid = body["ticketId"]
    orgs._exec("UPDATE tickets SET status='failed' WHERE id=%s", (tid,))
    root = body["rootTaskId"]

    async def fake_tasks(run_id: str) -> list[dict]:
        return [
            {"id": root, "status": "ready", "parent_id": None},
            {"id": "task_h1", "status": "completed", "parent_id": root,
             "task_title": f"{tid}/fix — Fix"},
            {"id": "task_h2", "status": "ready", "parent_id": root,
             "task_title": f"{tid}/mr — MR"},
        ]

    monkeypatch.setattr(harness, "_fetch_run_tasks", fake_tasks)
    r2 = client.post(f"/harness/tickets/{tid}/retry")
    assert r2.status_code == 409


def test_tick_không_giao_checkpoint_cho_bot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """B chốt fullflow theo execute flow: checkpoint = gate người thật — tick
    KHÔNG dispatch phase review cho bot (bot tự duyệt MR mình = sai flow)."""
    counter: list = []
    _mock_expander(monkeypatch, counter)

    async def fake_ensure(org_id: str, ticket_id: str, repo: str, bot_id: str = "") -> str:
        harness._exec("UPDATE tickets SET worktree_id=%s WHERE id=%s",
                      ("wt_epic_1", ticket_id))
        return "wt_epic_1"

    monkeypatch.setattr(harness, "_ensure_worktree", fake_ensure)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Fullflow gate",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    body = r.json()
    tid = body["ticketId"]
    orgs._exec("UPDATE tickets SET status='running' WHERE id=%s", (tid,))
    root = body["rootTaskId"]

    async def fake_tasks(run_id: str) -> list[dict]:
        return [
            {"id": root, "status": "ready", "parent_id": None},
            {"id": "ph_shape", "status": "completed", "parent_id": root,
             "task_title": f"{tid}/shape — Shape"},
            {"id": "ph_build", "status": "completed", "parent_id": root,
             "task_title": f"{tid}/build — Build"},
            {"id": "ph_qg", "status": "completed", "parent_id": root,
             "task_title": f"{tid}/quality_gate — Quality gate"},
            {"id": "ph_review", "status": "ready", "parent_id": root,
             "task_title": f"{tid}/review — Review"},
        ]

    monkeypatch.setattr(tick_cache_mod, "_fetch_run_tasks", fake_tasks)
    monkeypatch.setattr(harness_watch, "_ro_rows", lambda *_a, **_k: [])
    import anyio
    anyio.run(harness_watch._sync_ticket_statuses)
    dispatches = [p for m, p in counter if m == "orchestration.dispatch"]
    # checkpoint review không giao bot (dispatch duy nhất = phase shape lúc tạo)
    assert "ph_review" not in [p["task"] for p in dispatches]
    assert orgs._rows("SELECT status FROM tickets WHERE id=%s", (tid,))[0]["status"] == "running"


def test_approve_checkpoint_người_thật(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Duyệt checkpoint: hoàn phase review + ghi gate_decisions + ticket done."""
    counter: list = []
    _mock_expander(monkeypatch, counter)

    async def fake_ensure(org_id: str, ticket_id: str, repo: str, bot_id: str = "") -> str:
        harness._exec("UPDATE tickets SET worktree_id=%s WHERE id=%s",
                      ("wt_epic_1", ticket_id))
        return "wt_epic_1"

    monkeypatch.setattr(harness, "_ensure_worktree", fake_ensure)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Approve me",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    body = r.json()
    tid = body["ticketId"]
    orgs._exec("UPDATE tickets SET status='running' WHERE id=%s", (tid,))
    root = body["rootTaskId"]

    async def fake_tasks(run_id: str) -> list[dict]:
        # review completed khi approve đã taskUpdate (mock orca không giữ state)
        reviewed = any(
            m == "orchestration.taskUpdate" and p.get("id") == "ph_review"
            for m, p in counter
        )
        return [
            {"id": root, "status": "completed", "parent_id": None},
            {"id": "ph_shape", "status": "completed", "parent_id": root,
             "task_title": f"{tid}/shape — Shape"},
            {"id": "ph_build", "status": "completed", "parent_id": root,
             "task_title": f"{tid}/build — Build"},
            {"id": "ph_qg", "status": "completed", "parent_id": root,
             "task_title": f"{tid}/quality_gate — Quality gate"},
            {"id": "ph_review", "status": "completed" if reviewed else "ready",
             "parent_id": root, "task_title": f"{tid}/review — Review"},
        ]

    monkeypatch.setattr(harness, "_fetch_run_tasks", fake_tasks)
    monkeypatch.setattr(tick_cache_mod, "_fetch_run_tasks", fake_tasks)
    monkeypatch.setattr(harness_watch, "_ro_rows", lambda *_a, **_k: [])
    r2 = client.post(f"/harness/tickets/{tid}/approve", json={"note": "MR ổn"})
    assert r2.status_code == 200, r2.text
    assert r2.json()["approvedTask"] == "ph_review"
    updates = [p for m, p in counter if m == "orchestration.taskUpdate"
               and p.get("id") == "ph_review"]
    assert updates and updates[0]["status"] == "completed"
    dec = orgs._rows(
        "SELECT decided_by, action FROM gate_decisions WHERE ticket_id=%s", (tid,))
    assert dec and dec[0]["action"] == "approved" and dec[0]["decided_by"] == "owner@x.local"
    # review là phase cuối → sync ngay → ticket done
    assert orgs._rows("SELECT status FROM tickets WHERE id=%s", (tid,))[0]["status"] == "done"


def test_approve_409_không_có_checkpoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    counter: list = []
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "No cp",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    tid = r.json()["ticketId"]
    orgs._exec("UPDATE tickets SET status='running' WHERE id=%s", (tid,))
    root = r.json()["rootTaskId"]

    async def fake_tasks(run_id: str) -> list[dict]:
        return [
            {"id": root, "status": "ready", "parent_id": None},
            {"id": "ph_fix", "status": "ready", "parent_id": root,
             "task_title": f"{tid}/fix — Fix"},
        ]

    monkeypatch.setattr(harness, "_fetch_run_tasks", fake_tasks)
    r2 = client.post(f"/harness/tickets/{tid}/approve")
    assert r2.status_code == 409


def test_inv3_bot_ask_lên_cần_bạn(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """[ASK]/[BLOCKED] bot trong room chưa ai trả lời → finding bot_ask; đã
    trả lời (tin role khác sau nó) → không finding."""
    import sqlite3

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY, room TEXT, sender TEXT, "
        "role TEXT, kind TEXT DEFAULT 'text', payload TEXT, ts INTEGER)"
    )
    con.commit()
    con.close()
    monkeypatch.setattr(harness_watch, "_team_chat_db", lambda: db)

    def seed(room: str, ts_ask: int, ts_reply: int | None) -> None:
        con = sqlite3.connect(db)
        con.execute(
            "INSERT INTO messages (room, sender, role, payload, ts) "
            "VALUES (?,?,?,?,?)",
            (room, "bot-agentos", "bot",
             '{"text":"[ASK] không rõ scope phase fix — chốt giúp"}', ts_ask))
        if ts_reply is not None:
            con.execute(
                "INSERT INTO messages (room, sender, role, payload, ts) "
                "VALUES (?,?,?,?,?)",
                (room, "owner", "owner", '{"text":"[REPLY] làm theo spec"}', ts_reply))
        con.commit()
        con.close()

    seed("epic-1", 1000, None)       # chưa trả lời → finding
    seed("epic-2", 2000, 3000)       # đã trả lời → bỏ qua
    hits = harness_watch.chat_help_findings()
    assert len(hits) == 1 and hits[0]["kind"] == "bot_ask"
    assert hits[0]["room"] == "epic-1"
    assert "[ASK]" in hits[0]["message"]

    seed("epic-1", 4000, None)       # tin hỏi mới hơn reply → finding lại
    hits = harness_watch.chat_help_findings()
    assert hits[0]["room"] == "epic-1"


def test_inv4_bot_bỏ_qua_plan_gate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str, tmp_path
) -> None:
    """Phase bot dispatched mà room chưa có [PLAN] nhãn ticket sau dispatch →
    finding plan_missing; có plan (đúng nhãn, sau mốc) → không finding."""
    import sqlite3
    import time as _time

    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY, room TEXT, sender TEXT, "
        "role TEXT, kind TEXT DEFAULT 'text', payload TEXT, ts INTEGER)"
    )
    con.commit()
    con.close()
    monkeypatch.setattr(harness_watch, "_team_chat_db", lambda: db)

    counter: list = []
    _mock_expander(monkeypatch, counter)

    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Plan gate",
        "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban", "repos": ["agentos"], "botId": "sess_bot1"})
    assert r.status_code == 200, r.text
    body = r.json()
    tid = body["ticketId"]
    orgs._exec("UPDATE tickets SET status='running' WHERE id=%s", (tid,))
    root = body["rootTaskId"]
    dispatched_at = _time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime())
    since_ms = int(_time.mktime(_time.strptime(dispatched_at, "%Y-%m-%d %H:%M:%S")) * 1000)

    async def fake_tasks(run_id: str) -> list[dict]:
        return []

    monkeypatch.setattr(tick_cache_mod, "_fetch_run_tasks", fake_tasks)
    from services.api.bot_detail import _ro_rows as real_ro  # reader sqlite thật

    def fake_ro(db_path, sql, args=()):
        if db_path == db:  # team-chat tmp — đọc thật
            return real_ro(db_path, sql, args)
        if "dispatch_contexts" in sql:  # orchestration db — mock task dispatched
            return [{"id": "ph_fix", "status": "dispatched",
                     "task_title": f"{tid}/fix — Fix", "dispatched_at": dispatched_at}]
        return []

    monkeypatch.setattr(harness_watch, "_ro_rows", fake_ro)
    print("DEBUG patches:", harness_watch._mutate.__name__, harness._mutate.__name__)
    # chưa có [PLAN] → finding
    hits = [f for f in harness_watch.watchdog_findings() if f["kind"] == "plan_missing"]
    assert hits and hits[0]["ticketId"] == tid and hits[0]["room"] == "design"

    # có [PLAN] đúng nhãn sau mốc → hết finding
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO messages (room, sender, role, payload, ts) VALUES (?,?,?,?,?)",
        ("design", "bot-agentos", "bot",
         f'{{"text":"[PLAN] [TICKET:{tid}] sửa nút x — 10 phút"}}', since_ms + 1))
    con.commit()
    con.close()
    hits = [f for f in harness_watch.watchdog_findings() if f["kind"] == "plan_missing"]
    assert hits == []
