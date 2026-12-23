"""Repo settings API (Lô 2): CRUD repos admin-only + audit mandatory."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.auth import routes as auth_routes
from services.api import repo_admin
from services.api.app import app
from services.api.auth.local import hash_password

APPKEY = "test-key-for-rbac-suite"


@pytest.fixture(autouse=True)
def _key_env(monkeypatch):
    monkeypatch.setenv("AGENTOS_AUTH_SECRET", APPKEY)
    auth_routes._login_attempts.clear()


_ADMIN_HASH = hash_password("pw")
_AUDIT: list[tuple] = []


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
        if "FROM repos ORDER" in q:
            self._rows = [("r1", "api-core", "git@x", "t1", "weaver-1", "2026-12-22T00:00:00")]
        elif "INSERT INTO repos" in q or "UPDATE repos" in q:
            self.rowcount = 1
        elif "DELETE FROM repos" in q:
            self.rowcount = 1 if params and params[0] == "r1" else 0
        elif "INSERT INTO admin_audit" in q:
            _AUDIT.append(params)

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


@pytest.fixture()
def admin_client(monkeypatch):
    fetched = {"email": "admin@x.local", "password_hash": _ADMIN_HASH,
               "display_name": "a", "role": "admin"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "admin@x.local" else None)
    monkeypatch.setattr(repo_admin, "psycopg", type("P", (), {
        "connect": staticmethod(lambda url: _FakeConn()),
    }))
    with TestClient(app) as c:
        assert c.post("/auth/login", json={"email": "admin@x.local", "password": "pw"}).status_code == 200
        yield c


def test_member_blocked(admin_client, monkeypatch):
    member = {"email": "m@x.local", "password_hash": hash_password("pw"),
              "display_name": "m", "role": "member"}
    monkeypatch.setattr(auth_routes, "_fetch_user", lambda e: member if e == "m@x.local" else None)
    _login(admin_client, "m@x.local", "pw")
    assert admin_client.get("/repos").status_code == 403
    assert admin_client.post("/repos", json={"name": "x"}).status_code == 403


def _login(client, email, pw):
    assert client.post("/auth/login", json={"email": email, "password": pw}).status_code == 200


def test_admin_crud_and_audit(admin_client):
    _AUDIT.clear()
    r = admin_client.get("/repos")
    assert r.status_code == 200 and r.json()["repos"][0]["bot"] == "weaver-1"

    r = admin_client.post("/repos", json={"name": "fe-portal", "url": "git@fe", "team_id": "t1"})
    assert r.status_code == 200 and r.json()["ok"] is True

    r = admin_client.patch("/repos/r1", json={"bot": "mason-2"})
    assert r.status_code == 200

    r = admin_client.delete("/repos/r1")
    assert r.status_code == 200

    actions = [a[1] for a in _AUDIT]
    assert actions == ["repo.create", "repo.update", "repo.delete"]


def test_update_missing_repo_404(admin_client):
    class _NoRow(_FakeCursor):
        def execute(self, q, params=None):
            self.rowcount = 0

    class _NoConn(_FakeConn):
        def cursor(self):
            return _NoRow()

    saved = repo_admin.psycopg
    repo_admin.psycopg = type("P", (), {"connect": staticmethod(lambda url: _NoConn())})
    try:
        assert admin_client.patch("/repos/none", json={"name": "x"}).status_code == 404
        assert admin_client.delete("/repos/none").status_code == 404
    finally:
        repo_admin.psycopg = saved


def test_create_requires_name(admin_client):
    assert admin_client.post("/repos", json={"url": "git@x"}).status_code == 400
