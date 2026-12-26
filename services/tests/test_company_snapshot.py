"""Company snapshot (đọc DB teams, fallback mock) + metrics presence."""
from __future__ import annotations

import psycopg as real_psycopg
import pytest
from fastapi.testclient import TestClient

from services.api import auth_routes, company_snapshot
from services.api.app import app
from services.api.auth_local import hash_password

APPKEY = "test-key-for-rbac-suite"


@pytest.fixture(autouse=True)
def _key_env(monkeypatch):
    monkeypatch.setenv("AGENTOS_AUTH_SECRET", APPKEY)
    auth_routes._login_attempts.clear()


_ADMIN_HASH = hash_password("pw")


def _fake_psycopg(monkeypatch, teams):
    class _Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, q, params=None):
            self._rows = teams

        def fetchall(self):
            return self._rows

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self):
            return _Cursor()

    monkeypatch.setattr(company_snapshot, "psycopg", type("P", (), {
        "connect": staticmethod(lambda url: _Conn()),
        "OperationalError": real_psycopg.OperationalError,
    }))


@pytest.fixture()
def admin_client(monkeypatch):
    fetched = {"email": "admin@x.local", "password_hash": _ADMIN_HASH,
               "display_name": "a", "role": "admin"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "admin@x.local" else None)
    with TestClient(app) as c:
        assert c.post("/auth/login", json={"email": "admin@x.local", "password": "pw"}).status_code == 200
        yield c


def test_snapshot_from_db_teams(admin_client, monkeypatch):
    _fake_psycopg(monkeypatch, [("t1", "Alpha", "wakii"), ("t2", "Beta", "wakii")])
    r = admin_client.get("/company/snapshot")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "db"
    assert [p["id"] for p in body["projects"]] == ["wakii"]
    assert len(body["teams"]) == 2
    assert all(b["role"] == "captain" for b in body["bots"])
    assert len(body["bots"]) == 2


def test_snapshot_empty_db_dùng_bots_live(admin_client, monkeypatch):
    """B 2026-12-24 — hết mock: db teams trống → bots thật từ runtime."""  # naming-ignore: tên method/key RPC của runtime
    _fake_psycopg(monkeypatch, [])
    from services.api import company_live  # naming-ignore: tên method/key RPC của runtime

    async def fake_agents():  # naming-ignore: tên method/key RPC của orca
        return [{"orcaSessionId": "s1", "title": "AgentOS", "kind": "chat",  # naming-ignore: tên field/key RPC của orca
                 "state": "done", "updatedAt": 1}]  # naming-ignore: tên field/key RPC của orca

    monkeypatch.setattr(company_live, "_fetch_agents", fake_agents)  # naming-ignore: tên method/key RPC của runtime
    monkeypatch.setattr(company_live, "_known_sessions", lambda: None)
    r = admin_client.get("/company/snapshot")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "orca"
    assert [b["id"] for b in body["bots"]] == ["AgentOS"]  # group theo title


def test_snapshot_db_error_orca_lỗi_vẫn_200_bots_rỗng(admin_client, monkeypatch):
    class _Broken:
        def __enter__(self):
            raise real_psycopg.OperationalError("db down")

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(company_snapshot, "psycopg", type("P", (), {
        "connect": staticmethod(lambda url: _Broken()),
        "OperationalError": real_psycopg.OperationalError,
    }))
    from services.api import company_live

    async def boom():
        raise company_live.OrcaRpcError("orca down")

    monkeypatch.setattr(company_live, "_fetch_agents", boom)  # naming-ignore: tên method/key RPC của runtime
    r = admin_client.get("/company/snapshot")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "orca"
    assert body["bots"] == []


def test_metrics_registered():
    from prometheus_client import REGISTRY
    names = {m.name for m in REGISTRY.collect()}
    assert "agentos_company_snapshot_fetches" in names  # Counter family bỏ _total
    assert "agentos_company_teams" in names
    assert "agentos_company_bots" in names
