"""tk_bbeaaeb3c6 — per-employee session: cap 5 + reuse + LRU close terminal.
PG thật (agentos_dev) qua fixture org_setup; registry table tạo trong test."""

from __future__ import annotations

import anyio
import pytest
from fastapi.testclient import TestClient

from services.api import employee_sessions, employee_sessions_store, orgs
from services.tests.test_harness import _login, client, org_setup  # noqa: F401 — fixtures chung

ORG = "org_test"


@pytest.fixture()
def registry(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    from services.runtime.migrations.employee_sessions import POSTGRES_DDL

    orgs._exec("TRUNCATE employee_sessions")  # dọn garbage từ run cũ (DB test = agentos_dev)
    for ddl in POSTGRES_DDL:
        orgs._exec(ddl)
    _login(client, monkeypatch, "m@x.local", "member")
    orgs._exec(
        "INSERT INTO organizations (id, name, run_id) VALUES (%s,%s,'run_es') "
        "ON CONFLICT (id) DO NOTHING",
        (ORG, ORG),
    )
    orgs._exec(
        "INSERT INTO org_members (org_id, email, org_role) VALUES "
        "(%s,'m@x.local','owner') ON CONFLICT (org_id, email) DO NOTHING",
        (ORG,),
    )


def _add(client: TestClient, bot: str, email: str, session: str) -> object:
    return client.post(f"/orgs/{ORG}/bots/{bot}/employee-sessions", json={
        "employeeEmail": email, "sessionId": session})


def test_reuse_va_cap_5(client: TestClient, registry: None) -> None:
    r1 = _add(client, "bot_a", "e1@x", "sess_e1")
    assert r1.status_code == 200, r1.text
    assert r1.status_code == 200 and r1.json()["reused"] is False
    # reuse: trùng employee → existing session cũ, không tạo mới
    r2 = _add(client, "bot_a", "e1@x", "sess_khac")
    assert r2.status_code == 200 and r2.json()["reused"] is True
    assert r2.json()["session"]["sessionId"] == "sess_e1"
    # điền đến 5 active
    for i in range(2, 6):
        assert _add(client, "bot_a", f"e{i}@x", f"sess_e{i}").status_code == 200
    # thứ 6 → 409 cap
    r6 = _add(client, "bot_a", "e6@x", "sess_e6")
    assert r6.status_code == 409
    # bot khác không bị ảnh hưởng
    assert _add(client, "bot_b", "e1@x", "sess_b1").status_code == 200


def test_lru_close_terminal(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, registry: None
) -> None:
    _add(client, "bot_a", "e1@x", "sess_e1")
    orgs._exec(
        "UPDATE employee_sessions SET terminal_handle='term_es1', "
        "last_active_at=now() - interval '30 hours' WHERE employee_email='e1@x'"
    )
    closed: list[str] = []

    class FakeClient:
        async def call(self, method, params, timeout_s=8):
            closed.append(params.get("terminal"))
            return {}

    import services.api.orca_rpc as orca_rpc_mod

    monkeypatch.setattr(orca_rpc_mod, "get_client", lambda: FakeClient())

    handles = anyio.run(employee_sessions.close_idle_terminals_lru, 24)

    assert handles == ['term_es1']
    assert closed == ['term_es1']
    # session metadata GIỮ — status idle, employee vẫn reuse được
    rows = orgs._rows(
        "SELECT status FROM employee_sessions WHERE employee_email='e1@x'")
    assert rows[0]["status"] == "idle_terminal"
    r = _add(client, "bot_a", "e1@x", "sess_e1")
    assert r.json()["reused"] is True  # reuse sau LRU vẫn hoạt động
