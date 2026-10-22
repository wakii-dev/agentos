"""``/teach`` graph edits: directive → approve → undo, and per-skill spec read/edit.

Split out of ``test_routes_teams.py`` (TD-0194).
Requires LLM_MOCK=1 (set by the autouse ``_env_setup`` fixture).
"""
from __future__ import annotations

import copy

import pytest

# Shared fixtures/helpers (TD-0194: moved out of this module so the suite could be split
# by endpoint without copies). Importing a fixture registers it for this module.
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    _seed_session_with_spec,
    _upload_requirement,
    auth_headers,
    auth_headers_operator,
    auth_headers_same_tenant,
    client,
)


# ── 3. Directive → returns directive_id + preview ───────────────────────────

class TestDirective:
    def test_directive_returns_preview(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)

        resp = client.post(
            f"/teach/{session_id}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "directive_id" in data
        assert "preview_graph" in data


# ── 4. Approve → applies ───────────────────────────────────────────────────

class TestApprove:
    def test_approve_applies_graph(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)

        dir_resp = client.post(
            f"/teach/{session_id}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers,
        )
        directive_id = dir_resp.json()["data"]["directive_id"]

        resp = client.post(
            f"/teach/{session_id}/directive/approve",
            json={"directive_id": directive_id},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["applied"] is True
        assert "current_graph" in data

    def test_approve_syncs_config_draft_to_proposal(self, client, auth_headers):
        """An approved config directive must also update the proposal card's
        config_draft (which the Đề xuất view reads), not just current_graph."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        prop = client.post(f"/teach/{session_id}/propose", headers=auth_headers).json()["data"]
        skill_id = prop["skills"][0]["id"]

        dir_resp = client.post(
            f"/teach/{session_id}/directive",
            json={"directive": "set schedule to weekly", "scope": "skill", "skill_id": skill_id},
            headers=auth_headers,
        )
        directive_id = dir_resp.json()["data"]["directive_id"]
        approve = client.post(
            f"/teach/{session_id}/directive/approve",
            json={"directive_id": directive_id}, headers=auth_headers,
        )
        assert approve.status_code == 200, approve.text

        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        skill = next(a for a in detail["team_proposal"]["skills"] if a["id"] == skill_id)
        assert skill["config_draft"].get("schedule") == "weekly", skill["config_draft"]


# ── 4a. GET reconciles recording binding from skills.config_json (F-31) ──────

@pytest.mark.xdist_group("recording_binding_hydration")
class TestRecordingBindingHydration:
    """F-31 (docs/specs/teams-new-ux-functional-fixes.html).

    A recording taught after propose is written to the standalone skill's
    ``skills.config_json`` (PUT /skills/{id}/config), never back into the frozen
    team_proposal snapshot. GET /teach/{id} must reconcile the two so a taught
    skill never resurfaces as the upload form ("needs teaching") on resume/reload.

    Grouped onto one xdist worker: both tests touch the shared (un-reset-between-tests)
    skills table under the same deterministic mock skill id, so they must run serially.
    """

    def test_get_draft_hydrates_recording_id_from_config_json(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        prop = client.post(f"/teach/{session_id}/propose", headers=auth_headers).json()["data"]
        skill_id = prop["skills"][0]["id"]
        # The proposal snapshot carries no recording binding.
        assert not (prop["skills"][0].get("config_draft") or {}).get("recording_id")

        # Simulate teaching: the binding persists to workers.config_json (what
        # PUT /workers/{id}/config writes, _hydrate_recording_bindings reads).
        import services.api.app as app_mod
        st = app_mod.get_store()
        with st._conn() as c:
            st._exec(c, "DELETE FROM workers WHERE worker_id=%s", (skill_id,))
            st._exec(c, "INSERT INTO workers (worker_id, config_json, tenant_id) VALUES (%s, %s, 'frt')",
                     (skill_id, st._json({"recording_id": "rec_hydrate_1",
                                          "access_method": "browser_recording"})))

        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        skill = next(a for a in detail["team_proposal"]["skills"] if a["id"] == skill_id)
        assert skill["config_draft"].get("recording_id") == "rec_hydrate_1", skill["config_draft"]
        assert skill["config_draft"].get("access_method") == "browser_recording"

        # Cleanup so the row does not leak into sibling tests (the workers table is
        # not reset between tests — only the session store is).
        with st._conn() as c:
            st._exec(c, "DELETE FROM workers WHERE worker_id=%s", (skill_id,))

    def test_get_draft_without_binding_leaves_proposal_untouched(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        prop = client.post(f"/teach/{session_id}/propose", headers=auth_headers).json()["data"]
        # Clean slate: ensure no leftover roster rows for these ids (the workers table
        # is not reset between tests), so we truly verify the no-binding path.
        import services.api.app as app_mod
        st = app_mod.get_store()
        with st._conn() as c:
            for a in prop["skills"]:
                st._exec(c, "DELETE FROM workers WHERE worker_id=%s", (a["id"],))
        # No skill rows with a recording_id → no injection, no crash.
        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        for a in detail["team_proposal"]["skills"]:
            assert not (a.get("config_draft") or {}).get("recording_id")


# ── 4b. Approve rejects graph with orphan edges (R-01 regression guard) ─────

class TestApproveGraphIntegrity:
    """R-01 regression guard (docs/specs/teams-new-ux-functional-fixes.html).

    A directive whose after_graph contains orphan edges (edge source/target not
    present in the node set) MUST be rejected at approve time with 422
    GRAPH_INVALID — never persisted. Reproduces the original P0 where activating
    a flow built from such a graph failed downstream with HTTP 400.
    """

    def _seed_session_with_graph(self, client, headers):
        upload = _upload_requirement(client, headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=headers)
        return session_id

    def test_approve_orphan_edge_returns_422_and_does_not_persist(self, client, auth_headers):
        from services.api._teams_session import get_directive_history, get_store

        session_id = self._seed_session_with_graph(client, auth_headers)

        store = get_store()
        sess = store.get(session_id)
        before_graph = sess["current_graph"]

        # Craft an after_graph that references a node that does not exist.
        orphan_after = {
            "nodes": [{"id": "a", "type": "fetch", "position": {"x": 0, "y": 0},
                       "data": {"label": "A", "stepType": "fetch", "title": "A", "config": {}}}],
            "edges": [{"id": "e_a_ghost", "source": "a", "target": "ghost_node"}],
            "parallel_groups": [],
        }

        history = get_directive_history()
        history.record(
            session_id=session_id,
            directive_id="dir_orphan_test",
            before_graph=before_graph,
            after_graph=orphan_after,
            operations=[{"type": "add_branch", "from_skill_id": "a", "true_target": "ghost_node"}],
            interpretation="seed orphan edge",
        )

        resp = client.post(
            f"/teach/{session_id}/directive/approve",
            json={"directive_id": "dir_orphan_test"},
            headers=auth_headers,
        )

        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        assert any(e["code"] == "GRAPH_INVALID" for e in body["errors"])

        # Pending directive must be rejected (removed) — nothing persisted.
        assert history.get_pending(session_id) is None
        # Stored graph must remain the original, valid one.
        assert store.get(session_id)["current_graph"] == before_graph


# ── 5. Undo → reverts ─────────────────────────────────────────────────────

class TestUndo:
    def test_undo_reverts_graph(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)

        # Apply a directive
        dir_resp = client.post(
            f"/teach/{session_id}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers,
        )
        directive_id = dir_resp.json()["data"]["directive_id"]
        client.post(
            f"/teach/{session_id}/directive/approve",
            json={"directive_id": directive_id},
            headers=auth_headers,
        )

        # Undo
        resp = client.post(
            f"/teach/{session_id}/directive/undo",
            json={},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["reverted"] is True
        assert "current_graph" in data




# ── 10. Skill spec read / edit ─────────────────────────────────────────────


class TestSkillSpecRead:
    def test_get_returns_spec(self, client, auth_headers):
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        resp = client.get(f"/teach/{session_id}/skills/{skill_id}/spec", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["spec"]["skill_id"] == skill_id
        assert data["version"] == spec["version"]

    def test_get_missing_spec_returns_404(self, client, auth_headers):
        session_id, _skill_id, _spec = _seed_session_with_spec(client, auth_headers)
        resp = client.get(f"/teach/{session_id}/skills/nope_999/spec", headers=auth_headers)
        assert resp.status_code == 404
        assert "SPEC_NOT_FOUND" in str(resp.json())

    def test_get_other_tenant_denied(self, client, auth_headers, auth_headers_operator):
        session_id, skill_id, _spec = _seed_session_with_spec(client, auth_headers)
        resp = client.get(f"/teach/{session_id}/skills/{skill_id}/spec", headers=auth_headers_operator)
        assert resp.status_code == 403

    def test_get_other_user_same_tenant_denied(self, client, auth_headers, auth_headers_same_tenant):
        session_id, skill_id, _spec = _seed_session_with_spec(client, auth_headers)
        resp = client.get(f"/teach/{session_id}/skills/{skill_id}/spec", headers=auth_headers_same_tenant)
        assert resp.status_code == 403

    def test_get_spec_unknown_session_returns_404(self, client, auth_headers):
        """A spec GET on a session that does not exist must 404 (session-not-found),
        not 500 or leak a different session's spec."""
        resp = client.get("/teach/ghost_session_zzz/skills/a1/spec", headers=auth_headers)
        assert resp.status_code == 404


class TestSkillSpecEdit:
    def test_valid_edit_bumps_version_and_persists(self, client, auth_headers):
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        edited = copy.deepcopy(spec)
        edited["mission"] = "Mission updated by editor."

        resp = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": edited}, headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["version"] == spec["version"] + 1
        assert data["spec"]["mission"] == "Mission updated by editor."

        # Persisted: GET reflects the new version + content.
        got = client.get(f"/teach/{session_id}/skills/{skill_id}/spec", headers=auth_headers)
        assert got.json()["data"]["version"] == spec["version"] + 1
        assert got.json()["data"]["spec"]["mission"] == "Mission updated by editor."

    def test_valid_edit_syncs_proposal_card(self, client, auth_headers):
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        edited = copy.deepcopy(spec)
        edited["mission"] = "Synced into proposal card."
        resp = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": edited}, headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text

        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        card = next(a for a in detail["team_proposal"]["skills"] if a["id"] == skill_id)
        assert card["skill_spec"]["mission"] == "Synced into proposal card."
        assert card["skill_spec"]["version"] == spec["version"] + 1

    def test_invalid_edit_returns_422_and_does_not_persist(self, client, auth_headers):
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        broken = copy.deepcopy(spec)
        # Remove a structurally-required field → validator fails closed.
        del broken["operations"]

        resp = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": broken}, headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "VALIDATION_ERROR"
        # Structured errors list present (canonical ValidationIssue shape).
        errors = body["errors"]
        assert isinstance(errors, list) and len(errors) >= 1
        assert {"code", "detail", "pointer"} <= set(errors[0].keys())

        # Nothing persisted: version unchanged, operations intact.
        got = client.get(f"/teach/{session_id}/skills/{skill_id}/spec", headers=auth_headers)
        assert got.json()["data"]["version"] == spec["version"]
        assert "operations" in got.json()["data"]["spec"]

    def test_invalid_expr_returns_422(self, client, auth_headers):
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        broken = copy.deepcopy(spec)
        broken["inputs"][0]["constraint"] = "expr: len(cqt_files =="  # unparseable
        resp = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": broken}, headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        assert resp.json()["code"] == "VALIDATION_ERROR", resp.text

    def test_path_skill_id_is_authoritative(self, client, auth_headers):
        """A client-supplied skill_id mismatch must be overwritten by the path."""
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        edited = copy.deepcopy(spec)
        edited["skill_id"] = "client_tampered_id"
        resp = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": edited}, headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["spec"]["skill_id"] == skill_id

    def test_edit_missing_skill_returns_404(self, client, auth_headers):
        session_id, _skill_id, spec = _seed_session_with_spec(client, auth_headers)
        resp = client.patch(
            f"/teach/{session_id}/skills/ghost_404/spec",
            json={"spec": spec}, headers=auth_headers,
        )
        assert resp.status_code == 404

    def test_edit_other_tenant_denied(self, client, auth_headers, auth_headers_operator):
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        resp = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": spec}, headers=auth_headers_operator,
        )
        assert resp.status_code == 403

    def test_edit_other_user_same_tenant_denied(self, client, auth_headers, auth_headers_same_tenant):
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        resp = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": spec}, headers=auth_headers_same_tenant,
        )
        assert resp.status_code == 403

    def test_edit_spec_unknown_session_returns_404(self, client, auth_headers):
        """A spec PATCH on a non-existent session must fail-closed with 404 before
        any validation/persist — session ownership is checked first."""
        resp = client.patch(
            "/teach/ghost_session_zzz/skills/a1/spec",
            json={"spec": {}}, headers=auth_headers,
        )
        assert resp.status_code == 404

    def test_consecutive_edits_bump_version_monotonically(self, client, auth_headers):
        """Each successful edit bumps version on top of the *persisted* version, so
        two consecutive edits land at base+1 then base+2 (no reset to base)."""
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)
        base = spec["version"]

        first = copy.deepcopy(spec)
        first["mission"] = "First edit."
        r1 = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": first}, headers=auth_headers,
        )
        assert r1.status_code == 200, r1.text
        assert r1.json()["data"]["version"] == base + 1

        # Re-fetch persisted spec; the next edit must build on base+1.
        persisted = client.get(
            f"/teach/{session_id}/skills/{skill_id}/spec", headers=auth_headers,
        ).json()["data"]["spec"]
        second = copy.deepcopy(persisted)
        second["mission"] = "Second edit."
        r2 = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": second}, headers=auth_headers,
        )
        assert r2.status_code == 200, r2.text
        assert r2.json()["data"]["version"] == base + 2

    def test_invalid_edit_does_not_corrupt_proposal_card(self, client, auth_headers):
        """An invalid PATCH must leave BOTH the flat spec list AND the proposal
        card's embedded spec untouched (version + operations intact)."""
        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)

        # Land one valid edit first so the card is at base+1.
        good = copy.deepcopy(spec)
        good["mission"] = "Card baseline."
        ok = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": good}, headers=auth_headers,
        )
        assert ok.status_code == 200, ok.text
        bumped = spec["version"] + 1

        # Now a structurally-broken edit must be rejected without side effects.
        broken = copy.deepcopy(good)
        del broken["operations"]
        bad = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": broken}, headers=auth_headers,
        )
        assert bad.status_code == 422, bad.text

        detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        card = next(a for a in detail["team_proposal"]["skills"] if a["id"] == skill_id)
        assert card["skill_spec"]["version"] == bumped
        assert "operations" in card["skill_spec"]

    def test_edit_spec_clears_both_trial_status_and_trial_results(self, client, auth_headers):
        """TD-0030: a spec edit invalidates BOTH persisted trial fields — the
        publish gate reads ``trial_status`` (R-11/R-13) and the FE resume banner
        reads ``trial_results`` (B1). Clearing only one lets the FE render a stale
        red banner citing a column the user just fixed.

        The rule is enforced at the persistence boundary (see
        ``teams_session_store._apply_trial_verdict_invariant`` +
        ``test_teams_session_store_invariants``) so PATCH /spec need only reset
        ``trial_status={}``; the store auto-clears the sibling half. This route-
        level regression pins the END-TO-END guarantee (FE resume payload
        actually receives an empty list) so a future refactor of either the
        store invariant OR the route logic surfaces here."""
        from services.api._teams_session import get_store

        session_id, skill_id, spec = _seed_session_with_spec(client, auth_headers)

        # Populate BOTH halves as if a prior trial had run and failed. Shape is not
        # important — non-empty is what makes the stale-render bug reproducible.
        store = get_store()
        store.update(
            session_id,
            trial_status={"latest": {"status": "fail"}, "mode_b": {"status": "fail"}},
            trial_results=[{
                "skill_id": skill_id,
                "status": "fail",
                "error_meta": {"detail": "col X not present in sample"},
            }],
        )
        pre = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert pre["trial_results"], "precondition: trial_results must be non-empty before the edit"

        # Edit the spec (any valid change works — mission mutation keeps it simple).
        edited = copy.deepcopy(spec)
        edited["mission"] = "Mission bumped to invalidate trial."
        resp = client.patch(
            f"/teach/{session_id}/skills/{skill_id}/spec",
            json={"spec": edited}, headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text

        # Post-edit: BOTH fields must be cleared. Not one, not the other — both.
        # A future refactor that clears only trial_status will re-open TD-0030.
        post = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert post["trial_results"] == [], (
            "trial_results must be cleared on spec edit (TD-0030). Got: "
            f"{post['trial_results']!r}"
        )
        # trial_status is not always echoed on the team-detail payload; read from
        # the store directly to assert the invariant at the source of truth.
        sess = store.get(session_id) or {}
        assert sess.get("trial_status") in ({}, None), (
            "trial_status must be cleared on spec edit (TD-0030). Got: "
            f"{sess.get('trial_status')!r}"
        )

    def test_reset_trial_results_alone_clears_status_on_pg(self, client, auth_headers):
        """TD-0030 Rule B (reverse direction) on the REAL PostgreSQL backend.

        The re-analyze reset (``routes_teams.create_from_requirement`` with a
        ``reanalyze_session_id``) wipes derived state and sets ``trial_results=[]``
        but not ``trial_status``. The store's SYMMETRIC invariant must auto-clear
        the sibling ``trial_status`` half in the SAME persist — otherwise a verdict
        for a team that no longer exists lingers (mirror of the original TD-0030
        hole). Rule A is E2E-covered above; this pins Rule B on PG (the in-memory
        lane is in ``test_teams_session_store_invariants``) so the invariant is
        proven on the backend that ships, through the real ``data || jsonb`` merge."""
        from services.api._teams_session import get_store

        session_id, skill_id, _spec = _seed_session_with_spec(client, auth_headers)
        store = get_store()
        # Seed BOTH halves as if a prior trial ran.
        store.update(
            session_id,
            trial_status={"latest": {"status": "fail"}},
            trial_results=[{"skill_id": skill_id, "status": "fail"}],
        )
        pre = store.get(session_id) or {}
        assert pre.get("trial_status") and pre.get("trial_results"), "precondition: both halves set"

        # Chiều B: clear ONLY trial_results (the re-analyze reset shape) → the store
        # must auto-clear trial_status too.
        store.update(session_id, trial_results=[])

        post = store.get(session_id) or {}
        assert post.get("trial_results") == []
        assert post.get("trial_status") in ({}, None), (
            "trial_status must be auto-cleared when trial_results resets to empty "
            f"(TD-0030 Rule B, PG backend). Got: {post.get('trial_status')!r}"
        )
