"""Package 3B — the trial lifecycle through the real HTTP route, on real PostgreSQL.

MR394 Stage 18. The store-level state machine is proved in
``test_teams_trial_state_machine.py`` and the concurrency in
``test_teams_trial_concurrency_pg.py``. THIS file traces one value across the
producer→consumer boundary the frontend reads: a stale green plus stale failed rows
are seeded, ``POST /teach/{id}/trial`` refuses as not-ready, and
``GET /teach/{id}`` is then asserted key-by-key — that projection is exactly what the
typed FE trial mapper consumes. (That mapper lived in the legacy v2 FE app, which
TD-0407 deleted from this repo; the key-by-key assertions are unchanged and keep
pinning the wire projection for the next consumer.)

Package 3B does NOT change the wire KEY SET. It changes the VALUES the not-ready
branch leaves behind: before 3B the refusal wrote ``trial_status`` alone, so GET
detail still served the stale rows and the stale ``mode_b`` green.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

TENANT = "fptshop"
OWNER = "finance.lead"

GREEN_MODE_B = {"overall_status": "pass", "mode": "real_end_to_end",
                "real_pass": True, "any_simulated": False, "skills": []}
STALE_ROWS = [{"skill_id": "a1", "skill_name": "An Khánh", "status": "fail",
               "duration_ms": 12, "output_summary": "cột thiếu"}]

# The trial keys GET /teach/{id} projects — the FE mapping's whole input.
WIRE_TRIAL_KEYS = ("trial_results", "trial_status", "publish_gate_enabled")


@pytest.fixture(autouse=True)
def _dev_auth(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))


@pytest.fixture
def client_and_store():
    from services.api.teams_session_store import (
        TeamsSessionStore,
        get_teams_session_store,
        reset_store,
    )
    import services.api.app as app_mod

    reset_store()
    store = get_teams_session_store()
    assert isinstance(store, TeamsSessionStore), "harness must be PostgreSQL-backed"
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    login = client.post("/auth/login", json={"username": OWNER, "password": "demo"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    try:
        yield client, store, headers
    finally:
        reset_store()


def _seed_not_ready_draft(store) -> str:
    """A draft that will be refused as not-ready (an unresolved intake input) while
    ALREADY holding a real Mode-B green and stale failed rows."""
    sid = store.create_session(TENANT, owner=OWNER, name="lifecycle-trace")
    store.update(
        sid,
        expect_tenant=TENANT,
        team_proposal={"skills": [{"skill_id": "a1", "name": "An Khánh"}]},
        current_graph={"nodes": [{"id": "a1"}], "edges": []},
        intake_spec={"unresolved": [{"kind": "source_choice", "step_id": "s1"}]},
        trial_status={"latest": GREEN_MODE_B, "mode_b": GREEN_MODE_B},
        trial_results=STALE_ROWS,
    )
    return sid


class TestNotReadyThroughTheRoute:
    def test_refusal_clears_rows_and_the_stale_green_and_the_wire_shows_it(
        self, client_and_store
    ):
        client, store, headers = client_and_store
        sid = _seed_not_ready_draft(store)

        before = client.get(f"/teach/{sid}", headers=headers)
        assert before.status_code == 200, before.text
        assert before.json()["data"]["trial_results"] == STALE_ROWS
        assert before.json()["data"]["trial_status"]["mode_b"]["real_pass"] is True

        refusal = client.post(f"/teach/{sid}/trial", headers=headers,
                              json={"mode": "real"})
        assert refusal.status_code == 200, refusal.text
        body = refusal.json()["data"]
        assert body["not_ready"] is True
        assert body["results"] == []

        # The persisted authority — one transaction, both halves.
        blob = store.get(sid)
        assert blob["trial_results"] == []
        assert blob["trial_status"] == {
            "latest": {"overall_status": "not_ready", "mode": "real_end_to_end",
                       "real_pass": False, "any_simulated": False,
                       "not_ready": True, "skills": []},
        }
        assert "mode_b" not in blob["trial_status"], "stale real-pass authority survived"
        assert blob["active_trial_run_id"] is None
        assert blob["trial_generation"] == 1

        # …and the wire the FE mapping consumes.
        after = client.get(f"/teach/{sid}", headers=headers)
        assert after.status_code == 200, after.text
        data = after.json()["data"]
        for key in WIRE_TRIAL_KEYS:
            assert key in data, f"{key} must be PRESENT on the wire, not absent"
        assert data["trial_results"] == [], "present-and-empty is the HYDRATE signal"
        assert data["trial_status"]["latest"]["not_ready"] is True
        assert "mode_b" not in data["trial_status"]

    def test_the_wire_key_set_is_unchanged_by_3b(self, client_and_store):
        """The authority keys stay SERVER-SIDE: the whitelist projection must not start
        leaking ``trial_generation`` / ``active_trial_run_id`` to the client."""
        client, store, headers = client_and_store
        sid = _seed_not_ready_draft(store)
        store.begin_trial(sid, TENANT)

        data = client.get(f"/teach/{sid}", headers=headers).json()["data"]
        assert "trial_generation" not in data
        assert "active_trial_run_id" not in data
        blob = store.get(sid)
        assert blob["trial_generation"] == 1 and blob["active_trial_run_id"]

    def test_the_publish_gate_stays_closed_after_a_refusal(self, client_and_store):
        """Backend activation gate — the green the refusal cleared must not reopen it."""
        from services.api._teams_gates import _publish_gate_block_reason

        client, store, headers = client_and_store
        sid = _seed_not_ready_draft(store)
        assert _publish_gate_block_reason(store.get(sid)["trial_status"]) is None

        client.post(f"/teach/{sid}/trial", headers=headers,
                    json={"mode": "real"})
        blocked = _publish_gate_block_reason(store.get(sid)["trial_status"])
        assert blocked is not None and blocked["error"] == "TRIAL_REAL_REQUIRED"

    def test_a_second_refusal_does_not_wedge_the_authority(self, client_and_store):
        """Idempotent from the caller's point of view: each refusal is its own revision,
        and neither leaves an active run behind."""
        client, store, headers = client_and_store
        sid = _seed_not_ready_draft(store)
        for expected in (1, 2):
            client.post(f"/teach/{sid}/trial", headers=headers,
                        json={"mode": "real"})
            blob = store.get(sid)
            assert blob["trial_generation"] == expected
            assert blob["active_trial_run_id"] is None


class TestMultiSourceSampleFailLoudThroughTheRoute:
    """Missing upload samples, end to end through the route.

    TD-0053 originally refused the WHOLE run as not-ready as soon as any one of ≥2 upload
    sources lacked a sample — because back then the alternative was silently cross-assigning
    source #1's sample to source #2, which surfaces downstream as a bogus "column absent".

    spec trial-sample-grounding R-2 (OQ-1 = 1-B) removed that cross-assign, so the trade-off
    changed: a PARTIAL miss now runs, reporting the un-sampled branch as ``simulated`` (naming
    the source) while the branch that DOES have a sample earns a real verdict — which the
    whole-run refusal made impossible. The refusal is kept for the one case where running is
    pointless: NO upload source has a sample."""

    @staticmethod
    def _seed_two_source_missing_sample(store) -> str:
        specs = [
            {"skill_id": "cqt", "name": "Nguồn CQT", "skill_type": "form_upload",
             "inputs": [{"name": "cqt_upload", "type": "table", "source": "upload"}],
             "outputs": [], "operations": []},
            {"skill_id": "frt", "name": "Nguồn FRT", "skill_type": "form_upload",
             "inputs": [{"name": "frt_upload", "type": "table", "source": "upload"}],
             "outputs": [], "operations": []},
        ]
        sid = store.create_session(TENANT, owner=OWNER, name="two-source-trial")
        store.update(
            sid, expect_tenant=TENANT,
            # ``id`` is what ``run_real_trial`` keys its skill map on (and what a real proposal
            # carries). Keyed by ``skill_id`` alone the graph order matched nothing and the run
            # produced ZERO result rows — invisible while the only assertion was the refusal.
            team_proposal={"skills": [
                {"id": s["skill_id"], "skill_id": s["skill_id"], "name": s["name"],
                 "skill_spec": s} for s in specs]},
            current_graph={"nodes": [{"id": "cqt"}, {"id": "frt"}], "edges": []},
            skill_specs=specs,
            intake_spec={"sample_columns": {
                "intake:cqt": {"__slot__": "intake:cqt", "files": [
                    {"filename": "a.xlsx", "columns": ["ColA"], "row_sample": [{"ColA": 1}]}]},
            }},  # only cqt has a sample; frt's is missing
        )
        return sid

    @staticmethod
    def _seed_two_sources_no_sample(store) -> str:
        sid = TestMultiSourceSampleFailLoudThroughTheRoute._seed_two_source_missing_sample(store)
        store.update(sid, expect_tenant=TENANT, intake_spec={"sample_columns": {}})
        return sid

    def test_partial_miss_runs_and_reports_the_un_sampled_source_as_simulated(self, client_and_store):
        """R-2 (a)+(c) on the wire: source #2 is ``simulated`` naming itself, source #1 still
        runs for real, and the gate stays shut because a simulated row is never a real pass."""
        client, store, headers = client_and_store
        sid = self._seed_two_source_missing_sample(store)

        resp = client.post(f"/teach/{sid}/trial", headers=headers, json={"mode": "sample"})
        assert resp.status_code == 200, resp.text
        body = resp.json()["data"]
        assert body.get("not_ready") is not True, "a partial miss must no longer refuse the run"

        rows = {r["skill_id"]: r for r in body["results"]}
        assert rows["frt"]["status"] == "simulated"
        assert rows["frt"]["error_meta"]["error_code"] == "upload_sample"
        assert "tệp mẫu" in rows["frt"]["output_summary"]
        # Source #1 was NOT dragged down with it — and never got frt's frame either.
        assert rows["cqt"]["status"] != "simulated"
        assert body["real_pass"] is False and body["overall_status"] != "pass"

    def test_no_source_with_a_sample_is_not_ready_on_the_wire(self, client_and_store):
        """R-2 (b): nothing is verifiable, so refuse up front with one actionable verdict
        instead of a screen of "Mô phỏng" rows carrying no signal."""
        client, store, headers = client_and_store
        sid = self._seed_two_sources_no_sample(store)

        resp = client.post(f"/teach/{sid}/trial", headers=headers, json={"mode": "sample"})
        assert resp.status_code == 200, resp.text
        body = resp.json()["data"]
        assert body["not_ready"] is True
        assert body["overall_status"] == "not_ready"
        assert body["real_pass"] is False
        blocking = body["blocking"]
        assert blocking and blocking[0]["code"] == "MISSING_SAMPLE_FOR_SOURCE"
        assert blocking[0]["where"].startswith("trial.sample.")  # the source is named
        # The FE renders canonical_issues — the value must survive to the wire.
        assert body["canonical_issues"][0]["code"] == "MISSING_SAMPLE_FOR_SOURCE"


class TestRouteUsesTheNamedTransitions:
    def test_the_route_takes_a_start_token_and_completes_under_cas(self):
        """Structural, on the AST: the trial route must not reach the generic write door
        for verdict authority any more — it begins a revision and completes with the
        compare-and-set, and it handles the stale outcome instead of ignoring it."""
        import ast
        import inspect
        import textwrap

        from services.api.routes_teams_trial import trial_run

        source = textwrap.dedent(inspect.getsource(trial_run))
        tree = ast.parse(source)
        calls = {
            node.func.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        assert {"begin_trial", "complete_trial", "record_trial_not_ready"} <= calls
        assert "update" not in calls, (
            "the trial route still writes verdict authority through the generic door"
        )
        handlers = [
            handler for node in ast.walk(tree)
            if isinstance(node, ast.Try) for handler in node.handlers
            if isinstance(handler.type, ast.Name) and handler.type.id == "StaleTrialError"
        ]
        assert handlers, "a stale completion must be handled, not propagated blindly"

    def test_the_start_token_is_claimed_after_every_refusal_gate(self):
        """Ordering matters: a request that is REFUSED must not claim a revision or
        leave a dangling active run. So ``begin_trial`` has to sit after the readiness
        block and the session-liveness gate, and immediately before the run dispatches.
        """
        import ast
        import inspect
        import textwrap

        from services.api.routes_teams_trial import trial_run

        tree = ast.parse(textwrap.dedent(inspect.getsource(trial_run)))
        wanted = {"_trial_readiness_block", "assert_trial_sessions_live",
                  "begin_trial", "run_real_trial", "complete_trial"}
        lines: dict[str, int] = {}
        for node in ast.walk(tree):
            # ``run_real_trial`` is PASSED to ``asyncio.to_thread``, not called, so match
            # bare name references too — otherwise this check silently covers four of five.
            name = (
                node.func.attr if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                else node.func.id if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                else node.id if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
                else None
            )
            if name in wanted and name not in lines:
                lines[name] = node.lineno

        assert set(lines) == wanted, f"missing from the route body: {sorted(wanted - set(lines))}"
        assert lines["_trial_readiness_block"] < lines["begin_trial"]
        assert lines["assert_trial_sessions_live"] < lines["begin_trial"]
        assert lines["begin_trial"] < lines["run_real_trial"] < lines["complete_trial"]
