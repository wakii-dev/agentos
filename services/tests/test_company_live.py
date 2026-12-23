"""company_live v3 — bubble=bot, CHỈ chat-kind (terminal bị lọc)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.auth import routes as auth_routes
from services.api import app as app_mod
from services.api import company_live
from services.api.auth.local import hash_password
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
    assert {"d1", "h1"} <= ids          # chat-kind hiện đủ
    assert "c1" not in ids and "v1" not in ids  # terminal bị lọc (không nhắn được)


def test_state_orca_verbatim_laNgoaiEnum_thanh_idle(client: TestClient) -> None:
    body = client.get("/company/live").json()
    by_id = {b["id"]: b for b in body["bots"]}
    assert by_id["d1"]["status"] == "done"
    assert by_id["h1"]["status"] == "idle"      # state lạ → idle trung thực
    assert by_id["h1"]["name"] == "bug-hunter"
    assert by_id["h1"]["repo"] == "bug-hunter"  # workspace làm nhãn phụ


def test_moi_bat_moi_len_truoc(client: TestClient) -> None:
    body = client.get("/company/live").json()
    assert [b["id"] for b in body["bots"]] == ["d1", "h1"]  # updatedAt desc: 10 > 5


def test_worklog_doi_status_dem_changes(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    body = client.get("/company/live").json()
    assert body["bots"][0]["work"]["changes"] == 0  # lần đầu: không tính
    AGENTS[1]["state"] = "working"  # naming-ignore: tên method/key RPC của orca
    body = client.get("/company/live").json()
    dev = next(b for b in body["bots"] if b["id"] == "d1")
    assert dev["work"]["changes"] == 1
    AGENTS[1]["state"] = "done"  # naming-ignore: tên method/key RPC của orca


def test_session_da_xoa_khong_ve_zombie(monkeypatch: pytest.MonkeyPatch) -> None:
    """B xoá "Phiên làm việc" (record gone) nhưng runtime còn giữ RAM → không vẽ."""
    bots = company_live._flat_bots(
        [{"orcaSessionId": "s-live", "kind": "chat", "state": "done", "updatedAt": 1},
         {"orcaSessionId": "s-zombie", "kind": "chat", "state": "done", "updatedAt": 2}],
        known={"s-live"})
    assert [b["id"] for b in bots] == ["s-live"]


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
