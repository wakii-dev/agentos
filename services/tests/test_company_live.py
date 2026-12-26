"""company_live v4 (tk_a28434b2eb) — 1 BOT = 1 quả cầu (group theo định danh
bot runtime), bóng session bên trong; CHỈ chat-kind (terminal bị lọc)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_mod, auth_routes
from services.api import company_live
from services.api.auth_local import hash_password
from services.api.orca_rpc import OrcaRpcError

AGENTS = [  # naming-ignore: tên method/key RPC của orca
    {"orcaSessionId": "c1", "title": "Captain trực room", "agent": "claude", "kind": "terminal",  # naming-ignore: tên method/key RPC của orca
     "state": "working", "repo": "agentos", "workspace": "feat/x",
     "worktreeId": "id::/wt/agentos", "updatedAt": 20},
    {"orcaSessionId": "d1", "title": "Dev", "agent": "claude", "kind": "chat",  # naming-ignore: tên method/key RPC của orca
     "state": "done", "repo": "agentos", "workspace": "feat/x",
     "worktreeId": "id::/wt/agentos", "updatedAt": 10},
    {"orcaSessionId": "v1", "title": "Captain vinext", "agent": "claude", "kind": "terminal",  # naming-ignore: tên method/key RPC của orca
     "state": "blocked", "repo": "vinext", "workspace": "feat/y",
     "worktreeId": "id::/wt/vinext", "updatedAt": 30},
    {"orcaSessionId": "h1", "title": "bug-hunter", "agent": "claude", "kind": "chat",  # naming-ignore: tên method/key RPC của orca
     "state": "trang-thai-ngoai-enum", "workspace": "bug-hunter", "updatedAt": 5},
]


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    async def fake_fetch():
        return AGENTS  # naming-ignore: tên method/key RPC của orca
    auth_routes._login_attempts.clear()
    company_live.reset_worklog()
    monkeypatch.setattr(company_live, "_fetch_agents", fake_fetch)  # naming-ignore: tên method/key RPC của orca
    monkeypatch.setattr(company_live, "_known_sessions", lambda: None)
    fetched = {"email": "m@x.local", "password_hash": hash_password("pw"),
               "display_name": "m", "role": "member"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "m@x.local" else None)
    c = TestClient(app_mod.app)
    r = c.post("/auth/login", json={"email": "m@x.local", "password": "pw"})
    assert r.status_code == 200, r.text
    return c



def test_chi_show_bot_chat_terminal_bi_loc(client: TestClient) -> None:
    body = client.get("/company/live").json()
    assert body["source"] == "orca"
    ids = {b["id"] for b in body["bots"]}
    assert ids == {"claude"}            # 1 BOT = 1 quả cầu (group theo định danh bot)
    claude = body["bots"][0]
    sids = {x["sessionId"] for x in claude["sessions"]}
    assert {"d1", "h1"} <= sids         # bóng session: chat-kind hiện đủ
    assert "c1" not in sids and "v1" not in sids  # terminal bị lọc (không nhắn được)


def test_status_bot_tong_hop_va_bong_session(client: TestClient) -> None:
    body = client.get("/company/live").json()
    by_id = {b["id"]: b for b in body["bots"]}
    claude = by_id["claude"]
    # d1 done, h1 state lạ → idle, không working → tổng = ưu tiên blocked>waiting>
    # done>idle → "done" (session d1 done)
    assert claude["status"] == "done"
    st = {x["sessionId"]: x["status"] for x in claude["sessions"]}
    assert st["d1"] == "done"
    assert st["h1"] == "idle"           # state lạ → idle trung thực
    assert claude["name"] == "claude"   # tên bot 1 lần, không trùng session


def test_bot_working_khi_mot_session_working(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    AGENTS[3]["state"] = "working"  # naming-ignore: tên method/key RPC của orca
    body = client.get("/company/live").json()
    assert body["bots"][0]["status"] == "working"  # ≥1 session working → bot working
    AGENTS[3]["state"] = "trang-thai-ngoai-enum"  # naming-ignore: tên method/key RPC của orca


def test_moi_bat_moi_len_truoc(client: TestClient) -> None:
    body = client.get("/company/live").json()
    # sessions sort updatedAt desc: d1 (10) trước h1 (5); chỉ 1 bot group claude
    assert [b["id"] for b in body["bots"]] == ["claude"]
    assert [x["sessionId"] for x in body["bots"][0]["sessions"]] == ["d1", "h1"]


def test_worklog_per_session_dem_changes(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    body = client.get("/company/live").json()
    assert body["bots"][0]["work"]["changes"] == 0  # lần đầu: không tính
    AGENTS[1]["state"] = "working"  # naming-ignore: tên method/key RPC của orca
    body = client.get("/company/live").json()
    dev = body["bots"][0]  # group claude
    assert dev["work"]["changes"] == 1  # worklog per-session, bot = tổng
    AGENTS[1]["state"] = "done"  # naming-ignore: tên method/key RPC của orca


def test_session_da_xoa_khong_ve_zombie(monkeypatch: pytest.MonkeyPatch) -> None:
    """B xoá "Phiên làm việc" (record gone) nhưng runtime còn giữ RAM → không vẽ."""
    bots = company_live._group_bots(
        [{"orcaSessionId": "s-live", "kind": "chat", "state": "done", "updatedAt": 1},
         {"orcaSessionId": "s-zombie", "kind": "chat", "state": "done", "updatedAt": 2}],
        known={"s-live"})
    assert [b["id"] for b in bots] == ["bot"]  # group theo định danh bot (mặc định "bot")
    assert [x["sessionId"] for x in bots[0]["sessions"]] == ["s-live"]  # zombie không vẽ


def test_rpc_hong_503(monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom():
        raise OrcaRpcError("runtime socket closed")
    auth_routes._login_attempts.clear()
    monkeypatch.setattr(company_live, "_fetch_agents", boom)  # naming-ignore: tên method/key RPC của orca
    fetched = {"email": "m@x.local", "password_hash": hash_password("pw"),
               "display_name": "m", "role": "member"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "m@x.local" else None)
    c = TestClient(app_mod.app)
    c.post("/auth/login", json={"email": "m@x.local", "password": "pw"})
    assert c.get("/company/live").status_code == 503


@pytest.fixture(autouse=True)
def _clear_live_cache():
    """(tk churn 26/12) TTL cache module-level — sạch giữa các test."""
    company_live._live_cache = None
    yield
    company_live._live_cache = None
