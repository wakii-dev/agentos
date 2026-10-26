"""T-27 — the ``/skills`` HTTP surface: gate, statuses, contract shapes.

The routers are mounted on a LOCAL app here because registering them in
``services/api/app.py`` is the integration stage's single line (handoff IR-S3) and
this wave slice must not edit that file. Everything else is the real thing: the
real dependency chain (dev-auth principal → permission gate → store), the real
PostgreSQL schema, the real error mapping.

What is pinned:

* **no ``/api`` prefix** — the ingress strips it, so a decorator carrying it would
  make the route unreachable in the cluster (rules.md §5.6);
* **auth is deny-by-default** — no token is a 401, every route has a gate;
* **the contract statuses** — 404 outside the read scope, 403 for someone else's
  skill, 409 for a closed gate / illegal move, 422 for a bad body;
* **the response shapes** — exactly the contract's ``Skill`` / ``SkillPage`` /
  ``SkillVersion`` / ``SkillLifecycleAck`` keys, since all four declare
  ``additionalProperties: false``.
"""
from __future__ import annotations

import copy
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.runtime.skills import store as skills
from services.runtime.skills.versioning import gate_signature

TENANT = "fptshop"
#: Seeded dev users (services/api/auth_seed_users.py): same chain, different roles.
OWNER_USER = "finance.lead"
APPROVER_USER = "finance.approver"
STRANGER_USER = "finance.auditor"
ADMIN_USER = "admin.platform"        # chain long_chau — a DIFFERENT tenant

ORDINARY_TYPE = "mapping"            # L1 — personal publish is self-service
HIGH_DELEGATION_TYPE = "transform"   # L3 — always needs an approver

BASE_SPEC = {
    "skill_id": "skill_demo",
    "name": "Gộp sao kê",
    "skill_type": ORDINARY_TYPE,
    "inputs": [{"name": "files", "type": "file[]", "source": "user"}],
    "outputs": [{"name": "clean", "type": "table", "schema": {"txn_id": "string"}}],
    "operations": [{"id": "op_merge", "kind": "merge", "input_ref": "files",
                    "params": {"mode": "concat", "expected_parts": 2,
                               "on_missing_part": "fail"}}],
    "version": 1,
}


def spec(parts: int = 2) -> dict:
    out = copy.deepcopy(BASE_SPEC)
    out["operations"][0]["params"]["expected_parts"] = parts
    return out


@pytest.fixture
def api(pg_store):
    """``(client, headers_factory, store)`` on a local app carrying both routers."""
    from services.api import routes_skills, routes_skills_lifecycle
    from services.api.auth import make_dev_token
    from services.api.error_handlers import register_error_handlers

    app = FastAPI()
    register_error_handlers(app)  # the canonical problem envelope (TD-0444)
    app.include_router(routes_skills.router)
    app.include_router(routes_skills_lifecycle.router)

    def headers(user: str = OWNER_USER) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    with patch("services.api.app._store", pg_store):
        yield TestClient(app), headers, pg_store


def create(api_fixture, **body) -> dict:
    client, headers, _ = api_fixture
    payload = {"skill_type": ORDINARY_TYPE, "name": "Kỹ năng A", **body}
    resp = client.post("/skills", json=payload, headers=headers())
    assert resp.status_code == 201, resp.text
    return resp.json()


def capture(api_fixture, skill_id: str, parts: int = 2, **extra) -> dict:
    client, headers, _ = api_fixture
    resp = client.post(f"/skills/{skill_id}/versions",
                       json={"spec": spec(parts), **extra}, headers=headers())
    assert resp.status_code == 201, resp.text
    return resp.json()


def open_gate(api_fixture, skill_id: str, version: str, parts: int = 2) -> None:
    client, headers, _ = api_fixture
    resp = client.post(f"/skills/{skill_id}/tested",
                       json={"version": version,
                             "gate_signature": gate_signature(spec(parts))},
                       headers=headers())
    assert resp.status_code == 200, resp.text


