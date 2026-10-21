"""``/teach`` trial → activate: honest trial results, activation, contract validator,

publish gate and the full-chain smoke. Split out of ``test_routes_teams.py`` (TD-0194).
Requires LLM_MOCK=1 (set by the autouse ``_env_setup`` fixture).
"""
from __future__ import annotations

from unittest.mock import patch

from services.tests._teams_flow_helpers import _refine_scaffolds, _seed_upload_samples
from services.tests._workflow_owner_support import activate_owner

# Shared fixtures/helpers (TD-0194: moved out of this module so the suite could be split
# by endpoint without copies). Importing a fixture registers it for this module.
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    _upload_requirement,
    auth_headers,
    auth_headers_operator,
    client,
)


# ── 6. Trial → returns HONEST real results (R-11: no false-green) ──────────

class TestTrial:
    def test_trial_returns_real_honest_results(self, client, auth_headers):
        """R-11 (D1 fixed): the trial now runs the REAL interpreter on real input
        frames instead of the old ``generate_sample_data`` singular-"input" sketch
        that left every spec'd skill on a blanket mock "pass". The contract this
        pins is the HONEST one:
          • per-skill ``status``/``mode`` are real (fetch-free ⇒ "simulated", else "executed"),
          • the sample path is never a publish-pass (``real_pass`` False, ``mode``
            "sample"), so a green here can never satisfy the activate gate.
        Any of pass/partial/fail/simulated is valid here — what is pinned is that none of
        them can be reached by fabricating data (spec trial-sample-grounding R-2/R-4)."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)
        _seed_upload_samples(session_id)  # R-2: no sample ⇒ refusal, not the honest run

        resp = client.post(
            f"/teach/{session_id}/trial",
            json={"mode": "sample"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # Honest roll-up over a REAL run — any of these is valid; NEVER a false green.
        assert data["overall_status"] in ("pass", "partial", "fail", "simulated")
        assert "results" in data
        assert len(data["results"]) >= 1
        # The sample (Mode A) path can NEVER be a publish-pass on its own.
        assert data["mode"] == "sample"
        assert data["real_pass"] is False
        # Honest {status, mode} per skill; R-4 adds ``skipped`` (upstream produced nothing).
        for r in data["results"]:
            assert r.get("status") in ("pass", "fail", "error", "simulated", "warning", "skipped")
            assert r.get("mode") in ("executed", "simulated", "skipped")

    def test_trial_results_persist_for_resume(self, client, auth_headers):
        """B1: trial results are saved server-side so a resumed draft shows them
        (were client-only and lost after the sessionStorage TTL)."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)
        _seed_upload_samples(session_id)  # R-2: a refusal persists no rows to resume
        trial = client.post(f"/teach/{session_id}/trial",
                            json={"mode": "sample"}, headers=auth_headers).json()["data"]

        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert detail["trial_results"], "trial_results must survive on the session"
        assert len(detail["trial_results"]) == len(trial["results"])




# ── 7. Activate → returns workflow_id ──────────────────────────────────────

