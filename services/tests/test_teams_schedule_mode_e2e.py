"""E2E (route-level): R-3/R-4 (Issue 3+4) — manual vs auto run mode.

Exercises the real activate route (POST /teach/{sid}/activate) + the workflow
read route (GET /workflows/{wf_id}) end to end against an isolated, migrated
PostgreSQL database supplied by the PG-only test harness, so the contract a user
sees is verified — not just the activate_flow unit. The harness requires
``AGENTOPS_TEST_PG_URL`` to be a ``postgresql://`` DSN; see
``docs/_handoff/test-harness-pg-only-execution.md``.

- A MANUAL activate persists no cron, enabled=FALSE, schedule_mode='manual', and
  registers NO Temporal schedule; the workflow still lists + GET /workflows/{id}
  reports is_scheduled=False.
- An AUTO activate persists a cron + schedule_mode='auto'; GET /workflows/{id}
  reports is_scheduled=True.
- PUT /workflows/{id}/schedule flips auto→manual (parses NL server-side on the
  reverse path).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.tests._workflow_owner_support import activate_owner


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SKILL_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))
    # No Temporal host → _create_temporal_schedule returns None (dev fallback);
    # AGENTOS_REQUIRE_TEMPORAL stays unset so auto activation still succeeds.
    monkeypatch.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_rate_limits, _reset_directive_history
    from services.api.teams_session_store import reset_store
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    import services.api.app as app_mod
    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


@pytest.fixture
def auth_headers(client):
    # finance.lead → chain=fptshop (same tenant as the activated workflow row).
    resp = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _valid_graph() -> dict:
    return {
        "nodes": [{"id": "a", "type": "fetch", "data": {}},
                  {"id": "b", "type": "transform", "data": {}}],
        "edges": [{"source": "a", "target": "b"}],
    }


def _specs_for_graph() -> list[dict]:
    """skill_specs whose ids match _valid_graph() nodes (a, b) so activate builds a
    RUNNABLE definition. The R-2 fail-loud gate now refuses a stepless bare graph, so
    a seed that skips the propose LLM step must still carry specs; the schedule-mode
    behaviour under test is orthogonal to spec generation."""
    import os
    os.environ["LLM_MOCK"] = "1"
    from services.runtime.ai.spec_generator import generate_skill_specs
    analysis = {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [{"name": "src", "type": "file", "description": "x"}],
        "business_rules": [{"id": "BR-01", "condition": "x", "action": "y", "priority": 1}],
        "summary": "x",
        "detailed_operations": [{"kind": "merge", "params_sketch": {
            "mode": "concat", "expected_parts": 2, "dedupe_key": ["id"],
            "dedupe_strategy": "keep_first"}}],
    }
    specs = []
    for aid in ("a", "b"):
        proposal = {"skills": [{"id": aid, "name": f"Worker {aid}", "skill_type": "transform"}]}
        specs.append(generate_skill_specs(analysis, proposal, mock=True)["data"]["skill_specs"][0])
    return specs


def _seed_session_with_graph(headers_tenant: str = "fptshop") -> str:
    """Mint a team session carrying a ready-to-activate graph (skipping the
    upload/propose LLM steps — those are covered elsewhere). Returns session_id."""
    from services.api._teams_session import get_store
    store = get_store()
    sid = store.create_session(headers_tenant, owner="finance.lead", name="T")
    store.update(sid, current_graph=_valid_graph(), analysis={}, skill_specs=_specs_for_graph())
    return sid


class TestManualActivateE2E:
    def test_manual_activate_no_cron_enabled_false_mode_manual(self, client, auth_headers):
        sid = _seed_session_with_graph()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF Manual", "schedule_mode": "manual", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        assert data["schedule_mode"] == "manual"
        assert data["cron"] == ""
        assert data["next_run"] is None
        assert data["temporal_schedule_id"] is None
        wf_id = data["workflow_id"]

        # The persisted schedule row: no cron, disabled, mode=manual.
        from services.api.app import _store
        with _store._conn() as c:
            row = _store._fetchone(
                c, "SELECT * FROM workflow_schedules WHERE workflow_id=%s", (wf_id,))
        sched = _store._row(row)
        assert sched["cron_expression"] == ""
        assert not sched["enabled"]
        assert sched["schedule_mode"] == "manual"

        # GET /workflows/{id} → is_scheduled False for a manual workflow.
        g = client.get(f"/workflows/{wf_id}", headers=auth_headers)
        assert g.status_code == 200, g.text
        assert g.json()["is_scheduled"] is False

    def test_manual_activate_omits_schedule_ok(self, client, auth_headers):
        # Manual does NOT require a schedule string — the 422 gate is auto-only.
        sid = _seed_session_with_graph()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF Manual 2", "schedule_mode": "manual", "schedule": "", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text


class TestAutoActivateE2E:
    def test_auto_activate_is_scheduled_true(self, client, auth_headers):
        sid = _seed_session_with_graph()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF Auto", "schedule_mode": "auto",
                  "schedule": "hằng ngày lúc 8h", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        assert data["schedule_mode"] == "auto"
        assert data["cron"] == "0 8 * * *"
        wf_id = data["workflow_id"]

        g = client.get(f"/workflows/{wf_id}", headers=auth_headers)
        assert g.status_code == 200, g.text
        assert g.json()["is_scheduled"] is True

    def test_auto_activate_missing_schedule_returns_422(self, client, auth_headers):
        sid = _seed_session_with_graph()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF Auto NoSched", "schedule_mode": "auto", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert r.status_code == 422, r.text
        assert "schedule" in str(r.json())


class TestUpdateScheduleModeE2E:
    def test_auto_then_flip_to_manual(self, client, auth_headers):
        sid = _seed_session_with_graph()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF Flip", "schedule_mode": "auto",
                  "schedule": "hằng ngày lúc 8h", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        wf_id = r.json()["data"]["workflow_id"]
        # Starts scheduled.
        assert client.get(f"/workflows/{wf_id}", headers=auth_headers).json()["is_scheduled"] is True

        # Flip auto→manual via the schedule update endpoint.
        u = client.put(
            f"/workflows/{wf_id}/schedule",
            json={"schedule_mode": "manual"},
            headers=auth_headers,
        )
        assert u.status_code == 200, u.text
        body = u.json()
        assert body["schedule_mode"] == "manual"
        assert body["enabled"] is False
        assert body["cron_expression"] == ""
        assert body["next_run"] is None
        from services.api._teams_session import get_store
        activation = get_store().get(sid)["activation"]
        assert activation["schedule_mode"] == "manual"
        assert activation["next_run"] is None
        # Now no longer scheduled.
        assert client.get(f"/workflows/{wf_id}", headers=auth_headers).json()["is_scheduled"] is False

    def test_manual_then_flip_to_auto_parses_nl_serverside(self, client, auth_headers):
        sid = _seed_session_with_graph()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF Flip2", "schedule_mode": "manual", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        wf_id = r.json()["data"]["workflow_id"]
        assert client.get(f"/workflows/{wf_id}", headers=auth_headers).json()["is_scheduled"] is False

        # Flip manual→auto with a NATURAL-LANGUAGE schedule (backend parses it).
        u = client.put(
            f"/workflows/{wf_id}/schedule",
            json={"schedule_mode": "auto", "schedule": "hằng ngày lúc 8h"},
            headers=auth_headers,
        )
        assert u.status_code == 200, u.text
        body = u.json()
        assert body["schedule_mode"] == "auto"
        assert body["enabled"] is True
        assert body["cron_expression"] == "0 8 * * *"
        assert body["next_run"] is not None
        assert "T08:00:00" in body["next_run"]
        from services.api._teams_session import get_store
        activation = get_store().get(sid)["activation"]
        assert activation["schedule_mode"] == "auto"
        assert activation["next_run"] == body["next_run"]
        assert client.get(f"/workflows/{wf_id}", headers=auth_headers).json()["is_scheduled"] is True

    def test_flip_to_auto_without_schedule_when_no_existing_cron_422(self, client, auth_headers):
        sid = _seed_session_with_graph()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF Flip3", "schedule_mode": "manual", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        wf_id = r.json()["data"]["workflow_id"]
        # manual→auto with no schedule and no existing cron → 422 INVALID_SCHEDULE.
        u = client.put(
            f"/workflows/{wf_id}/schedule",
            json={"schedule_mode": "auto"},
            headers=auth_headers,
        )
        assert u.status_code == 422, u.text
        assert "INVALID_SCHEDULE" in str(u.json())

    def test_flip_to_auto_with_unrecognized_schedule_returns_canonical_problem(
            self, client, auth_headers):
        sid = _seed_session_with_graph()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF Invalid Schedule", "schedule_mode": "manual", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        wf_id = r.json()["data"]["workflow_id"]

        u = client.put(
            f"/workflows/{wf_id}/schedule",
            json={"schedule_mode": "auto", "schedule": "nice weather"},
            headers=auth_headers,
        )

        assert u.status_code == 422, u.text
        assert u.headers["content-type"].startswith("application/problem+json")
        body = u.json()
        assert body["code"] == "INVALID_SCHEDULE"
        assert body["location"]["field"] == "schedule"
        assert body["context"]["step_name"]
        assert body["context"]["step_task"]
        assert body["resolution"]["detail"]
        assert body["trace_id"] == u.headers["x-trace-id"]

    def test_manual_to_auto_creates_temporal_schedule_and_persists_id(
            self, client, auth_headers, monkeypatch):
        """Regression: a workflow activated MANUAL has no Temporal schedule. Flipping
        it to AUTO must CREATE a Temporal Schedule (not just unpause a non-existent
        one) and persist its id — otherwise the DB says enabled/auto while nothing
        ever fires (the 'dead DB-only schedule' silent-durability failure)."""
        created: dict = {}

        class _FakeClient:
            async def create_schedule(self, tsid, schedule):
                created["tsid"] = tsid
                created["paused"] = schedule.state.paused
                return tsid

            def get_schedule_handle(self, tsid):  # pragma: no cover - unused here
                raise AssertionError("manual→auto with no existing schedule must "
                                     "CREATE, not get a handle")

        import services.api.routes_workflows as rw

        async def _fake_client():
            return _FakeClient()

        monkeypatch.setattr(rw, "_get_temporal_client", _fake_client)

        sid = _seed_session_with_graph()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF Flip4", "schedule_mode": "manual", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        wf_id = r.json()["data"]["workflow_id"]

        u = client.put(
            f"/workflows/{wf_id}/schedule",
            json={"schedule_mode": "auto", "schedule": "hằng ngày lúc 8h"},
            headers=auth_headers,
        )
        assert u.status_code == 200, u.text
        assert u.json()["schedule_mode"] == "auto"
        # A Temporal schedule was created (not paused) on the flip…
        assert "tsid" in created, "manual→auto must create a Temporal schedule"
        assert created["paused"] is False
        # …and its id was persisted onto the schedule row.
        from services.api.app import _store
        with _store._conn() as c:
            row = _store._fetchone(
                c, "SELECT * FROM workflow_schedules WHERE workflow_id=%s", (wf_id,))
        sched = _store._row(row)
        assert sched["temporal_schedule_id"] == created["tsid"]