class TestRouting:
    def test_routes_are_registered_without_the_api_prefix(self, api):
        """The ingress rewrites ``/api/(.*)`` → ``/$1``; a decorator carrying
        ``/api/`` would register a path the cluster can never reach."""
        client, headers, _ = api
        assert client.get("/api/skills", headers=headers()).status_code == 404
        assert client.get("/skills", headers=headers()).status_code == 200

    @pytest.mark.parametrize("method,path", [
        ("get", "/skills"),
        ("post", "/skills"),
        ("get", "/skills/skl_x"),
        ("patch", "/skills/skl_x"),
        ("delete", "/skills/skl_x"),
        ("get", "/skills/skl_x/versions"),
        ("post", "/skills/skl_x/versions"),
        ("post", "/skills/skl_x/tested"),
        ("post", "/skills/skl_x/publish"),
        ("post", "/skills/skl_x/deprecate"),
        ("post", "/skills/skl_x/archive"),
        ("post", "/skills/skl_x/unarchive"),
        ("post", "/skills/skl_x/clone"),
        ("get", "/skills/skl_x/dependents"),
    ])
    def test_every_route_denies_an_anonymous_caller(self, api, method, path):
        client, _, _ = api
        kwargs = {} if method in ("get", "delete") else {"json": {}}
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == 401, f"{method.upper()} {path} is not gated"


class TestCrud:
    def test_create_returns_the_contract_skill(self, api):
        body = create(api)
        assert body["status"] == "draft"
        assert body["visibility"] == "personal"
        assert body["owner_sub"] == OWNER_USER
        assert set(body) == {
            "skill_id", "skill_type", "name", "description", "owner_sub", "org_unit",
            "visibility", "status", "current_version", "current_version_id",
            "replaced_by", "based_on", "forked_from_version", "created_at",
            "updated_at"}

    def test_an_unknown_field_in_the_body_is_rejected(self, api):
        """The contract declares ``additionalProperties: false`` — a typo'd field
        must not be silently dropped."""
        client, headers, _ = api
        resp = client.post("/skills",
                           json={"skill_type": ORDINARY_TYPE, "name": "X",
                                 "visibilty": "tenant"}, headers=headers())
        assert resp.status_code == 422

    def test_an_unknown_skill_type_is_a_422(self, api):
        client, headers, _ = api
        resp = client.post("/skills", json={"skill_type": "nope", "name": "X"},
                           headers=headers())
        assert resp.status_code == 422
        assert "skill_type" in resp.text

    def test_list_returns_the_contract_page(self, api):
        create(api, name="Đối soát MB")
        client, headers, _ = api
        body = client.get("/skills", headers=headers()).json()
        assert set(body) == {"items", "next_cursor", "has_more"}
        assert body["items"][0]["name"] == "Đối soát MB"

    def test_list_filters_by_status_for_the_picker(self, api):
        """The wizard picker asks for published skills — the same endpoint, no
        separate "usable" surface to drift."""
        draft = create(api, name="Nháp")
        client, headers, store = api
        published = create(api, name="Đã publish")
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET status='published' WHERE id=%s",
                        (published["skill_id"],))
        body = client.get("/skills?status=published", headers=headers()).json()
        ids = [i["skill_id"] for i in body["items"]]
        assert ids == [published["skill_id"]] and draft["skill_id"] not in ids

    def test_an_invalid_limit_is_a_422(self, api):
        client, headers, _ = api
        assert client.get("/skills?limit=0", headers=headers()).status_code == 422
        assert client.get("/skills?limit=999", headers=headers()).status_code == 422

    def test_reading_another_tenants_skill_is_a_404(self, api):
        body = create(api)
        client, headers, _ = api
        resp = client.get(f"/skills/{body['skill_id']}", headers=headers(ADMIN_USER))
        assert resp.status_code == 404
        # TD-0444: canonical problem (same envelope as /workflows, /workers).
        assert resp.json()["code"] == "SKILL_NOT_FOUND"
        assert resp.json()["type"] == "/problems/skill-not-found"

    def test_a_stranger_reading_a_personal_skill_is_a_404(self, api):
        body = create(api)
        client, headers, _ = api
        resp = client.get(f"/skills/{body['skill_id']}",
                          headers=headers(STRANGER_USER))
        assert resp.status_code == 404

    def test_a_stranger_writing_a_shared_skill_is_a_403(self, api):
        """403 (not 404) once the skill IS readable: the caller may see it, and the
        honest answer is "you do not own this"."""
        body = create(api)
        client, headers, store = api
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET visibility='tenant' WHERE id=%s",
                        (body["skill_id"],))
        resp = client.patch(f"/skills/{body['skill_id']}", json={"name": "Chiếm"},
                            headers=headers(STRANGER_USER))
        assert resp.status_code == 403
        assert resp.json()["code"] == "PERMISSION_DENIED"

    def test_patch_updates_metadata(self, api):
        body = create(api)
        client, headers, _ = api
        resp = client.patch(f"/skills/{body['skill_id']}", json={"name": "Tên mới"},
                            headers=headers())
        assert resp.status_code == 200 and resp.json()["name"] == "Tên mới"

    def test_patch_cannot_widen_the_scope(self, api):
        body = create(api)
        client, headers, _ = api
        resp = client.patch(f"/skills/{body['skill_id']}",
                            json={"visibility": "tenant"}, headers=headers())
        assert resp.status_code == 409
        assert "publish" in resp.json()["detail"]
        assert resp.json()["code"] == "SKILL_CONFLICT"

    def test_delete_removes_a_draft(self, api):
        body = create(api)
        client, headers, _ = api
        assert client.delete(f"/skills/{body['skill_id']}",
                             headers=headers()).status_code == 200
        assert client.get(f"/skills/{body['skill_id']}",
                          headers=headers()).status_code == 404