class TestActivate:
    """Activate → workflow_id happy path + fail-closed gates.

    TD-0039 regression pin: these activation cases run SEQUENTIALLY in the same xdist
    worker and each performs a real ``INSERT INTO workflows`` on its OWN per-test PG clone
    (conftest ``_pg_flip_per_test_isolation``). If per-test store isolation ever regresses
    (a later test's store bound to a dropped/unmigrated clone → ``UndefinedTable: workflows``
    at activate INSERT — the original TD-0039 symptom), the 2nd+ activation case here goes
    red LOUD. Keep ≥2 activating cases in this class (or TestPublishGate) so the invariant
    stays covered without a bespoke duplicate test."""

    def test_activate_returns_workflow_id(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)
        _refine_scaffolds(session_id)  # R-05: refine the composer's needs_detail scaffold before activate

        resp = client.post(
            f"/teach/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "department_scope": ["finance"], "notify_on": ["error"], "supervisor": "lead", "workflow_name": "Test Workflow", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "workflow_id" in data
        assert data["status"] == "active"
        assert "next_run" in data

    def test_activate_empty_schedule_422_not_activated(self, client, auth_headers):
        """Fail-closed: a missing schedule returns 422 with a structured fields map
        and must NOT flip the session to activated or persist an activation blob."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)

        resp = client.post(
            f"/teach/{session_id}/activate",
            json={"schedule": "", "department_scope": ["finance"], "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "VALIDATION_ERROR", resp.text
        assert any(e["location"]["field"] == "schedule" for e in body["errors"])

        # Nothing persisted: session stays a draft, no activation blob.
        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert detail["status"] == "draft"
        assert detail["activation"] is None

    def test_activate_graph_without_specs_returns_not_runnable_422(self, client, auth_headers):
        """R-2 (AC-2.1): a session with a graph but NO skill_specs compiles to a bare
        graph (no executable steps). Activating it would silently no-op on run, so the
        gate returns 422 NOT_RUNNABLE and persists NOTHING (session stays a draft)."""
        from services.api._teams_session import get_store
        store = get_store()
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        # Seed a valid graph but force skill_specs empty (the latent-bug state).
        graph = {
            "nodes": [{"id": "a", "type": "fetch", "data": {}},
                      {"id": "b", "type": "transform", "data": {}}],
            "edges": [{"source": "a", "target": "b"}],
        }
        store.update(session_id, current_graph=graph, skill_specs=None, team_proposal={"skills": []})

        resp = client.post(
            f"/teach/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "WF noop", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        assert resp.json()["code"] == "WORKFLOW_CONTRACT_INVALID", resp.text

        # Nothing persisted — session stays a draft, no activation blob.
        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert detail["status"] == "draft"
        assert detail["activation"] is None




# ── 6b. Front-door contract validator (R-04 / RC-4) ─────────────────────────

def _contract_spec(skill_id: str, *, inputs=None, output="out", operations=None) -> dict:
    return {
        "skill_id": skill_id, "name": skill_id, "skill_type": "transform",
        "mission": skill_id, "inputs": inputs or [],
        "outputs": [{"name": output, "type": "table"}],
        "operations": operations or [{"id": f"op_{skill_id}", "kind": "transform",
                                      "input_ref": (inputs or [{}])[0].get("name"),
                                      "params": {}}],
        "version": 1,
    }


def _seed_contract_session(client, headers, *, graph, specs) -> str:
    """Force graph+specs; drop op-attribution so the coverage drift gate is N/A here."""
    from services.api._teams_session import get_store
    sid = _upload_requirement(client, headers)["data"]["session_id"]
    analysis = {**((get_store().get(sid) or {}).get("analysis") or {}), "detailed_operations": []}
    get_store().update(sid, current_graph=graph, skill_specs=specs,
                       team_proposal={"skills": []}, analysis=analysis)
    return sid


class TestContractValidate:
    """R-04 / RC-4: POST /{sid}/validate (FE readiness checklist) + the activate
    contract gate share one issue source — verify both block the hard classes and
    stay green for a clean proposed team."""

    def _clean_graph_specs(self):
        graph = {"nodes": [{"id": "a", "type": "skill", "data": {"label": "a"}},
                           {"id": "b", "type": "skill", "data": {"label": "b"}}],
                 "edges": [{"id": "e_a_b", "source": "a", "target": "b"}],
                 "parallel_groups": []}
        specs = [
            _contract_spec("a", inputs=[], output="raw",
                           operations=[{"id": "make_raw", "kind": "transform",
                                        "input_ref": None, "params": {"rules": []}}]),
            _contract_spec("b", inputs=[{"name": "raw", "type": "table"}], output="final"),
        ]
        return graph, specs

    def test_validate_clean_session_is_ok(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/teach/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True
        assert data["blocking"] == []
        assert data["counts"]["blocking"] == 0

    def test_validate_proposed_session_is_ok(self, client, auth_headers):
        # R-05 (no-silent): the composer emits a `needs_detail` detect scaffold that the
        # readiness gate INTENTIONALLY flags until refined. After the user refines it (the
        # per-skill edit form), the normal flow validates OK — no false positive on a
        # REFINED team.
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)
        _refine_scaffolds(session_id)
        resp = client.post(f"/teach/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True, data
        assert data["blocking"] == []

    def test_validate_no_graph_yet_is_ok_nothing_to_validate(self, client, auth_headers):
        # Before propose there is no graph/specs — the contract is N/A (activate's
        # own NO_GRAPH / NEEDS_SPEC gates own that state), so the checklist is green.
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        resp = client.post(f"/teach/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True
        assert data["issues"] == []

    def test_validate_missing_op_param_blocks(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        # Break b: merge mode=join with no join_key (MISSING_OP_PARAM — always hard).
        specs[1]["operations"] = [{"id": "join_it", "kind": "merge", "input_ref": "raw",
                                   "params": {"mode": "join"}}]
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/teach/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is False
        # The build gate rejects it (GRAPH_INVALID wrapping MISSING_OP_PARAM).
        assert any("MISSING_OP_PARAM" in (i.get("message") or "") or
                   i.get("code") == "MISSING_OP_PARAM" for i in data["blocking"])

    def test_validate_orphan_node_blocks(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        # Add a truly disconnected node alongside the real DAG (the wf_7c3a1adf-2f4
        # add_skill-without-insert_after defect).
        graph["nodes"].append({"id": "c", "type": "skill", "data": {"label": "c"}})
        specs.append(_contract_spec("c", inputs=[], output="nobody_reads",
                                    operations=[{"id": "op_c", "kind": "transform",
                                                 "input_ref": None, "params": {}}]))
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/teach/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is False
        assert any("ORPHAN_NODE" in (i.get("message") or "") or
                   i.get("code") == "ORPHAN_NODE" for i in data["blocking"])

    def test_validate_undeclared_session_blocks(self, client, auth_headers):
        # A real (taught, non-pending) recording-fetch with NO live bound login
        # session must be a blocking UNDECLARED_SESSION at the activate door.
        graph, specs = self._clean_graph_specs()
        specs[0]["operations"] = [{"id": "op_fetch", "kind": "fetch",
                                   "params": {"source": "recording",
                                              "access_method": "browser_recording",
                                              "recording_id": "rec_realabc123"}}]
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/teach/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is False
        assert any(i.get("code") == "UNDECLARED_SESSION" for i in data["blocking"])

    def test_activate_blocked_by_contract_gate_stays_draft(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        specs[1]["operations"] = [{"id": "join_it", "kind": "merge", "input_ref": "raw",
                                   "params": {"mode": "join"}}]
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(
            f"/teach/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "WF contract", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID", resp.text
        # The blocking contract issue (missing op param) now rides in errors[].detail.
        assert any("MISSING_OP_PARAM" in e["detail"] for e in body["errors"]), resp.text
        # Nothing persisted — session stays a draft.
        info = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert info["status"] == "draft"
        assert info["activation"] is None

    def test_activate_clean_session_passes_contract_gate(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(
            f"/teach/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "WF clean", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == "active"

    @staticmethod
    def _mcp_graph_specs(*, approval: bool):
        """A read skill (fetch, source=mcp) feeding a write skill (action, tool_call)."""
        from services.runtime.ai._skill_factory import op_to_skill

        read, rn = op_to_skill(
            "read_rows", {"id": "op_read", "kind": "fetch", "params": {
                "source": "mcp", "server": "hr", "tool": "list_people"}},
            skill_type="fetch", op_label="fetch", mission="m", node_desc="d",
            input_refs=[], out_name="people", node_type="fetch")
        write, wn = op_to_skill(
            "write_rows", {"id": "op_write", "kind": "tool_call", "params": {
                "server": "hr", "tool": "update_status",
                "arguments": {"ids": "${read_rows.people}"}}},
            skill_type="action", op_label="tool_call", mission="m", node_desc="d",
            input_refs=[], out_name="result", node_type="action")
        nodes, edges = [rn, wn], [{"id": "e1", "source": "read_rows", "target": "write_rows"}]
        if approval:
            nodes.insert(1, {"id": "ok", "type": "approval",
                             "data": {"label": "Duyệt", "approverRole": "finance.approver"}})
            edges = [{"id": "e1", "source": "read_rows", "target": "ok"},
                     {"id": "e2", "source": "ok", "target": "write_rows"}]
        return {"nodes": nodes, "edges": edges, "parallel_groups": []}, [read, write]

    def test_activate_refuses_an_mcp_write_without_an_approval_ancestor(
            self, client, auth_headers):
        """mcp-enablement R-5 through the real teach activate door: RED when the shared
        gate is removed from the build (the write would publish with no human in front
        of it). The reason names the step, and nothing is persisted."""
        graph, specs = self._mcp_graph_specs(approval=False)
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(
            f"/teach/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "WF mcp", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID", resp.text
        assert any("ERR_MCP_APPROVAL_REQUIRED" in e["detail"] and "write_rows" in e["detail"]
                   for e in body["errors"]), resp.text
        info = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert info["status"] == "draft" and info["activation"] is None

    def test_activate_names_the_catalog_reason_when_only_the_tenant_catalog_blocks(
            self, client, auth_headers):
        """The read passes the static half (op kind ⇒ L0); the tenant catalog rates the
        tool L3, so ``activate_flow``'s gate blocks and the route maps ``ERR_MCP_*`` to a
        422 that says so — RED if either the activate gate or the route branch goes."""
        from services.api.app import _store as app_store
        from services.runtime.tools import mcp_policy
        from services.runtime.tools.mcp_schema_ddl import apply_to

        graph, specs = self._mcp_graph_specs(approval=False)
        graph = {"nodes": graph["nodes"][:1], "edges": [], "parallel_groups": []}
        with app_store._conn() as conn:
            apply_to(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
                    " token_strategy, delegation_level, timeout_s) VALUES ('mcps_route', "
                    " 'fptshop', 'hr', 'http://hr.svc:8000', 'user', 'L3', 30) "
                    "ON CONFLICT DO NOTHING")
                cur.execute(
                    "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                    " input_schema, output_schema, effects, delegation_level, idempotency) "
                    "VALUES ('mcpt_route', 'fptshop', 'hr', 'list_people', "
                    " '{\"type\":\"object\"}', '{\"type\":\"object\"}', 'read', 'L3', "
                    " 'none') ON CONFLICT DO NOTHING")
            conn.commit()
        mcp_policy.invalidate_policy_cache()
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs[:1])
        resp = client.post(
            f"/teach/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "WF mcp db", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        assert "ERR_MCP_APPROVAL_REQUIRED" in resp.text and "read_rows" in resp.text, resp.text
        info = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert info["status"] == "draft" and info["activation"] is None

    def test_activate_publishes_an_mcp_write_behind_an_approval(self, client, auth_headers):
        graph, specs = self._mcp_graph_specs(approval=True)
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(
            f"/teach/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "WF mcp ok", "worker_id": activate_owner()},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == "active"

    def test_validate_cross_tenant_denied(self, client, auth_headers, auth_headers_operator):
        # Same deny shape as every other session endpoint (TestCrossTenant): 403.
        graph, specs = self._clean_graph_specs()
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/teach/{session_id}/validate", headers=auth_headers_operator)
        assert resp.status_code == 403


# ── 7b. Publish gate (R-11 / R-13): activate requires a REAL Mode B green ───

class TestPublishGate:
    """R-11 / R-13: when the per-tenant ``teams.publish_gate`` flag is ON, activate
    is blocked until the latest REAL (Mode B) trial is a genuine green — a "simulated"
    result NEVER qualifies, and a green Mode A is required first when a sample run
    happened. The flag is opt-in (default OFF) so one-click teams keep working; the
    pre-existing ``TestActivate`` cases prove the OFF (back-compat) path."""

    @staticmethod
    def _enable_gate(monkeypatch) -> None:
        # Monkeypatch the route's gate-enabled helper (worker-local) rather than
        # writing the per-tenant ``teams.publish_gate`` flag into the SHARED sqlite
        # tenant_config — which would leak across xdist workers running other fptshop
        # tests. _publish_gate_block_reason (the logic under test) is unchanged; only
        # the flag read is forced ON for this test's process.
        # P6c-BE: the activate route moved to ``routes_teams_activate`` (split of the
        # 1390-LOC routes_teams.py); ``_publish_gate_enabled`` now lives in
        # ``_teams_gates`` and is resolved through the activate module's namespace, so
        # patch it THERE (where ``activate`` looks it up) — same forced-ON behavior.
        import services.api.routes_teams_activate as rta
        monkeypatch.setattr(rta, "_publish_gate_enabled", lambda tenant_id: True)

    @staticmethod
    def _seed(session_id: str, trial_status: dict) -> None:
        from services.api._teams_session import get_store
        get_store().update(session_id, trial_status=trial_status)

    def _ready_session(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)
        _refine_scaffolds(session_id)  # R-05: refine the composer's needs_detail scaffold so activate reaches the publish gate
        return session_id

    def _activate(self, client, auth_headers, session_id):
        return client.post(
            f"/teach/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "Gated WF", "worker_id": activate_owner()},
            headers=auth_headers,
        )

    def test_gate_off_activates_without_trial(self, client, auth_headers):
        """Default (flag OFF): the gate is a no-op — a proposed team activates with
        no trial run at all (back-compat with one-click teams)."""
        session_id = self._ready_session(client, auth_headers)
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == "active"

    def test_gate_on_blocks_without_real_trial(self, client, auth_headers, monkeypatch):
        """Flag ON + no Mode B trial → 409 TRIAL_REAL_REQUIRED; nothing persisted."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        # Canonical migration: the trial-gate reason (was TRIAL_REAL_REQUIRED) is now
        # carried in the user-safe detail; no real Mode B trial happened.
        assert "Cần chạy thử thật" in body["detail"]
        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert detail["status"] == "draft"
        assert detail["activation"] is None

    def test_gate_on_blocks_on_simulated_mode_b(self, client, auth_headers, monkeypatch):
        """A Mode B run with a simulated skill is NOT a real green → 409, never bypass."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {"mode_b": {
            "overall_status": "simulated", "mode": "real_end_to_end",
            "real_pass": False, "any_simulated": True, "skills": []}})
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        # (was TRIAL_REAL_NOT_GREEN) — a simulated Mode B is not a real green.
        assert "giả lập" in body["detail"]

    def test_gate_on_requires_mode_a_green_first(self, client, auth_headers, monkeypatch):
        """When a sample (Mode A) run happened it must be green BEFORE publish even if
        Mode B is real-green — the two-stage 'cho chắc ăn'."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {
            "mode_a": {"overall_status": "fail", "mode": "sample",
                       "real_pass": False, "any_simulated": False, "skills": []},
            "mode_b": {"overall_status": "pass", "mode": "real_end_to_end",
                       "real_pass": True, "any_simulated": False, "skills": []}})
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        # (was TRIAL_MODE_A_NOT_GREEN) — the Mode A sample run must be green first.
        assert "Mode A" in body["detail"]

    def test_gate_on_allows_real_green_mode_b(self, client, auth_headers, monkeypatch):
        """A genuine Mode B real green (+ green Mode A) satisfies the gate → activate."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {
            "mode_a": {"overall_status": "pass", "mode": "sample",
                       "real_pass": False, "any_simulated": False, "skills": []},
            "mode_b": {"overall_status": "pass", "mode": "real_end_to_end",
                       "real_pass": True, "any_simulated": False, "skills": []}})
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == "active"

    def test_gate_on_tolerates_by_design_simulated_in_mode_a(self, client, auth_headers, monkeypatch):
        """Senior-review fix: Mode A is fetch-free BY DESIGN — a recording/LLM skill
        always reports "simulated" there, so a clean simulated Mode A (no failures)
        must NOT block publish when Mode B is a genuine real green. Demanding
        zero-simulated in stage 1 made publish PERMANENTLY impossible for any
        recording-backed team that ever ran Mode A (the trap this pins shut). The
        simulated-never-green invariant stays enforced in stage 2 (Mode B)."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {
            "mode_a": {"overall_status": "simulated", "mode": "sample",
                       "real_pass": False, "any_simulated": True, "skills": []},
            "mode_b": {"overall_status": "pass", "mode": "real_end_to_end",
                       "real_pass": True, "any_simulated": False, "skills": []}})
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == "active"

    def test_gate_on_spec_edit_invalidates_stale_green(self, client, auth_headers, monkeypatch):
        """Senior-review fix (stale-green hole): a spec edit AFTER a real Mode B green
        invalidates the persisted verdict — the gate must never publish an edited
        team on a green earned by the pre-edit team."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {"mode_b": {
            "overall_status": "pass", "mode": "real_end_to_end",
            "real_pass": True, "any_simulated": False, "skills": []}})
        # Mutate the team via the validated spec-edit door (PATCH the spec back —
        # still a version-bumping edit, exactly what must clear the verdict).
        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        skill_id = detail["team_proposal"]["skills"][0]["id"]
        spec_resp = client.get(
            f"/teach/{session_id}/skills/{skill_id}/spec", headers=auth_headers)
        assert spec_resp.status_code == 200, spec_resp.text
        edit_resp = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": spec_resp.json()["data"]["spec"]},
            headers=auth_headers,
        )
        assert edit_resp.status_code == 200, edit_resp.text
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        # (was TRIAL_REAL_REQUIRED) — the spec edit invalidated the stale green.
        assert "Cần chạy thử thật" in body["detail"]

    def test_detail_exposes_trial_status_for_fe_gate(self, client, auth_headers):
        """The GET detail returns the persisted trial_status verbatim so the FE gate
        hydrates from the SAME facts the activate gate reads (no row-tag inference)."""
        session_id = self._ready_session(client, auth_headers)
        seeded = {"mode_b": {"overall_status": "pass", "mode": "real_end_to_end",
                             "real_pass": True, "any_simulated": False, "skills": []}}
        self._seed(session_id, seeded)
        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert detail["trial_status"] == seeded




# ── Full chain smoke test ──────────────────────────────────────────────────

class TestFullChain:
    def test_upload_propose_directive_approve_undo(self, client, auth_headers):
        """Chain: upload → propose → directive → approve → undo."""
        # Upload
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        assert upload["data"]["analysis"]["confidence"] >= 0.6

        # Propose
        resp = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
        assert resp.status_code == 200
        skills = resp.json()["data"]["skills"]
        assert len(skills) >= 1

        # Directive
        resp = client.post(
            f"/teach/{session_id}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        directive_id = resp.json()["data"]["directive_id"]

        # Approve
        resp = client.post(
            f"/teach/{session_id}/directive/approve",
            json={"directive_id": directive_id},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["applied"] is True

        # Undo
        resp = client.post(
            f"/teach/{session_id}/directive/undo",
            json={},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["reverted"] is True
