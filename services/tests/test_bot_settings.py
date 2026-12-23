"""bot_settings — launch bot + settings whitelist (giống app orca)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.auth import routes as auth_routes
from services.api.config import bot_settings
from services.api.app import app
from services.api.auth.local import hash_password

_ADMIN_HASH = hash_password("pw")


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    calls: list[tuple[str, dict, dict | None]] = []

    async def fake_rpc(method: str, params: dict, envelope: dict | None = None) -> dict:
        calls.append((method, params, envelope))
        if method == "settings.get":
            return {"settings": {"defaultTuiAgent": "claude", "secretKey": "x",  # naming-ignore: tên method/key RPC của orca
                                 "nestedWorkerMaxDepth": 4}}
        if method == "settings.update":
            return {"settings": dict(params)}
        return {"status": "accepted", "receipt": {"requestId": "r9"}}
    monkeypatch.setattr(bot_settings, "_rpc", fake_rpc)
    fetched = {"email": "m@x.local", "password_hash": _ADMIN_HASH,
               "display_name": "m", "role": "member"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "m@x.local" else None)
    c = TestClient(app)
    c.calls = calls  # type: ignore[attr-defined]
    return c


def _login(c: TestClient) -> None:
    auth_routes._login_attempts.clear()
    r = c.post("/auth/login", json={"email": "m@x.local", "password": "pw"})
    assert r.status_code == 200, r.text


def test_get_loc_whitelist_only(client: TestClient) -> None:
    _login(client)
    body = client.get("/orca-settings").json()
    assert "defaultTuiAgent" in body["settings"]  # naming-ignore: tên method/key RPC của orca
    assert "secretKey" not in body["settings"]        # ngoài whitelist bị lọc
    assert body["schema"]["nestedWorkerMaxDepth"] == "int"


def test_launch_dung_params_va_envelope(client: TestClient) -> None:
    _login(client)
    r = client.post("/bots/launch", json={
        "agent": "claude", "worktree": "path:/wt", "model": "m1", "effort": "high",  # naming-ignore: tên method/key RPC của orca
        "surface": "chat", "prompt": "làm việc"})
    assert r.status_code == 200, r.text
    method, params, envelope = client.calls[-1]  # type: ignore[attr-defined]
    assert method == "agent.launch"  # naming-ignore: tên method/key RPC của orca
    assert params["agent"] == "claude" and params["model"] == "m1"  # naming-ignore: tên method/key RPC của orca
    assert envelope and envelope["orchestrationRequestId"]  # mutation cần khoá idempotency


def test_launch_agent_lac_400(client: TestClient) -> None:  # naming-ignore: tên method/key RPC của orca
    _login(client)
    assert client.post("/bots/launch", json={"agent": "__x__"}).status_code == 400  # naming-ignore: tên method/key RPC của orca


def test_launch_effort_khong_model_400(client: TestClient) -> None:
    _login(client)
    assert client.post("/bots/launch", json={"agent": "claude", "effort": "high"}).status_code == 400  # naming-ignore: tên method/key RPC của orca


def test_patch_key_ngoai_whitelist_400(client: TestClient) -> None:
    _login(client)
    r = client.patch("/orca-settings", json={"patch": {"secretKey": "x"}})
    assert r.status_code == 400


def test_patch_goi_settings_update_flat(client: TestClient) -> None:
    _login(client)
    r = client.patch("/orca-settings", json={"patch": {"nestedWorkerMaxDepth": 6}})
    assert r.status_code == 200
    method, params, _ = client.calls[-1]  # type: ignore[attr-defined]
    assert method == "settings.update"
    assert params == {"nestedWorkerMaxDepth": 6}  # FLAT patch — đúng hợp đồng orca