class TestVersionsAndGate:
    def test_capture_returns_the_contract_version(self, api):
        body = create(api)
        version = capture(api, body["skill_id"])
        assert version["version"] == "1.0.0"
        assert set(version) == {"version_id", "skill_id", "version", "definition_hash",
                                "gate_signature", "changelog", "published_by",
                                "published_at"}

    def test_an_invalid_spec_is_a_422_with_the_validator_findings(self, api):
        body = create(api)
        client, headers, _ = api
        resp = client.post(f"/skills/{body['skill_id']}/versions",
                           json={"spec": {"name": "thiếu"}}, headers=headers())
        assert resp.status_code == 422
        problem = resp.json()
        assert problem["code"] == "VALIDATION_ERROR"
        assert problem["errors"], "structured findings must survive"

    def test_capture_is_idempotent_at_the_boundary(self, api):
        body = create(api)
        first = capture(api, body["skill_id"])
        again = capture(api, body["skill_id"])
        assert again["version_id"] == first["version_id"]
        client, headers, _ = api
        listed = client.get(f"/skills/{body['skill_id']}/versions",
                            headers=headers()).json()
        assert len(listed) == 1

    def test_a_wrong_gate_signature_is_a_409(self, api):
        body = create(api)
        version = capture(api, body["skill_id"])
        client, headers, _ = api
        resp = client.post(f"/skills/{body['skill_id']}/tested",
                           json={"version": version["version"],
                                 "gate_signature": gate_signature(spec(99))},
                           headers=headers())
        assert resp.status_code == 409
        assert "gate signature" in resp.json()["detail"]

    def test_the_gate_is_visible_on_the_versions_list(self, api):
        """A screen derives "publish is available" from the versions list rather than
        from an extra flag on the skill row — one source, nothing to drift."""
        body = create(api)
        version = capture(api, body["skill_id"])
        open_gate(api, body["skill_id"], version["version"])
        client, headers, _ = api
        listed = client.get(f"/skills/{body['skill_id']}/versions",
                            headers=headers()).json()
        assert listed[0]["gate_signature"] == gate_signature(spec())


class TestPublishRoute:
    def test_personal_publish_is_self_service(self, api):
        body = create(api)
        version = capture(api, body["skill_id"])
        open_gate(api, body["skill_id"], version["version"])
        client, headers, _ = api
        resp = client.post(f"/skills/{body['skill_id']}/publish",
                           json={"version": version["version"]}, headers=headers())
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"status": "published", "skill_id": body["skill_id"],
                               "version": version["version"]}

    def test_publishing_without_the_gate_is_a_409(self, api):
        body = create(api)
        version = capture(api, body["skill_id"])
        client, headers, _ = api
        resp = client.post(f"/skills/{body['skill_id']}/publish",
                           json={"version": version["version"]}, headers=headers())
        assert resp.status_code == 409

    def test_department_scope_needs_an_approver_role(self, api):
        client, headers, store = api
        body = create(api)
        version = capture(api, body["skill_id"])
        open_gate(api, body["skill_id"], version["version"])
        denied = client.post(f"/skills/{body['skill_id']}/publish",
                             json={"version": version["version"],
                                   "visibility": "department"}, headers=headers())
        assert denied.status_code == 403
        # The approver is a DIFFERENT person, so they also need write authority:
        # ownership is the primary control. Hand the skill over, then approve.
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET owner_sub=%s WHERE id=%s",
                        (APPROVER_USER, body["skill_id"]))
        allowed = client.post(f"/skills/{body['skill_id']}/publish",
                              json={"version": version["version"],
                                    "visibility": "department"},
                              headers=headers(APPROVER_USER))
        assert allowed.status_code == 200, allowed.text

    def test_a_high_delegation_skill_needs_an_approver_at_personal_scope(self, api):
        client, headers, store = api
        body = create(api, skill_type=HIGH_DELEGATION_TYPE)
        version = capture(api, body["skill_id"])
        open_gate(api, body["skill_id"], version["version"])
        resp = client.post(f"/skills/{body['skill_id']}/publish",
                           json={"version": version["version"]}, headers=headers())
        assert resp.status_code == 403
        assert "L3" in resp.json()["detail"]
        assert resp.json()["code"] == "SKILL_GATE_CLOSED"


