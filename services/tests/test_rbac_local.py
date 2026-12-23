"""RBAC local (Phase 1.5): guard _require_role + endpoint /auth/users admin-only."""
from __future__ import annotations

import psycopg as real_psycopg
import pytest
from fastapi.testclient import TestClient

from services.api.auth import routes as auth_routes
from services.api.app import app
from services.api.auth.local import hash_password
from services.api.auth.rbac import can

APP_SECRET = "test-secret-for-rbac"


@pytest.fixture(autouse=True)
def _secret_env(monkeypatch):
    monkeypatch.setenv("AGENTOS_AUTH_SECRET", APP_SECRET)
    auth_routes._login_attempts.clear()


_ADMIN_HASH = hash_password("pw")


@pytest.fixture()
def client(monkeypatch):
    fetched = {"email": "admin@x.local", "password_hash": _ADMIN_HASH,
               "display_name": "a", "role": "admin"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "admin@x.local" else None)
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, pw: str) -> None:
    r = client.post("/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text


def test_permission_matrix_fail_closed():
    assert can("admin", "users.create")
    assert not can("member", "users.create")
    assert not can("admin", "action-khong-ton-tai")
    assert not can("role-la", "chat.read")


def test_anonymous_cannot_create_user(client):
    r = client.post("/auth/users", json={"email": "a@b.c", "password": "x"})
    assert r.status_code == 401


def test_member_cannot_create_or_list_users(client, monkeypatch):
    member = {"email": "m@x.local", "password_hash": hash_password("pw"),
              "display_name": "m", "role": "member"}
    monkeypatch.setattr(auth_routes, "_fetch_user", lambda email: member if email == "m@x.local" else None)
    _login(client, "m@x.local", "pw")
    assert client.post("/auth/users", json={"email": "n@x.local", "password": "x"}).status_code == 403
    assert client.get("/auth/users").status_code == 403


class _FakeCursor:
    """Fake cursor: COUNT(*) → tuple, INSERT..RETURNING → role, SELECT rows."""

    def __init__(self, rows):
        self._rows = rows
        self._row = (1,)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, q, params=None):
        if "COUNT(*)" in q:
            self._row = (1,)
        elif "RETURNING" in q:
            self._row = (params[3],)
        else:
            self._row = None

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


class _FakeConn:
    def __init__(self, rows=None):
        self._rows = rows or []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        return _FakeCursor(self._rows)


def _fake_psycopg(monkeypatch, rows=None, raise_on_insert: bool = False):
    cursor = None

    class _Cursor(_FakeCursor):
        def execute(self, q, params=None):
            if raise_on_insert and "RETURNING" in q:
                raise real_psycopg.errors.UniqueViolation("dup")
            super().execute(q, params)

    class _Conn(_FakeConn):
        def cursor(self):
            nonlocal cursor
            cursor = _Cursor(rows)
            return cursor

    import services.api.auth.routes as ar
    monkeypatch.setattr(ar, "psycopg", type("P", (), {
        "connect": staticmethod(lambda url: _Conn()),
        "errors": real_psycopg.errors,
    }))


def test_admin_creates_and_lists_users(client, monkeypatch):
    _fake_psycopg(monkeypatch, rows=[("a@x.local", "a", "admin", "2026-12-22T00:00:00")])
    _login(client, "admin@x.local", "pw")
    r = client.post("/auth/users", json={"email": "new@x.local", "password": "pw2"})
    assert r.status_code == 200 and r.json()["email"] == "new@x.local"
    r = client.get("/auth/users")
    assert r.status_code == 200
    assert "password_hash" not in str(r.json())


def test_create_user_duplicate_409(client, monkeypatch):
    _fake_psycopg(monkeypatch, raise_on_insert=True)
    _login(client, "admin@x.local", "pw")
    r = client.post("/auth/users", json={"email": "dup@x.local", "password": "x"})
    assert r.status_code == 409
