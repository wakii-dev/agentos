"""GET /admin/users must not block the event loop nor scale Keycloak calls with users (#1547).

Measured on EKS dev (ain-dev, ~200 users): the old ``async def`` handler made 2 SYNC
role-mapping calls PER user on the event loop (~80 s) ⇒ ``/health`` timed out ⇒ liveness
restarted the pod. Pins: (a) O(roles) calls, not O(users); (b) output identical to the
per-user path; (c) a concurrent ``/health`` answers while the list is slow; (d) the
users-in-role read pages until a short page; (e) no ``async def`` route in
``services/api`` calls the sync admin client. Uses the in-memory fake (no Keycloak).
"""
from __future__ import annotations

import ast
import asyncio
import pathlib
import time

import httpx
import pytest
from fastapi.testclient import TestClient

import services.runtime.keycloak_client as kc_mod
from services.api._admin_users_roles import read_app_roles, resolve_namespaces
from services.api.app import app
from services.api.routes_admin_users import _to_contract
from services.tests.test_admin_users import ADMIN_USERNAME, FakeAdminClient, _headers

_CLIENT_UUID = "api-uuid"
_CLIENT_ROLES = ("finance.approver", "finance.auditor")


class CountingFake(FakeAdminClient):
    """FakeAdminClient + an audience client (client roles) + per-call count and delay."""

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.calls: list[str] = []
        self.client_roles: dict[str, set[str]] = {}  # uid → client-role names
        super().__init__()

    def __getattribute__(self, name):
        attr = object.__getattribute__(self, name)
        if callable(attr) and not name.startswith("_") and name not in {"seed", "add"}:
            def _counted(*a, **kw):
                object.__getattribute__(self, "calls").append(name)
                delay = object.__getattribute__(self, "delay")
                if delay:
                    time.sleep(delay)
                return attr(*a, **kw)
            return _counted
        return attr

    def add(self, username, realm=(), client=()):
        uid = self._add_user(username=username, email=f"{username}@local", name=username,
                             chain="fptshop", roles=["offline_access", *realm])
        self.client_roles[uid] = set(client)
        return uid

    def get_client_uuid(self, client_id):
        return _CLIENT_UUID

    def list_client_roles(self, cuid):
        return [{"id": f"crid-{n}", "name": n} for n in (*_CLIENT_ROLES, "not.an.app.role")]

    def get_user_client_roles(self, uid, cuid):
        return [{"id": f"crid-{n}", "name": n} for n in sorted(self.client_roles.get(uid, ()))]

    def list_members(self, path, operation):
        if path.startswith(f"/clients/{_CLIENT_UUID}/roles/"):
            role = path.rsplit("/", 2)[-2]
            return [{"id": uid} for uid, names in self.client_roles.items() if role in names]
        return super().list_members(path, operation)


def _fake(monkeypatch, n_users: int, delay: float = 0.0) -> CountingFake:
    fake = CountingFake(delay=delay)
    for i in range(n_users):
        fake.add(f"user{i:03d}", realm=["finance.operator"] if i % 2 else [],
                 client=_CLIENT_ROLES[: i % 3])
    monkeypatch.setattr(kc_mod, "get_keycloak_admin_client", lambda: fake)
    fake.calls.clear()
    return fake


def test_list_users_calls_are_o_roles_not_o_users(monkeypatch):
    counts = []
    for n in (5, 60):
        fake = _fake(monkeypatch, n)
        resp = TestClient(app).get("/admin/users", headers=_headers(ADMIN_USERNAME))
        assert resp.status_code == 200 and len(resp.json()) == n + 2
        assert "get_user_realm_roles" not in fake.calls
        assert "get_user_client_roles" not in fake.calls
        counts.append(len(fake.calls))
    assert counts[0] == counts[1], counts


def test_list_users_output_identical_to_per_user_path(monkeypatch):
    fake = _fake(monkeypatch, 12)
    body = TestClient(app).get("/admin/users", headers=_headers(ADMIN_USERNAME)).json()
    ns = resolve_namespaces(fake)
    expected = [_to_contract(u, read_app_roles(fake, u["id"], ns)) for u in fake.list_users()]
    assert body == expected
    assert any(u["roles"] == [] for u in body)  # holders of no app role
    assert any({"finance.operator", "finance.approver"} <= set(u["roles"]) for u in body)


def test_list_users_does_not_block_event_loop(monkeypatch):
    _fake(monkeypatch, 3, delay=0.1)  # ≥ 8 Keycloak calls ⇒ list takes ≥ 0.8 s

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as http:
            t0 = time.perf_counter()
            slow = asyncio.create_task(http.get("/admin/users", headers=_headers(ADMIN_USERNAME)))
            await asyncio.sleep(0.05)  # the list handler is now inside Keycloak I/O
            health = await http.get("/health")
            health_done = time.perf_counter() - t0
            listed = await slow
            return health.status_code, health_done, listed, time.perf_counter() - t0

    code, health_done, listed, total = asyncio.run(scenario())
    assert code == 200 and listed.status_code == 200
    assert total >= 0.7, total
    assert health_done < 0.5, (health_done, total)  # old async handler: ≈ total


@pytest.mark.parametrize("n_users,pages", [(5, [0, 2, 4]), (4, [0, 2, 4]), (0, [0])])
def test_users_in_role_pages_until_short_page(monkeypatch, n_users, pages):
    client = kc_mod.KeycloakAdminClient(client_secret="unit-test")
    client._GROUP_PAGE_MAX = 2
    rows = [{"id": f"u{i}"} for i in range(n_users)]
    seen = []

    def fake_request(method, path, operation, *, params=None, json=None):
        seen.append((path, params["first"], params["max"]))
        page = rows[params["first"]:params["first"] + params["max"]]
        return httpx.Response(200, json=page, request=httpx.Request(method, "http://kc" + path))

    monkeypatch.setattr(client, "_request", fake_request)
    assert client.list_members("/clients/c1/roles/finance.auditor/users",
                               "admin_role_users") == rows
    assert [s[1] for s in seen] == pages
    assert {s[0] for s in seen} == {"/clients/c1/roles/finance.auditor/users"}


def test_users_in_role_404_is_empty(monkeypatch):
    client = kc_mod.KeycloakAdminClient(client_secret="unit-test")
    monkeypatch.setattr(client, "_request", lambda *a, **kw: httpx.Response(
        404, request=httpx.Request("GET", "http://kc/roles/x/users")))
    assert client.list_members("/roles/x/users", "admin_role_users") == []


def test_no_async_route_calls_the_sync_admin_client():
    """Generic guard: the KeycloakAdminClient is SYNC — an ``async def`` in services/api
    that resolves it would run its I/O on the event loop (#1547)."""
    api = pathlib.Path(__file__).resolve().parents[1] / "api"
    offenders = []
    for path in sorted(api.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.AsyncFunctionDef):
                continue
            for node in ast.walk(fn):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name | ast.Attribute)
                        and getattr(node.func, "id", getattr(node.func, "attr", "")) in
                        {"_get_admin_client", "get_keycloak_admin_client"}):
                    offenders.append(f"{path.name}:{fn.name}")
    assert offenders == []