class TestLifecycleRoutes:
    def _published(self, api) -> tuple[str, str]:
        body = create(api)
        version = capture(api, body["skill_id"])
        open_gate(api, body["skill_id"], version["version"])
        client, headers, _ = api
        client.post(f"/skills/{body['skill_id']}/publish",
                    json={"version": version["version"]}, headers=headers())
        return body["skill_id"], version["version"]

    def test_deprecate_returns_the_contract_ack(self, api):
        skill_id, version = self._published(api)
        client, headers, _ = api
        resp = client.post(f"/skills/{skill_id}/deprecate",
                           json={"reason": "API đổi"}, headers=headers())
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"status": "deprecated", "skill_id": skill_id,
                               "version": version}

    def test_deprecate_without_a_reason_is_a_422(self, api):
        skill_id, _ = self._published(api)
        client, headers, _ = api
        resp = client.post(f"/skills/{skill_id}/deprecate", json={},
                           headers=headers())
        assert resp.status_code == 422

    def test_archive_is_blocked_inside_the_grace_window(self, api):
        skill_id, _ = self._published(api)
        client, headers, _ = api
        client.post(f"/skills/{skill_id}/deprecate", json={"reason": "x"},
                    headers=headers())
        resp = client.post(f"/skills/{skill_id}/archive", json={}, headers=headers())
        assert resp.status_code == 409 and "grace" in resp.json()["detail"]

    def test_unarchive_is_admin_only(self, api):
        skill_id, _ = self._published(api)
        client, headers, store = api
        client.post(f"/skills/{skill_id}/deprecate", json={"reason": "x"},
                    headers=headers())
        with store._conn() as c:
            store._exec(c, "UPDATE skills SET status='archived' WHERE id=%s",
                        (skill_id,))
        resp = client.post(f"/skills/{skill_id}/unarchive", json={"reason": "cần"},
                           headers=headers())
        assert resp.status_code == 403

    def test_clone_creates_an_owned_personal_draft(self, api):
        skill_id, version = self._published(api)
        client, headers, _ = api
        resp = client.post(f"/skills/{skill_id}/clone", json={"name": "Bản của tôi"},
                           headers=headers())
        assert resp.status_code == 201, resp.text
        clone = resp.json()
        assert clone["based_on"] == skill_id
        assert clone["forked_from_version"] == version
        assert clone["status"] == "draft"

    def test_clone_into_a_shared_scope_is_a_409(self, api):
        skill_id, _ = self._published(api)
        client, headers, _ = api
        resp = client.post(f"/skills/{skill_id}/clone", json={"visibility": "tenant"},
                           headers=headers())
        assert resp.status_code == 409

    def test_dependents_reads_the_pinned_refs(self, api):
        skill_id, version = self._published(api)
        client, headers, store = api
        with store._conn() as c:
            store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status) "
                           "VALUES ('wf_api',%s,'Quy trình','published')", (TENANT,))
            store._exec(c, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, "
                           "version, skill_refs) VALUES ('wv_api','wf_api',%s,'1.0.0',%s)",
                        (TENANT, store._json([{"skill_id": skill_id,
                                               "version": version}])))
        body = client.get(f"/skills/{skill_id}/dependents", headers=headers()).json()
        assert body["count"] == 1
        assert body["dependents"][0]["workflow_id"] == "wf_api"
        assert body["open_proposals"] == []

    def test_dependents_of_an_unreadable_skill_is_a_404(self, api):
        skill_id, _ = self._published(api)
        client, headers, _ = api
        resp = client.get(f"/skills/{skill_id}/dependents",
                          headers=headers(STRANGER_USER))
        assert resp.status_code == 404


