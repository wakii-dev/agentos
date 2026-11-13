"""Admin Users (Keycloak-backed) API tests — spec admin-users-keycloak.html.

The Keycloak Admin REST client is replaced with an in-memory fake
(``FakeAdminClient``) by monkeypatching
``services.runtime.keycloak_client.get_keycloak_admin_client`` (the same getter
the router resolves at request time). No real Keycloak is needed.

Covers: GET shape + roles∩VALID_ROLES (super-admin sees all tenants); POST
create + validation (422 bad role, 409 dup); PUT roles multi-role reconcile
(adds/removes only VALID_ROLES, leaves system roles intact); SELF_LOCKOUT 409;
SELF_DISABLE 409; 403 for a non-admin; 503 when the admin client is unavailable.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import services.runtime.keycloak_client as kc_mod
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.keycloak_client import KeycloakConflictError

# The dev admin user (SEED_USERS) — its username drives anti-lockout.
ADMIN_USERNAME = "admin.platform"


def _headers(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


class FakeAdminClient:
    """In-memory stand-in for KeycloakAdminClient.

    Holds users keyed by id; each user has a ``_roles`` list of role-name strings
    (mix of app-roles + system roles to prove only app-roles are reconciled)."""

    def __init__(self) -> None:
        self._seq = 0
        self.users: dict[str, dict] = {}
        # Realm role catalog → RoleRep (id from name; deterministic).
        self._role_ids: dict[str, str] = {}
        # Realm group catalog (path → GroupRep) + direct memberships (uid → {gid}).
        self.groups: dict[str, dict] = {
            path: {"id": f"gid-{path.strip('/').replace('/', '-')}", "name": path.rsplit("/", 1)[-1],
                   "path": path}
            for path in ("/chains", "/chains/fptshop", "/chains/long_chau",
                         "/chains/fptshop/hq", "/finance.operator")
        }
        self.members: dict[str, set[str]] = {}
        self.seed()

    # ── seeding helpers ─────────────────────────────────────────────────────
    def _rid(self, name: str) -> str:
        return self._role_ids.setdefault(name, f"rid-{name}")

    def _add_user(self, *, username, email, name, chain, roles, enabled=True,
                  department=None):
        self._seq += 1
        uid = f"uid-{self._seq}"
        attrs = {"chain": [chain]}
        if department:
            attrs["department"] = [department]
        self.users[uid] = {
            "id": uid, "username": username, "email": email, "name": name,
            "enabled": enabled, "attributes": attrs,
            "_roles": list(roles),
        }
        return uid

    def seed(self) -> None:
        # The calling admin (platform.admin) — must exist for anti-lockout lookups.
        self._add_user(
            username=ADMIN_USERNAME, email="admin@local", name="Platform Admin",
            chain="long_chau",
            roles=["platform.admin", "default-roles-ho-agentos", "offline_access"])
        # A fptshop user with an app-role + system roles.
        self._add_user(
            username="finance.lead", email="lead@local", name="Finance Lead",
            chain="fptshop", department="Finance",
            roles=["finance.operator", "offline_access", "uma_authorization"])

    # ── KeycloakAdminClient surface ─────────────────────────────────────────
    def list_users(self, first=0, max=200, search=None):
        rows = list(self.users.values())
        if search:
            rows = [u for u in rows if search.lower() in u["username"].lower()]
        return [
            {k: v for k, v in u.items() if k != "_roles"}
            for u in rows[first:first + max]
        ]

    def get_user(self, uid):
        u = self.users[uid]
        return {k: v for k, v in u.items() if k != "_roles"}

    def get_user_realm_roles(self, uid):
        return [{"id": self._rid(n), "name": n} for n in self.users[uid]["_roles"]]

    def get_realm_role(self, name):
        return {"id": self._rid(name), "name": name}

    def list_realm_roles(self):
        names = sorted({n for u in self.users.values() for n in u["_roles"]})
        return [{"id": self._rid(n), "name": n} for n in names]

    def list_members(self, path, operation):
        # users-in-role (#1547 bulk read): realm ``/roles/{r}/users`` only (no client).
        role = path.rsplit("/", 2)[-2]
        return [{"id": u["id"], "username": u["username"]}
                for u in self.users.values() if role in u["_roles"]]

    def get_client_uuid(self, client_id):
        # This fake models REALM roles only: no audience client → the product's
        # realm-only namespace (_admin_users_roles.resolve_namespaces), so the
        # client-role calls are never reached.
        return None

    def create_user(self, payload):
        if any(u["username"] == payload["username"] for u in self.users.values()):
            raise KeycloakConflictError("dup")
        self._seq += 1
        uid = f"uid-{self._seq}"
        self.users[uid] = {
            "id": uid, "username": payload["username"], "email": payload.get("email", ""),
            "name": payload.get("firstName", ""), "enabled": payload.get("enabled", True),
            "attributes": payload.get("attributes", {}), "_roles": [],
        }
        return uid

    def set_user_password(self, uid, password, temporary=True):
        self.users[uid].setdefault("_pw", []).append((password, temporary))

    def delete_user(self, uid):
        self.users.pop(uid, None)

    def set_user_enabled(self, uid, enabled):
        self.users[uid]["enabled"] = enabled

    def add_realm_roles(self, uid, roles):
        for r in roles:
            if r["name"] not in self.users[uid]["_roles"]:
                self.users[uid]["_roles"].append(r["name"])

    def remove_realm_roles(self, uid, roles):
        names = {r["name"] for r in roles}
        self.users[uid]["_roles"] = [
            n for n in self.users[uid]["_roles"] if n not in names]

    # groups (Keycloak: /group-by-path, /users/{id}/groups)
    def get_group_by_path(self, path):
        return self.groups.get(path)

    def _group(self, gid):
        return next(g for g in self.groups.values() if g["id"] == gid)

    def get_user_groups(self, uid):
        return [dict(self._group(gid)) for gid in sorted(self.members.get(uid, set()))]

    def add_user_to_group(self, uid, gid):
        self.members.setdefault(uid, set()).add(gid)

    def remove_user_from_group(self, uid, gid):
        self.members.get(uid, set()).discard(gid)

    def group_paths(self, uid):
        return sorted(self._group(gid)["path"] for gid in self.members.get(uid, set()))


@pytest.fixture
def fake(monkeypatch):
    client = FakeAdminClient()
    monkeypatch.setattr(kc_mod, "get_keycloak_admin_client", lambda: client)
    return client


@pytest.fixture
def admin_client():
    return TestClient(app)


# ── GET /admin/users ────────────────────────────────────────────────────────

def test_list_users_shape_and_roles_intersection(fake, admin_client):
    resp = admin_client.get("/admin/users", headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)  # bare JSON array
    by_user = {u["username"]: u for u in body}
    # super-admin sees ALL tenants (fptshop + long_chau)
    assert {"admin.platform", "finance.lead"} <= set(by_user)
    lead = by_user["finance.lead"]
    assert set(lead) == {"id", "username", "name", "email", "department",
                         "chain", "roles", "enabled"}
    assert lead["chain"] == "fptshop"
    assert lead["department"] == "Finance"
    # roles = app-roles only (system roles filtered out)
    assert lead["roles"] == ["finance.operator"]
    assert lead["enabled"] is True


def test_list_users_requires_admin(fake, admin_client):
    resp = admin_client.get("/admin/users", headers=_headers("finance.lead"))
    assert resp.status_code == 403


# ── POST /admin/users ─────────────────────────────────────────────────────────

def test_create_user_ok(fake, admin_client):
    body = {"username": "new.user", "email": "new.user@frt.vn", "name": "New User",
            "chain": "fptshop", "roles": ["finance.operator"]}
    resp = admin_client.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 201
    uid = resp.json()["id"]
    created = fake.users[uid]
    assert created["username"] == "new.user"
    assert created["_roles"] == ["finance.operator"]
    assert created["attributes"]["chain"] == ["fptshop"]
    assert created.get("_pw")  # a (temporary) password was set


def test_create_user_accepts_tldless_internal_email(fake, admin_client):
    # Regression: the realm's own users use TLD-less internal addresses
    # (e.g. finance.lead@local); create must accept that format, not 422 it.
    body = {"username": "intern.user", "email": "intern.user@local", "name": "Intern",
            "chain": "fptshop", "roles": ["finance.operator"]}
    resp = admin_client.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 201, resp.text


def test_create_user_bad_email_422(fake, admin_client):
    # Still reject a genuinely malformed email (no @, or empty domain/local).
    for bad in ("noatsign", "@local", "user@", "a b@local"):
        resp = admin_client.post(
            "/admin/users",
            json={"username": "x", "email": bad, "chain": "fptshop", "roles": ["finance.operator"]},
            headers=_headers(ADMIN_USERNAME),
        )
        assert resp.status_code == 422, f"{bad!r} should 422, got {resp.status_code}"


def test_create_user_bad_role_422(fake, admin_client):
    body = {"username": "x", "email": "x@frt.vn", "chain": "fptshop",
            "roles": ["not.a.role"]}
    resp = admin_client.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 422


def test_create_user_bad_chain_422(fake, admin_client):
    body = {"username": "x", "email": "x@frt.vn", "chain": "nope",
            "roles": ["finance.operator"]}
    resp = admin_client.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 422


def test_create_user_bad_email_422(fake, admin_client):
    body = {"username": "x", "email": "not-an-email", "chain": "fptshop", "roles": []}
    resp = admin_client.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 422


def test_create_user_rolls_back_on_post_step_failure(fake, admin_client):
    # If a post-create step (password) fails, the half-created user must be
    # rolled back (deleted) so a retry doesn't hit 409 → 503, no orphan left.
    def _boom(uid, password, temporary=True):
        raise RuntimeError("keycloak reset-password 500")
    fake.set_user_password = _boom
    body = {"username": "halfbaked", "email": "half@frt.vn", "chain": "fptshop",
            "roles": ["finance.operator"]}
    resp = admin_client.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 503
    # orphan was cleaned up (no user named halfbaked remains)
    assert not any(u["username"] == "halfbaked" for u in fake.users.values())


def test_create_user_duplicate_409(fake, admin_client):
    body = {"username": "finance.lead", "email": "dup@frt.vn", "chain": "fptshop",
            "roles": []}
    resp = admin_client.post("/admin/users", json=body, headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 409


# ── PUT /admin/users/{id}/roles ───────────────────────────────────────────────

def test_set_roles_reconcile_only_app_roles(fake, admin_client):
    uid = next(u for u, v in fake.users.items() if v["username"] == "finance.lead")
    # Desired multi-role set: add finance.approver, keep finance.operator? No —
    # desired = {finance.approver} → operator removed, approver added; system roles
    # (offline_access, uma_authorization) must remain untouched.
    body = {"roles": ["finance.approver"]}
    resp = admin_client.put(f"/admin/users/{uid}/roles", json=body,
                            headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 200
    roles = fake.users[uid]["_roles"]
    assert "finance.approver" in roles
    assert "finance.operator" not in roles  # removed (was an app-role)
    # system roles untouched
    assert "offline_access" in roles
    assert "uma_authorization" in roles


def test_set_roles_multi_add(fake, admin_client):
    uid = next(u for u, v in fake.users.items() if v["username"] == "finance.lead")
    body = {"roles": ["finance.operator", "finance.approver", "finance.auditor"]}
    resp = admin_client.put(f"/admin/users/{uid}/roles", json=body,
                            headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 200
    roles = set(fake.users[uid]["_roles"])
    assert {"finance.operator", "finance.approver", "finance.auditor"} <= roles
    assert {"offline_access", "uma_authorization"} <= roles


def test_set_roles_bad_role_422(fake, admin_client):
    uid = next(u for u, v in fake.users.items() if v["username"] == "finance.lead")
    resp = admin_client.put(f"/admin/users/{uid}/roles", json={"roles": ["bogus"]},
                            headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 422


def test_set_roles_self_lockout_409(fake, admin_client):
    # The admin removing platform.admin from THEMSELVES → 409 SELF_LOCKOUT.
    uid = next(u for u, v in fake.users.items() if v["username"] == ADMIN_USERNAME)
    resp = admin_client.put(f"/admin/users/{uid}/roles", json={"roles": ["finance.operator"]},
                            headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 409
    assert resp.json()["code"] == "SELF_LOCKOUT"
    # platform.admin still present (unchanged)
    assert "platform.admin" in fake.users[uid]["_roles"]


def test_set_roles_other_admin_can_be_changed(fake, admin_client):
    # Removing platform.admin from a DIFFERENT user is allowed (only self is guarded).
    other = fake._add_user(username="other.admin", email="oa@local",
                           name="Other Admin", chain="fptshop",
                           roles=["platform.admin", "offline_access"])
    resp = admin_client.put(f"/admin/users/{other}/roles",
                            json={"roles": ["finance.operator"]},
                            headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 200
    assert "platform.admin" not in fake.users[other]["_roles"]


def test_set_roles_requires_admin(fake, admin_client):
    uid = next(iter(fake.users))
    resp = admin_client.put(f"/admin/users/{uid}/roles", json={"roles": []},
                            headers=_headers("finance.lead"))
    assert resp.status_code == 403


# ── PUT /admin/users/{id}/enabled ─────────────────────────────────────────────

def test_set_enabled_ok(fake, admin_client):
    uid = next(u for u, v in fake.users.items() if v["username"] == "finance.lead")
    resp = admin_client.put(f"/admin/users/{uid}/enabled", json={"enabled": False},
                            headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 200
    assert fake.users[uid]["enabled"] is False


def test_set_enabled_self_disable_409(fake, admin_client):
    uid = next(u for u, v in fake.users.items() if v["username"] == ADMIN_USERNAME)
    resp = admin_client.put(f"/admin/users/{uid}/enabled", json={"enabled": False},
                            headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 409
    assert resp.json()["code"] == "SELF_DISABLE"
    assert fake.users[uid]["enabled"] is True


def test_set_enabled_requires_admin(fake, admin_client):
    uid = next(iter(fake.users))
    resp = admin_client.put(f"/admin/users/{uid}/enabled", json={"enabled": True},
                            headers=_headers("finance.lead"))
    assert resp.status_code == 403


# ── 503 when admin client unavailable (no secret) ─────────────────────────────

def test_503_when_admin_client_unavailable(monkeypatch, admin_client):
    def _raise():
        raise RuntimeError("AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET is not set")
    monkeypatch.setattr(kc_mod, "get_keycloak_admin_client", _raise)
    resp = admin_client.get("/admin/users", headers=_headers(ADMIN_USERNAME))
    assert resp.status_code == 503
    assert resp.json()["code"] == "KEYCLOAK_UNAVAILABLE"
