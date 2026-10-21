"""T-28 — the ``/workflows`` lifecycle surface: the gate, the verbs, the audit.

The hole this closes (and why the first class below is the point of the task):
before T-28, **every** ``/workflows`` route carried only
``Depends(current_principal)``. Any authenticated identity — including
``finance.auditor``, a read-only role — could create, edit, publish and delete a
process. ``TestEveryRouteIsGated`` walks the REAL route table and refuses to pass
if a single route lacks a permission dependency, so the hole cannot silently
reopen when somebody adds the next endpoint.

Everything else here is the real thing: the real dependency chain (dev-auth
principal → permission gate → store), the real PostgreSQL schema (``workflows``,
``workflow_versions`` with its immutability trigger, ``audit_events``), the real
error mapping.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.tests._workflow_owner_support import give_workflow_an_owner

TENANT = "fptshop"
OWNER_USER = "finance.lead"          # chain fptshop
STRANGER_USER = "finance.auditor"    # chain fptshop, read-only role
ADMIN_USER = "admin.platform"        # chain long_chau — a DIFFERENT tenant

DEFINITION = {
    "inputs": [{"name": "file", "type": "file", "source": "user"}],
    "steps": [{"id": "step_1", "skill_id": "skl_read", "params": {"mode": "csv"}},
              {"id": "step_2", "skill_id": "skl_recon", "params": {"tol": 1}}],
}


class _PrefixedClient:
    """A ``TestClient`` whose paths are relative to ``/workflows``.

    The production router carries ``prefix="/workflows"`` (unlike the ``/skills``
    routers), so the tests below write ``/{wf_id}/publish`` and this adds the
    prefix once — keeping the real registered paths under test rather than
    re-mounting the router without its prefix, which would stop proving that the
    deployed path is the one that is gated.
    """

    def __init__(self, client: TestClient) -> None:
        self._client = client

    def _path(self, path: str) -> str:
        return f"/workflows{path}"

    def get(self, path: str, **kw):
        return self._client.get(self._path(path), **kw)

    def post(self, path: str, **kw):
        return self._client.post(self._path(path), **kw)

    def put(self, path: str, **kw):
        return self._client.put(self._path(path), **kw)

    def patch(self, path: str, **kw):
        return self._client.patch(self._path(path), **kw)

    def delete(self, path: str, **kw):
        return self._client.delete(self._path(path), **kw)

    @property
    def raw(self) -> TestClient:
        """The unprefixed client — used to prove ``/api/...`` is NOT registered."""
        return self._client


@pytest.fixture
def api(pg_store):
    """``(client, headers, store)`` on a local app carrying the /workflows router.

    Mounting locally because registering a router is ``app.py``'s line and this
    wave slice must not edit that file — but the router IS the production one
    (``routes_workflows.router``), lifecycle sub-router included, so the paths and
    gates under test are exactly the deployed ones.
    """
    from services.api import routes_workflows
    from services.api.auth import make_dev_token
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.include_router(routes_workflows.router)
    # The carried routes raise ``AppException`` (RFC-9457 problem) and the real
    # app.py installs this handler; without it a 404 would surface as a raised
    # exception here and the isolation assertions would test the wrong thing.
    app.add_exception_handler(AppException, app_exception_handler)

    def headers(user: str = OWNER_USER) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    with patch("services.api.app._store", pg_store):
        yield _PrefixedClient(TestClient(app)), headers, pg_store


def make_workflow(api, user: str = OWNER_USER, **body) -> str:
    client, headers, store = api
    payload = {"name": "Đối soát ví", "domain": "finance", "definition": DEFINITION,
               **body}
    resp = client.post("", json=payload, headers=headers(user))
    assert resp.status_code == 200, resp.text
    wf_id = resp.json()["id"]
    # O-7 (docs/specs/v3-teach-byot.html, handoff v3-teach-byot-byot-done.md IR-3):
    # publishing now REFUSES a process with no owning digital employee. The product
    # assigns that owner at activation (POST /teach/{sid}/activate, required
    # worker_id); this surface has no owner verb, so the helper stands in for that
    # writer — same role set_definition plays for the wizard's definition writer.
    # The gate itself is pinned below by
    # TestTransitions::test_publish_refuses_a_workflow_with_no_digital_employee_owner.
    give_workflow_an_owner(store, wf_id)
    return wf_id


def publish(api, wf_id: str, user: str = OWNER_USER) -> dict:
    client, headers, _ = api
    resp = client.post(f"/{wf_id}/publish", headers=headers(user))
    assert resp.status_code == 200, resp.text
    return resp.json()


def set_definition(store, wf_id: str, definition: dict) -> None:
    """Write a new definition straight onto the row.

    NOT a shortcut around the API: ``PUT /workflows/{id}`` deliberately REFUSES to
    change the definition of a published workflow
    (``_dataset_read_access.assert_workflow_definition_mutable`` → 409 "tạo hoặc
    sao chép bản nháp"), so the only producer of a second definition for the same
    id is the wizard/activate path, which writes the row. This helper stands in
    for that writer so the version/diff/restore endpoints are exercised against
    two genuinely different definitions.
    """
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET definition_json=%s WHERE id=%s",
                    (store._json(definition), wf_id))


def audit_types(store, wf_id: str) -> list[str]:
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT event_type FROM audit_events "
            "WHERE payload_json->>'workflow_id'=%s ORDER BY id ASC",
            (wf_id,))
    return [dict(r)["event_type"] for r in rows]


class TestEveryRouteIsGated:
    """R-22: "mọi route lifecycle có require_permission (sửa gap routes_workflows.py)"."""

    def test_no_route_lacks_a_permission_dependency(self):
        """Walks the REAL route table — not a hand-written list that can go stale.

        A route whose dependency tree contains no permission closure fails here,
        which is the only way this invariant stays true for endpoint number 16.
        """
        import inspect

        from fastapi.routing import APIRoute

        from services.api import routes_workflows

        ungated = []
        for route in routes_workflows.router.routes:
            if not isinstance(route, APIRoute):
                continue
            source = inspect.getsource(route.endpoint)
            if "require_lifecycle_permission" not in source \
                    and "require_permission" not in source:
                ungated.append(f"{sorted(route.methods)} {route.path}")
        assert not ungated, f"ungated /workflows routes: {ungated}"

    def test_the_route_surface_is_complete(self):
        """Every verb T-28 asks for is actually registered (no silent omission)."""
        from fastapi.routing import APIRoute

        from services.api import routes_workflows

        registered = {
            (m, r.path) for r in routes_workflows.router.routes
            if isinstance(r, APIRoute) for m in r.methods}
        for expected in [
            ("GET", "/workflows"), ("POST", "/workflows"),
            ("GET", "/workflows/{wf_id}"), ("PUT", "/workflows/{wf_id}"),
            ("DELETE", "/workflows/{wf_id}"),
            ("POST", "/workflows/{wf_id}/publish"),
            ("POST", "/workflows/{wf_id}/clone"),
            ("GET", "/workflows/{wf_id}/versions"),
            ("GET", "/workflows/{wf_id}/versions/diff"),
            ("GET", "/workflows/{wf_id}/versions/{version_ref}"),
            ("POST", "/workflows/{wf_id}/versions/{version_ref}/restore"),
            ("POST", "/workflows/{wf_id}/deprecate"),
            ("POST", "/workflows/{wf_id}/archive"),
            ("POST", "/workflows/{wf_id}/unarchive"),
            ("POST", "/workflows/{wf_id}/transfer"),
        ]:
            assert expected in registered, f"missing route {expected}"

    @pytest.mark.parametrize("method,path", [
        ("get", ""), ("post", ""),
        ("get", "/finance.x"), ("put", "/finance.x"), ("delete", "/finance.x"),
        ("post", "/finance.x/publish"), ("post", "/finance.x/clone"),
        ("get", "/finance.x/versions"), ("get", "/finance.x/versions/wfv_1"),
        ("get", "/finance.x/versions/diff?from=a&to=b"),
        ("post", "/finance.x/versions/wfv_1/restore"),
        ("post", "/finance.x/deprecate"), ("post", "/finance.x/archive"),
        ("post", "/finance.x/unarchive"), ("post", "/finance.x/transfer"),
    ])
    def test_every_route_denies_an_anonymous_caller(self, api, method, path):
        client, _, _ = api
        kwargs = {} if method in ("get", "delete") else {"json": {}}
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == 401, f"{method.upper()} {path} is not gated"

    def test_the_diff_path_is_not_swallowed_by_the_version_id_route(self, api):
        """``/versions/diff`` is declared before ``/versions/{ref}``; if that order
        ever flips, ``diff`` becomes a version lookup and 404s instead of 422-ing
        on the missing query params."""
        client, headers, _ = api
        wf_id = make_workflow(api)
        resp = client.get(f"/{wf_id}/versions/diff", headers=headers())
        assert resp.status_code == 422, resp.text


class TestOwnership:
    def test_create_stamps_the_owner(self, api):
        """R-22: ownership is a stored fact, not an inference from created_by."""
        _client, _headers, store = api
        wf_id = make_workflow(api)
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT owner_sub, visibility FROM workflows WHERE id=%s", (wf_id,))
        assert dict(row)["owner_sub"] == OWNER_USER
        assert dict(row)["visibility"] == "personal"

    def test_a_stranger_in_the_same_tenant_cannot_deprecate(self, api):
        client, headers, _ = api
        wf_id = make_workflow(api)
        publish(api, wf_id)
        resp = client.post(f"/{wf_id}/deprecate", json={"reason": "sai"},
                           headers=headers(STRANGER_USER))
        assert resp.status_code == 403, resp.text

    def test_a_stranger_cannot_delete(self, api):
        """The carried DELETE had NO ownership check at all — this pins the fix."""
        client, headers, store = api
        wf_id = make_workflow(api)
        resp = client.delete(f"/{wf_id}", headers=headers(STRANGER_USER))
        assert resp.status_code == 403, resp.text
        with store._conn() as c:
            row = store._fetchone(c, "SELECT status FROM workflows WHERE id=%s", (wf_id,))
        assert dict(row)["status"] == "draft", "a denied delete still archived the row"

    def test_another_tenant_gets_404_not_403(self, api):
        """No existence leak across the tenant boundary.

        ``builder.longchau`` is a NON-admin in chain ``long_chau``; a platform
        admin is allowed to read cross-tenant by design, so the isolation check
        must not use one.
        """
        client, headers, _ = api
        wf_id = make_workflow(api)
        other = "builder.longchau"
        assert client.put(f"/{wf_id}", json={"name": "x"},
                          headers=headers(other)).status_code == 404
        assert client.delete(f"/{wf_id}", headers=headers(other)).status_code == 404
        assert client.get(f"/{wf_id}/versions",
                          headers=headers(other)).status_code == 404
        assert client.post(f"/{wf_id}/transfer", json={"new_owner_sub": "x"},
                           headers=headers(other)).status_code == 404

    def test_put_is_owner_scoped(self, api):
        """``PUT /workflows/{id}`` enforces OWNERSHIP, like every other verb.

        Replaces the IR-L7 containment test. The gap it pinned was real: PUT was
        permission-gated (``workflow.edit``) and tenant-scoped but never checked
        the owner, so a colleague in the same tenant could rename someone else's
        draft. A stranger is a 403 now, the owner still succeeds, and this test is
        RED if the ``load_for_write`` call is reverted.
        """
        client, headers, _ = api
        wf_id = make_workflow(api)
        denied = client.put(f"/{wf_id}", json={"name": "đổi tên hộ"},
                            headers=headers(STRANGER_USER))
        assert denied.status_code == 403, denied.text
        mine = client.put(f"/{wf_id}", json={"name": "chủ tự đổi"},
                          headers=headers(OWNER_USER))
        assert mine.status_code == 200, mine.text


class TestVersions:
    def test_publish_increments_the_version_instead_of_reusing_1_0_0(self, api):
        """The carried route INSERTed a hardcoded ``'1.0.0'`` every time, so a
        second publish silently re-used the number (pin handoff IR-1)."""
        _client, _headers, _store = api
        wf_id = make_workflow(api)
        first = publish(api, wf_id)
        second = publish(api, wf_id)
        assert first["version"] == "1.0.0", first
        assert second["version"] == "1.1.0", second
        assert first["version_id"] != second["version_id"]

    def test_version_list_and_get_by_id_or_semver(self, api):
        client, headers, _ = api
        wf_id = make_workflow(api)
        out = publish(api, wf_id)
        listed = client.get(f"/{wf_id}/versions", headers=headers())
        assert listed.status_code == 200
        assert [v["id"] for v in listed.json()] == [out["version_id"]]
        by_id = client.get(f"/{wf_id}/versions/{out['version_id']}", headers=headers())
        by_semver = client.get(f"/{wf_id}/versions/{out['version']}", headers=headers())
        assert by_id.status_code == by_semver.status_code == 200
        assert by_id.json()["id"] == by_semver.json()["id"] == out["version_id"]
        assert by_id.json()["definition"]["steps"][0]["id"] == "step_1"
        # TD-0450: exactly the WorkflowVersion contract keys — no tenant_id, and the
        # definition once (not both ``definition`` and raw ``definition_json``).
        contract_keys = {"id", "workflow_id", "version", "definition", "definition_hash",
                         "gate_signature", "changelog", "skill_refs", "published_by",
                         "published_at"}
        assert set(by_id.json()) == contract_keys
        assert set(listed.json()[0]) == contract_keys

    def test_diff_names_the_changed_step_and_the_added_input(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        v1 = publish(api, wf_id)
        changed = {
            "inputs": [*DEFINITION["inputs"], {"name": "cutoff", "type": "date"}],
            "steps": [DEFINITION["steps"][0],
                      {"id": "step_2", "skill_id": "skl_recon", "params": {"tol": 5}},
                      {"id": "step_3", "skill_id": "skl_report"}],
        }
        set_definition(store, wf_id, changed)
        v2 = publish(api, wf_id)
        resp = client.get(f"/{wf_id}/versions/diff",
                          params={"from": v1["version_id"], "to": v2["version_id"]},
                          headers=headers())
        assert resp.status_code == 200, resp.text
        diff = resp.json()["diff"]
        assert diff["steps_added"] == ["step_3"]
        assert diff["steps_removed"] == []
        assert diff["inputs_added"] == ["cutoff"]
        assert [c["step_id"] for c in diff["steps_changed"]] == ["step_2"]
        assert diff["steps_changed"][0]["changed_keys"] == ["params"]
        assert diff["identical"] is False

    def test_restore_publishes_a_new_version_and_leaves_history_intact(self, api):
        """``workflow_versions`` is append-only (DB trigger), and a run pinned to
        v1 must keep executing v1 — so "restore v1" is "publish v3 = v1"."""
        client, headers, store = api
        wf_id = make_workflow(api)
        v1 = publish(api, wf_id)
        set_definition(store, wf_id, {"steps": [{"id": "broken"}]})
        v2 = publish(api, wf_id)
        resp = client.post(f"/{wf_id}/versions/{v1['version_id']}/restore",
                           json={"changelog": "quay lại bản chạy đúng"},
                           headers=headers())
        assert resp.status_code == 200, resp.text
        out = resp.json()
        assert out["restored_from"]["version_id"] == v1["version_id"]
        assert out["version_id"] not in (v1["version_id"], v2["version_id"])
        # History keeps all three rows; the live definition is v1's again.
        listed = client.get(f"/{wf_id}/versions", headers=headers()).json()
        assert len(listed) == 3
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT definition_json, current_version_id FROM workflows WHERE id=%s",
                (wf_id,))
        live = store._row(row, json_cols=["definition_json"])
        assert live["definition"]["steps"][0]["id"] == "step_1"
        assert live["current_version_id"] == out["version_id"]
        assert "workflow.version_restored" in audit_types(store, wf_id)

    def test_restore_is_denied_to_a_stranger(self, api):
        client, headers, _ = api
        wf_id = make_workflow(api)
        v1 = publish(api, wf_id)
        resp = client.post(f"/{wf_id}/versions/{v1['version_id']}/restore",
                           json={}, headers=headers(STRANGER_USER))
        assert resp.status_code == 403, resp.text


class TestTransitions:
    def test_publish_refuses_a_workflow_with_no_digital_employee_owner(self, api):
        """O-7: publishing is when a process becomes real for other people, so it
        is when "has an owner" stops being optional (spec v3-teach-byot O-7, proof
        ``workflows.worker_id IS NULL = 0``; gate added by handoff
        v3-teach-byot-byot-done.md IR-3).

        RED when the gate is removed from ``routes_workflows.publish_workflow`` —
        which is what keeps ``make_workflow``'s owner assignment honest rather
        than a way of tiptoeing around a check.
        """
        client, headers, store = api
        # Deliberately NOT make_workflow(): this one must stay owner-less.
        resp = client.post("", json={"name": "Chưa có chủ", "domain": "finance",
                                     "definition": DEFINITION}, headers=headers())
        assert resp.status_code == 200, resp.text
        wf_id = resp.json()["id"]

        refused = client.post(f"/{wf_id}/publish", headers=headers())
        assert refused.status_code == 422, refused.text
        body = refused.json()
        assert body["code"] == "VALIDATION_ERROR"
        assert "nhân viên số" in body["detail"], body["detail"]

        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT status, worker_id FROM workflows WHERE id=%s", (wf_id,))
        assert dict(row)["status"] == "draft"      # refusal did not half-publish
        assert dict(row)["worker_id"] is None

        # …and with an owner the same call goes through.
        give_workflow_an_owner(store, wf_id)
        assert client.post(f"/{wf_id}/publish", headers=headers()).status_code == 200

    def test_deprecate_requires_a_reason_and_records_it(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        publish(api, wf_id)
        assert client.post(f"/{wf_id}/deprecate", json={"reason": "  "},
                           headers=headers()).status_code == 422
        resp = client.post(f"/{wf_id}/deprecate",
                           json={"reason": "số liệu lệch sau 1/10"}, headers=headers())
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "deprecated"
        assert resp.json()["grace_until"], "grace window not reported"
        assert "workflow.deprecated" in audit_types(store, wf_id)

    def test_an_unpublished_workflow_is_deleted_not_deprecated(self, api):
        client, headers, _ = api
        wf_id = make_workflow(api)
        resp = client.post(f"/{wf_id}/deprecate", json={"reason": "x"},
                           headers=headers())
        assert resp.status_code == 409, resp.text

    def test_archive_refuses_before_the_grace_window_and_admin_can_force(self, api):
        """R-25: 30-day grace, and the admin override is audited as a force."""
        client, headers, store = api
        wf_id = make_workflow(api)
        publish(api, wf_id)
        client.post(f"/{wf_id}/deprecate", json={"reason": "thay bằng bản mới"},
                    headers=headers())
        blocked = client.post(f"/{wf_id}/archive", json={}, headers=headers())
        assert blocked.status_code == 409, blocked.text
        assert "chuyển tiếp" in blocked.json()["detail"]
        # force without admin is a 403, not a silent success
        assert client.post(f"/{wf_id}/archive", json={"force": True},
                           headers=headers()).status_code == 403
        forced = client.post(f"/{wf_id}/archive",
                             json={"force": True, "reason": "gấp"},
                             headers=headers(ADMIN_USER))
        assert forced.status_code == 200, forced.text
        assert forced.json()["status"] == "archived"
        assert "workflow.archived" in audit_types(store, wf_id)

    def test_archive_is_blocked_while_an_enabled_schedule_references_it(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        publish(api, wf_id)
        client.post(f"/{wf_id}/deprecate", json={"reason": "r"}, headers=headers())
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO workflow_schedules (id, workflow_id, tenant_id, "
                "cron_expression, enabled, schedule_mode) "
                "VALUES (%s,%s,%s,%s,TRUE,'auto')",
                ("sch_block", wf_id, TENANT, "0 1 * * *"))
        resp = client.post(f"/{wf_id}/archive", json={}, headers=headers())
        assert resp.status_code == 409, resp.text
        assert "lịch đang bật" in resp.json()["detail"]

    def test_unarchive_is_admin_only_and_needs_a_reason(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        publish(api, wf_id)
        client.delete(f"/{wf_id}", headers=headers())          # soft-delete → archived
        assert client.post(f"/{wf_id}/unarchive", json={"reason": "nhầm"},
                           headers=headers()).status_code == 403
        assert client.post(f"/{wf_id}/unarchive", json={"reason": " "},
                           headers=headers(ADMIN_USER)).status_code == 422
        resp = client.post(f"/{wf_id}/unarchive", json={"reason": "xoá nhầm"},
                           headers=headers(ADMIN_USER))
        assert resp.status_code == 200, resp.text
        # A published version exists → it returns to published, not draft.
        assert resp.json()["status"] == "published"
        assert "workflow.unarchived" in audit_types(store, wf_id)

    def test_unarchive_returns_to_draft_when_nothing_was_ever_published(self, api):
        client, headers, _ = api
        wf_id = make_workflow(api)
        client.delete(f"/{wf_id}", headers=headers())
        resp = client.post(f"/{wf_id}/unarchive", json={"reason": "khôi phục"},
                           headers=headers(ADMIN_USER))
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "draft"

    def test_transfer_moves_ownership_and_audits_both_sides(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        resp = client.post(f"/{wf_id}/transfer",
                           json={"new_owner_sub": "finance.approver",
                                 "reason": "owner nghỉ việc"}, headers=headers())
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"workflow_id": wf_id,
                               "owner_sub": "finance.approver",
                               "previous_owner_sub": OWNER_USER}
        assert "workflow.transferred" in audit_types(store, wf_id)
        # The new owner can now act; the old one cannot.
        assert client.post(f"/{wf_id}/transfer", json={"new_owner_sub": OWNER_USER},
                           headers=headers()).status_code == 403
        assert client.post(f"/{wf_id}/transfer", json={"new_owner_sub": OWNER_USER},
                           headers=headers("finance.approver")).status_code == 200

    def test_transferring_to_the_current_owner_is_a_conflict(self, api):
        client, headers, _ = api
        wf_id = make_workflow(api)
        resp = client.post(f"/{wf_id}/transfer", json={"new_owner_sub": OWNER_USER},
                           headers=headers())
        assert resp.status_code == 409, resp.text


class TestCloneLineage:
    def test_clone_records_based_on_and_the_forked_version(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        published = publish(api, wf_id)
        resp = client.post(f"/{wf_id}/clone", json={"name": "Đối soát ví (thử)"},
                           headers=headers())
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["based_on"] == wf_id
        assert body["forked_from_version"] == published["version"]
        assert body["owner_sub"] == OWNER_USER
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT status, based_on, forked_from_version, owner_sub "
                   "FROM workflows WHERE id=%s", (body["id"],))
        clone = dict(row)
        assert clone["status"] == "draft", "a fork must start as an untested draft"
        assert clone["based_on"] == wf_id
        assert clone["forked_from_version"] == published["version"]
        assert "workflow.cloned" in audit_types(store, body["id"])

    def test_cloning_an_unpublished_workflow_leaves_the_version_null(self, api):
        """No fabricated lineage: a draft has no published version to fork from."""
        client, headers, _ = api
        wf_id = make_workflow(api)
        resp = client.post(f"/{wf_id}/clone", json={}, headers=headers())
        assert resp.status_code == 200, resp.text
        assert resp.json()["forked_from_version"] is None
        assert resp.json()["based_on"] == wf_id

    def test_the_source_is_untouched_by_a_clone(self, api):
        client, headers, _ = api
        wf_id = make_workflow(api)
        before = client.get(f"/{wf_id}", headers=headers()).json()
        client.post(f"/{wf_id}/clone", json={}, headers=headers())
        after = client.get(f"/{wf_id}", headers=headers()).json()
        assert before["status"] == after["status"] == "draft"
        assert before["definition"] == after["definition"]