class TestPermissionCatalog:
    """The hand-off contract with ``permissions.py`` (handoff IR-S3).

    The registry line is one splat the integration stage applies. These tests prove
    it is safe BEFORE it lands: the declared rows satisfy the registry's own
    import-time validation (which fails the whole API boot when violated), and the
    gate switches to the canonical evaluator the moment the keys are registered.
    """

    EXPECTED_KEYS = {
        "skill.read", "skill.create", "skill.edit", "skill.clone", "skill.publish",
        "skill.publish_wide", "skill.deprecate", "skill.delete", "skill.unarchive",
        # digital-worker-factory R-20: the library-maintainer review of a shared
        # definition (admin floor until the realm role exists).
        "skill.library.publish",
    }

    def test_nothing_is_injected_into_the_shared_registry_at_import(self):
        """The rows stay DATA here — importing a module must never MUTATE the catalog.

        Mutating it at import time makes the result depend on import order and
        breaks the pinned matrix tests (a sibling module did exactly that). The nine
        keys now live in ``permissions._PERMISSION_LIST`` because the integration
        stage splatted them in (IR-S3), which is the opposite of injection: the
        registry declares them, and importing the ROUTERS adds nothing.
        """
        import services.api.permissions as perms

        before = dict(perms.PERMISSIONS)
        import services.api.routes_skills  # noqa: F401 — import for its side effects
        import services.api.routes_skills_lifecycle  # noqa: F401
        assert dict(perms.PERMISSIONS) == before, (
            "importing the skill routers changed the shared registry")
        # Declared, not injected: the registry is the one place that registers them.
        assert {k for k in perms.PERMISSIONS if k.startswith("skill.")} == self.EXPECTED_KEYS

    def test_the_declared_rows_pass_the_registry_validation(self, monkeypatch):
        import services.api.permissions as perms
        from services.api._skill_permissions import skill_permissions

        rows = skill_permissions(perms.Permission, perms._ALL_ROLES)
        assert {r.key for r in rows} == self.EXPECTED_KEYS
        monkeypatch.setattr(perms, "_PERMISSION_LIST",
                            (*perms._PERMISSION_LIST, *rows))
        perms._assert_defaults_valid()  # raises if a row would fail the API boot

    def test_unarchive_is_the_only_admin_floor_row(self):
        import services.api.permissions as perms
        from services.api._skill_permissions import skill_permissions

        rows = skill_permissions(perms.Permission, perms._ALL_ROLES)
        assert {r.key for r in rows if r.admin_floor} == {
            "skill.unarchive", "skill.library.publish"}
        assert {r.key for r in rows if not r.open_to_all} == {
            "skill.unarchive", "skill.publish_wide", "skill.library.publish"}

    def test_the_gate_delegates_to_the_canonical_evaluator_once_registered(
            self, monkeypatch):
        import services.api._skills_access as access
        import services.api.permissions as perms
        from services.api._skill_permissions import skill_permissions

        rows = {r.key: r for r in skill_permissions(
            perms.Permission, perms._ALL_ROLES)}
        monkeypatch.setattr(perms, "PERMISSIONS", {**perms.PERMISSIONS, **rows})
        seen: list[str] = []

        def _fake_require(key: str):
            seen.append(key)
            return lambda: None

        monkeypatch.setattr(access, "require_permission", _fake_require)
        access.require_skill_permission("skill.read")
        assert seen == ["skill.read"], "the matrix evaluator must own the decision"

    def test_the_gate_has_no_second_authorization_path(self, monkeypatch):
        """TD-0453: even with the key absent from ``PERMISSIONS`` the shim must
        hand the decision to ``require_permission`` — no role-set fallback."""
        import services.api._skills_access as access
        import services.api.permissions as perms

        monkeypatch.setattr(perms, "PERMISSIONS", {})
        seen: list[str] = []
        monkeypatch.setattr(access, "require_permission",
                            lambda key: seen.append(key) or (lambda: None))
        access.require_skill_permission("skill.read")
        assert seen == ["skill.read"]
        assert not hasattr(access, "_registry_has")

    def test_an_unknown_permission_key_fails_fast(self):
        from services.api._skills_access import require_skill_permission
        with pytest.raises(ValueError, match="unknown permission"):
            require_skill_permission("skill.nope")
