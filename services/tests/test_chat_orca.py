"""chat_orca — chat thật với worker qua RPC agent.send (Phase 2B)."""  # naming-ignore: tên RPC của orca
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.auth import routes as auth_routes
from services.api import chat_orca, company_live
from services.api.app import app
from services.api.auth.local import hash_password
from services.api.orca_rpc import OrcaRpcError

_ADMIN_HASH = hash_password("pw")
AGENTS = {"agents": [  # naming-ignore: tên method/key RPC của orca
    {"orcaSessionId": "s1", "title": "worker A", "state": "done",
     "lastAssistantMessage": "xong rồi", "updatedAt": 5},
]}


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    calls: list[tuple[str, dict]] = []

    async def fake_rpc(method: str, params: dict) -> dict:
        calls.append((method, params))
        if method == "agent.send":  # naming-ignore: tên method/key RPC của orca
            return {"requestId": "r1"}
        return AGENTS  # naming-ignore: tên method/key RPC của orca
    company_live.reset_worklog()
    auth_routes._login_attempts.clear()
    monkeypatch.setattr(chat_orca, "_rpc", fake_rpc)
    fetched = {"email": "m@x.local", "password_hash": _ADMIN_HASH,
               "display_name": "m", "role": "member"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "m@x.local" else None)
    c = TestClient(app)
    r = c.post("/auth/login", json={"email": "m@x.local", "password": "pw"})
    assert r.status_code == 200, r.text
    c.calls = calls  # type: ignore[attr-defined]
    return c


def test_send_goi_agent_send_dung_params(client: TestClient) -> None:  # naming-ignore: tên method/key RPC của orca
    r = client.post("/chat/s1", json={"text": "hello worker"})
    assert r.status_code == 200, r.text
    assert r.json() == {"requestId": "r1"}
    sends = [(m, pp) for m, pp in client.calls if m == "agent.send"]  # type: ignore[attr-defined]  # naming-ignore: tên method/key RPC của orca
    assert sends[-1] == ("agent.send", {"id": "s1", "text": "hello worker"})  # flat, đúng hợp đồng orca  # naming-ignore: tên method/key RPC của orca


def test_send_text_rong_422(client: TestClient) -> None:
    assert client.post("/chat/s1", json={"text": ""}).status_code == 422


def test_get_tra_state_va_last_message(client: TestClient) -> None:
    r = client.get("/chat/s1")
    assert r.status_code == 200
    body = r.json()
    assert body["state"] == "done"
    assert body["lastAssistantMessage"] == "xong rồi"


def test_get_session_lac_404(client: TestClient) -> None:
    assert client.get("/chat/khong-ton-tai").status_code == 404


def test_send_dem_vao_worklog(client: TestClient) -> None:
    client.post("/chat/s1", json={"text": "a"})
    client.post("/chat/s1", json={"text": "b"})
    assert company_live._worklog["s1"]["chats"] == 2


def test_get_dem_reply_moi(client: TestClient) -> None:
    client.get("/chat/s1")
    assert company_live._worklog["s1"]["replies"] == 1
    client.get("/chat/s1")  # cùng message → không đếm thêm
    assert company_live._worklog["s1"]["replies"] == 1


def test_rpc_hong_502(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(method: str, params: dict) -> dict:
        raise OrcaRpcError("socket closed")
    monkeypatch.setattr(chat_orca, "_rpc", boom)
    assert client.post("/chat/s1", json={"text": "hi"}).status_code == 502
    assert client.get("/chat/s1").status_code == 502


def test_anonymous_401() -> None:
    c = TestClient(app)
    assert c.post("/chat/s1", json={"text": "hi"}).status_code == 401
    assert c.get("/chat/s1").status_code == 401
