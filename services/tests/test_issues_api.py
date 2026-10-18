"""T-29 — the ``/issues`` HTTP surface: contract, gate, loop closure.

The routers are mounted on a LOCAL app because registering them in
``services/api/app.py`` is the integration stage's single line (handoff IR-L2)
and this wave slice must not edit that file. Everything else is the real thing:
the real dependency chain (dev-auth principal → permission gate → store), the
real PostgreSQL schema (``issues``, ``human_tasks``, ``audit_events``), the real
error mapping.

What is pinned here:

* **no ``/api`` prefix** — the ingress strips it, so a decorator carrying it would
  register a path the cluster can never reach (rules.md §5.6);
* **auth is deny-by-default** — no token is a 401 on every route;
* **the contract shapes** — ``Issue`` / ``IssuePage`` / ``IssueCreate`` /
  ``IssuePatch`` all declare ``additionalProperties: false``;
* **the loop actually closes** — creating an issue opens the owner's inbox task
  and tells the reporter; a status change tells them again.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

TENANT = "fptshop"
OWNER_USER = "finance.lead"          # chain fptshop — owns the seeded workflow
REPORTER_USER = "finance.approver"   # chain fptshop — a different person
STRANGER_USER = "finance.auditor"    # chain fptshop — neither reporter nor owner
CROSS_TENANT_USER = "builder.longchau"

DEFINITION = {"steps": [{"id": "step_2", "skill_id": "skl_recon"}]}


@pytest.fixture
def api(pg_store):
    """``(client, headers, store)`` on a local app carrying the /issues router."""
    from services.api import routes_issues
    from services.api.auth import make_dev_token
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.include_router(routes_issues.router)
    app.add_exception_handler(AppException, app_exception_handler)

    def headers(user: str = REPORTER_USER) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(
            c,
            "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
            "created_by, definition_json, activated_by_session, created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            ("finance.recon", "Đối soát", "finance", "published", TENANT, OWNER_USER,
             OWNER_USER, pg_store._json(DEFINITION), "sess_abc", now, now))
        pg_store._exec(
            c,
            "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
            "definition_json, published_by) VALUES (%s,%s,%s,%s,%s,%s)",
            ("wfv_one", "finance.recon", TENANT, "1.0.0",
             pg_store._json(DEFINITION), OWNER_USER))
        pg_store._exec(
            c,
            "INSERT INTO runs (run_id, tenant_id, workflow_id, workflow_version_id, "
            "status, inputs_json, started_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            ("run_1", TENANT, "finance.recon", "wfv_one", "succeeded",
             pg_store._json({"file": "s3://in/a.csv"}), now))
        pg_store._exec(
            c,
            "INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, skill_id, "
            "status, inputs_json, outputs_json) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            ("run_1", TENANT, "step_2", "skill", "skl_recon", "succeeded",
             pg_store._json({"rows": 10}), pg_store._json({"matched": 7})))
    with patch("services.api.app._store", pg_store):
        yield TestClient(app), headers, pg_store


BODY = {"kind": "wrong_output", "description": "Số khớp chỉ 7/10",
        "expected": "phải khớp 10/10", "run_id": "run_1", "step_id": "step_2",
        "workflow_id": "finance.recon", "workflow_version_id": "wfv_one"}


def report(api, user: str = REPORTER_USER, **over) -> dict:
    client, headers, _ = api
    resp = client.post("/issues", json={**BODY, **over}, headers=headers(user))
    assert resp.status_code == 201, resp.text
    return resp.json()


class TestRouting:
    def test_routes_are_registered_without_the_api_prefix(self, api):
        """The ingress rewrites ``/api/(.*)`` → ``/$1``; a decorator carrying
        ``/api/`` would register a path the cluster can never reach."""
        client, headers, _ = api
        assert client.get("/api/issues", headers=headers()).status_code == 404
        assert client.get("/issues", headers=headers()).status_code == 200

    @pytest.mark.parametrize("method,path", [
        ("get", "/issues"), ("post", "/issues"),
        ("get", "/issues/iss_x"), ("patch", "/issues/iss_x"),
        ("get", "/issues/iss_x/timeline"),
        ("get", "/issues/iss_x/open-in-wizard"),
        ("get", "/issues/regressions?workflow_id=finance.recon"),
    ])
    def test_every_route_denies_an_anonymous_caller(self, api, method, path):
        client, _, _ = api
        kwargs = {} if method == "get" else {"json": {}}
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == 401, f"{method.upper()} {path} is not gated"

    def test_the_regressions_path_is_not_swallowed_by_the_issue_id_route(self, api):
        """``/issues/regressions`` is declared before ``/issues/{issue_id}``; if
        that order flips it becomes an issue lookup and 404s."""
        client, headers, _ = api
        resp = client.get("/issues/regressions",
                          params={"workflow_id": "finance.recon"}, headers=headers())
        assert resp.status_code == 200, resp.text
        assert resp.json()["workflow_id"] == "finance.recon"

    def test_the_slug_on_the_url_is_english_kebab_case(self):
        """rules.md §13.1: machine-read identifiers on a URL are ASCII English."""
        from fastapi.routing import APIRoute

        from services.api import routes_issues
        for route in routes_issues.router.routes:
            if not isinstance(route, APIRoute):
                continue
            for segment in route.path.strip("/").split("/"):
                if segment.startswith("{"):
                    continue
                assert segment.isascii() and segment == segment.lower()
                assert "_" not in segment, f"{route.path} uses snake_case"


class TestCreate:
    def test_the_response_is_exactly_the_contract_issue(self, api):
        issue = report(api)
        assert set(issue) == {
            "issue_id", "kind", "reporter_sub", "workflow_id", "workflow_version_id",
            "skill_id", "skill_version_id", "run_id", "step_id", "description",
            "expected", "evidence_refs", "status", "assignee_sub", "human_task_id",
            "fixed_in_version_id", "created_at", "updated_at"}
        assert issue["status"] == "open"
        assert issue["reporter_sub"] == REPORTER_USER
        assert issue["assignee_sub"] == OWNER_USER

    def test_an_unknown_field_in_the_body_is_rejected(self, api):
        """``IssueCreate`` declares ``additionalProperties: false`` — a typo'd
        field must not be silently dropped."""
        client, headers, _ = api
        resp = client.post("/issues", json={**BODY, "severity": "high"},
                           headers=headers())
        assert resp.status_code == 422, resp.text

    def test_a_bad_kind_is_a_422_naming_the_field(self, api):
        client, headers, _ = api
        resp = client.post("/issues", json={**BODY, "kind": "nonsense"},
                           headers=headers())
        assert resp.status_code == 422
        assert "kind" in resp.text

    def test_a_dangling_run_pointer_is_a_422(self, api):
        client, headers, _ = api
        resp = client.post("/issues", json={**BODY, "run_id": "run_nope"},
                           headers=headers())
        assert resp.status_code == 422, resp.text

    def test_a_cross_tenant_report_cannot_be_filed(self, api):
        client, headers, _ = api
        resp = client.post("/issues", json=BODY, headers=headers(CROSS_TENANT_USER))
        assert resp.status_code == 422, resp.text

    def test_the_owner_task_uses_the_carried_inbox_and_lands_in_human_tasks(self, api):
        """R-23's "human task catalog «issue»" — the carried inbox, not a new one.

        This replaces the IR-L3 containment test. ``human_tasks.skill_id`` used to
        be ``NOT NULL`` while ``human_inbox.create_task`` never wrote it, so every
        call raised ``NotNullViolation`` and the whole HITL inbox was down on v3.
        The integration stage made the column nullable, added ``workflow_id`` and
        taught the writer to pass both, so the task is a real row now — asserted
        here, column by column, instead of asserting the gap.
        """
        client, headers, store = api
        with store._conn() as c:
            store._exec(
                c, "INSERT INTO skills (id, tenant_id, skill_type, name, owner_sub) "
                   "VALUES (%s,%s,%s,%s,%s)",
                ("skl_recon", TENANT, "mapping", "Đối chiếu", OWNER_USER))
        issue = report(api, skill_id="skl_recon")
        assert issue["status"] == "open"
        assert issue["human_task_id"], "the owner's inbox task was not created"
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT task_type, status, skill_id, workflow_id, tenant_id "
                   "FROM human_tasks WHERE id=%s", (issue["human_task_id"],))
        task = dict(row)
        assert task["task_type"] == "issue"
        assert task["status"] == "pending"
        # Each id in its OWN column — a workflow id in skill_id would be a
        # silent-wrong join for every consumer of skill_id → skills.id.
        assert task["skill_id"] == "skl_recon"
        assert task["workflow_id"] == "finance.recon"
        assert task["tenant_id"] == TENANT
        # The owner still has the work in their queue — the loop is not broken.
        owned = client.get("/issues", params={"owner": True},
                           headers=headers(OWNER_USER)).json()
        assert [i["issue_id"] for i in owned["items"]] == [issue["issue_id"]]

    def test_a_workflow_only_issue_also_gets_a_task(self, api):
        """A report against a whole process has no skill. It still mints a task:
        ``human_tasks`` carries ``workflow_id`` and ``skill_id`` is nullable, so
        the workflow id no longer has to be squeezed into the skill column."""
        _client, _headers, store = api
        issue = report(api, skill_id=None)
        assert issue["status"] == "open"
        assert issue["human_task_id"], "a process-level report got no inbox task"
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT skill_id, workflow_id FROM human_tasks WHERE id=%s",
                (issue["human_task_id"],))
        assert dict(row) == {"skill_id": None, "workflow_id": "finance.recon"}

    def test_the_reporter_is_told_it_was_received(self, api):
        client, headers, _ = api
        issue = report(api)
        timeline = client.get(f"/issues/{issue['issue_id']}/timeline",
                              headers=headers()).json()
        assert [n["event"] for n in timeline["notifications"]] == ["received"]
        assert timeline["notifications"][0]["reporter_sub"] == REPORTER_USER


class TestReadAndScope:
    def test_a_stranger_gets_404_not_403(self, api):
        client, headers, _ = api
        issue = report(api)
        resp = client.get(f"/issues/{issue['issue_id']}",
                          headers=headers(STRANGER_USER))
        assert resp.status_code == 404, resp.text

    def test_the_page_envelope_is_the_contract_issue_page(self, api):
        client, headers, _ = api
        report(api)
        body = client.get("/issues", headers=headers()).json()
        assert set(body) == {"items", "next_cursor", "has_more"}
        assert body["has_more"] is False
        assert body["next_cursor"] is None
        assert len(body["items"]) == 1

    def test_mine_and_owner_are_different_queues(self, api):
        client, headers, _ = api
        issue = report(api)
        mine = client.get("/issues", params={"mine": True}, headers=headers()).json()
        assert [i["issue_id"] for i in mine["items"]] == [issue["issue_id"]]
        owned = client.get("/issues", params={"owner": True},
                           headers=headers(OWNER_USER)).json()
        assert [i["issue_id"] for i in owned["items"]] == [issue["issue_id"]]
        # The reporter is not the owner of this workflow → empty owner queue.
        assert client.get("/issues", params={"owner": True},
                          headers=headers()).json()["items"] == []

    def test_an_invalid_status_filter_is_a_422(self, api):
        client, headers, _ = api
        resp = client.get("/issues", params={"status": "nope"}, headers=headers())
        assert resp.status_code == 422, resp.text

    def test_the_limit_is_clamped_by_the_contract_bounds(self, api):
        client, headers, _ = api
        assert client.get("/issues", params={"limit": 0},
                          headers=headers()).status_code == 422
        assert client.get("/issues", params={"limit": 500},
                          headers=headers()).status_code == 422


class TestPatchAndLoop:
    def test_the_owner_drives_triage_and_the_reporter_hears_each_step(self, api):
        client, headers, _ = api
        issue = report(api)
        for status, event in (("triaged", "triaged"), ("fixing", "fixing")):
            resp = client.patch(f"/issues/{issue['issue_id']}", json={"status": status},
                                headers=headers(OWNER_USER))
            assert resp.status_code == 200, resp.text
            assert resp.json()["status"] == status
        resp = client.patch(f"/issues/{issue['issue_id']}",
                            json={"status": "fixed", "fixed_in_version_id": "wfv_one",
                                  "note": "đã sửa ở bản 1.1.0"},
                            headers=headers(OWNER_USER))
        assert resp.status_code == 200, resp.text
        assert resp.json()["fixed_in_version_id"] == "wfv_one"
        timeline = client.get(f"/issues/{issue['issue_id']}/timeline",
                              headers=headers()).json()
        assert [n["event"] for n in timeline["notifications"]] == [
            "received", "triaged", "fixing", "fixed"]

    def test_an_illegal_status_jump_is_a_409(self, api):
        client, headers, _ = api
        issue = report(api)
        resp = client.patch(f"/issues/{issue['issue_id']}",
                            json={"status": "fixed", "fixed_in_version_id": "wfv_one"},
                            headers=headers(OWNER_USER))
        assert resp.status_code == 409, resp.text

    def test_fixed_without_a_version_is_a_422(self, api):
        client, headers, _ = api
        issue = report(api)
        client.patch(f"/issues/{issue['issue_id']}", json={"status": "fixing"},
                     headers=headers(OWNER_USER))
        resp = client.patch(f"/issues/{issue['issue_id']}", json={"status": "fixed"},
                            headers=headers(OWNER_USER))
        assert resp.status_code == 422, resp.text

    def test_a_stranger_cannot_patch(self, api):
        client, headers, _ = api
        issue = report(api)
        resp = client.patch(f"/issues/{issue['issue_id']}",
                            json={"status": "rejected"}, headers=headers(STRANGER_USER))
        assert resp.status_code in (403, 404), resp.text

    def test_an_unknown_patch_field_is_rejected(self, api):
        client, headers, _ = api
        issue = report(api)
        resp = client.patch(f"/issues/{issue['issue_id']}", json={"priority": "high"},
                            headers=headers(OWNER_USER))
        assert resp.status_code == 422, resp.text


class TestOpenInWizard:
    def test_the_contract_shape_is_stable(self, api):
        client, headers, _ = api
        issue = report(api, evidence_refs=[{"object_key": "ev/x.xlsx"}])
        resp = client.get(f"/issues/{issue['issue_id']}/open-in-wizard",
                          headers=headers(OWNER_USER))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert set(body) == {
            "issue_id", "workflow_id", "workflow_version_id", "run_id", "step_id",
            "skill_id", "session_id", "step", "phase", "wizard_path", "evidence"}
        assert body["step"] == 3 and body["phase"] == "orchestrate"
        assert body["wizard_path"].startswith("/workflows/new/sess_abc?")
        assert body["evidence"]["step"]["outputs_json"] == {"matched": 7}
        assert body["evidence"]["refs"] == [{"object_key": "ev/x.xlsx"}]

    def test_a_stranger_cannot_deep_link_into_someone_elses_issue(self, api):
        client, headers, _ = api
        issue = report(api)
        resp = client.get(f"/issues/{issue['issue_id']}/open-in-wizard",
                          headers=headers(STRANGER_USER))
        assert resp.status_code == 404, resp.text


class TestRegressionSet:
    def test_the_suite_splits_proven_from_pending_and_carries_a_verdict(self, api):
        client, headers, _ = api
        a = report(api, description="case 1")
        report(api, description="case 2")
        client.patch(f"/issues/{a['issue_id']}", json={"status": "fixing"},
                     headers=headers(OWNER_USER))
        client.patch(f"/issues/{a['issue_id']}",
                     json={"status": "fixed", "fixed_in_version_id": "wfv_one"},
                     headers=headers(OWNER_USER))
        body = client.get("/issues/regressions",
                          params={"workflow_id": "finance.recon"},
                          headers=headers(OWNER_USER)).json()
        assert body["total"] == 2
        assert body["proven_count"] == 1 and body["pending_count"] == 1
        assert body["proven"][0]["case_id"] == a["issue_id"]
        assert body["proven"][0]["inputs"] == {"file": "s3://in/a.csv"}
        assert body["verdict"]["ok"] is False
        assert body["verdict"]["pending_count"] == 1

    def test_an_unknown_workflow_is_a_404(self, api):
        client, headers, _ = api
        resp = client.get("/issues/regressions", params={"workflow_id": "finance.nope"},
                          headers=headers(OWNER_USER))
        assert resp.status_code == 404, resp.text

    def test_another_tenant_cannot_read_the_suite(self, api):
        client, headers, _ = api
        report(api)
        resp = client.get("/issues/regressions",
                          params={"workflow_id": "finance.recon"},
                          headers=headers(CROSS_TENANT_USER))
        assert resp.status_code == 404, resp.text
