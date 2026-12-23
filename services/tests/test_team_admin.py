"""Team settings API (Phase 3 slice): CRUD team admin-only + audit mandatory."""
from __future__ import annotations

import psycopg as real_psycopg
import pytest
from fastapi.testclient import TestClient

from services.api.auth import routes as auth_routes
from services.api import team_admin
from services.api.app import app
from services.api.auth.local import hash_password

APP_SECRET = "test-secret-for-rbac"


@pytest.fixture(autouse=True)
def _secret_env(monkeypatch):
    monkeypatch.setenv("AGENTOS_AUTH_SECRET", APP_SECRET)
    auth_routes._login_attempts.clear()


_ADMIN_HASH = hash_password("pw")
_AUDIT_ROWS: list[tuple] = []


class _FakeCursor:
    def __init__(self):
        self._row = (1,)
        self._rows: list = []
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, q, params=None):
        if "FROM teams ORDER" in q:
            self._rows = [("t1", "Alpha", "wakii", "2026-12-22T00:00:00")]
        elif "INSERT INTO teams" in q:
            self.rowcount = 1
        elif "DELETE FROM teams" in q:
            self.rowcount = 1 if params and params[0] == "t1" else 0
        elif "UPDATE teams" in q:
            self.rowcount = 1 if params and params[-1] == "t1" else 0
        elif "INSERT INTO admin_audit" in q:
            _AUDIT_ROWS.append(params)

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


class _FakeConn:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        return _FakeCursor()


def _fake_psycopg(monkeypatch):
    import services.api.team_admin as ta
    monkeypatch.setattr(ta, "psycopg", type("P", (), {
        "connect": staticmethod(lambda url: _FakeConn()),
    }))


@pytest.fixture()
def admin_client(monkeypatch):
    fetched = {"email": "admin@x.local", "password_hash": _ADMIN_HASH,
               "display_name": "a", "role": "admin"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "admin@x.local" else None)
    _fake_psycopg(monkeypatch)
    with TestClient(app) as c:
        _login(c, "admin@x.local", "pw")
        yield c


def _login(client: TestClient, email: str, pw: str) -> None:
    r = client.post("/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text


def test_anonymous_list_teams_401(client=None):
    with TestClient(app) as c:
        assert c.get("/teams").status_code == 401


def test_member_cannot_manage_teams(admin_client, monkeypatch):
    member = {"email": "m@x.local", "password_hash": hash_password("pw"),
              "display_name": "m", "role": "member"}
    monkeypatch.setattr(auth_routes, "_fetch_user", lambda e: member if e == "m@x.local" else None)
    _login(admin_client, "m@x.local", "pw")
    assert admin_client.get("/teams").status_code == 403
    assert admin_client.post("/teams", json={"name": "X"}).status_code == 403
    assert admin_client.delete("/teams/t1").status_code == 403


def test_admin_lists_teams(admin_client):
    r = admin_client.get("/teams")
    assert r.status_code == 200
    assert r.json()["teams"][0]["name"] == "Alpha"


def test_admin_creates_team_writes_audit(admin_client):
    _AUDIT_ROWS.clear()
    r = admin_client.post("/teams", json={"name": "Beta", "project": "wakii"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert _AUDIT_ROWS, "mutation phải ghi admin_audit"
    assert _AUDIT_ROWS[0][1] == "team.create"


def test_admin_updates_missing_team_404(admin_client):
    class _NoRow(_FakeCursor):
        def execute(self, q, params=None):
            self.rowcount = 0

    class _NoConn(_FakeConn):
        def cursor(self):
            return _NoRow()

    import services.api.team_admin as ta
    admin_client._transport.app  # noqa: B018 — giữ client
    ta_psycopg = ta.psycopg
    ta.psycopg = type("P", (), {"connect": staticmethod(lambda url: _NoConn())})
    try:
        assert admin_client.patch("/teams/none", json={"name": "X"}).status_code == 404
    finally:
        ta.psycopg = ta_psycopg


def test_admin_deletes_team(admin_client):
    r = admin_client.delete("/teams/t1")
    assert r.status_code == 200 and r.json()["ok"] is True
