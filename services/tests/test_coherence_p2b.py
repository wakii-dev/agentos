"""P2b (teams-wizard-coherence) — the CLASSIC ``analysis`` lane is UNIFIED onto the ONE
op→agent composer (Option A).

Proves the P2b goals:

  1. ``compose_team_from_analysis`` turns a job analysis into an OP-DERIVED, ROLE-NAMED
     team (``resolve_persona`` — the ONE naming SoT — NOT a random "An <given name>") with
     RUNNABLE ops (buildable params, the team COMPILES via build_workflow_definition) and
     each transform op stamped ``provenance.{intake_idx, entry_mode:'analysis'}``.
  2. It composes through the SAME shared op→agent factory (:func:`op_to_agent`) + naming SoT
     the structured intake builder uses — the reconcile is named "An Đối Soát" exactly as
     the intake builder names it (one persona for one job, both lanes).
  3. The classic ``POST /propose`` (no intake) returns that op-derived team end-to-end,
     each card embedding its ``agent_spec``, via the SAME composer.

Deterministic (no LLM); the route tests run on the PG harness.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.ai.persona_registry import GIVEN_NAMES, resolve_persona

TENANT = "fptshop"

# A reconciliation analysis with NO ``detailed_operations`` — the composer derives the
# canonical chain heuristically (reconcile + detect) from the reconciliation intent. One
# portal source (→ fetch) + one ledger source (→ form_upload).
RECON_ANALYSIS = {
    "domain_detected": "finance",
    "confidence": 0.9,
    "data_sources": [
        {"name": "Cổng ngân hàng", "type": "api", "access_method": "portal",
         "description": "Cổng ngân hàng — đăng nhập tải sao kê"},
        {"name": "Sổ cái kế toán", "type": "database", "access_method": "ledger",
         "description": "Bút toán sổ cái"},
    ],
    "business_rules": [
        {"id": "BR-1", "condition": "đối soát giao dịch theo mã giao dịch", "action": "reconcile", "priority": 1},
        {"id": "BR-2", "condition": "chênh lệch số tiền > 0", "action": "flag", "priority": 2},
    ],
    "human_gates": [
        {"role": "Kế toán trưởng", "trigger": "reconciliation_complete", "required_action": "phê duyệt"},
    ],
    "summary": "Đối soát sao kê ngân hàng với sổ cái kế toán theo mã giao dịch.",
}

# teams-wizard-coherence P6a: a composed team's DATA agents now carry deterministic PERSONAL
# names ("An " + a curated given name) — NOT a role title, NOT a random LLM name. NON-op
# governance gate cards (approval/notify) keep their ROLE label (a gate is a role, not a
# teammate). The role/Tổ of every agent lives on its ``archetype``.
_PERSONAL_NAMES = {f"An {g}" for g in GIVEN_NAMES}
_GOVERNANCE_BASES = {"An Phê Duyệt", "An Thông Báo"}


def _base(name: str) -> str:
    """The persona base, dropping a "(context)" suffix — e.g. 'An Tải Xuất (Cổng …)'."""
    return name.split(" (", 1)[0].strip()


def _data_specs(data: dict) -> list[dict]:
    return data["agent_specs"]


# ── 1. Op-derived, role-named, runnable, provenance (unit) ──────────────────────────


class TestComposeFromAnalysis:
    def test_reconcile_is_personal_named_role_via_archetype(self):
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="Đối soát NH")
        assert res["ok"] is True, res.get("issues")
        agents = res["data"]["agents"]
        recon = [a for a in agents if a["archetype"] == "reconcile"]
        assert recon, f"no reconcile persona in {[a['archetype'] for a in agents]}"
        # teams-wizard-coherence P6a: the reconcile's display NAME is a deterministic PERSONAL
        # name (NOT the role title "An Đối Soát"); its ROLE survives on archetype=='reconcile'
        # (the Tổ bridge). resolve_persona still resolves the role label — it is just no longer
        # the agent display name. The personal name is stable for this analysis.
        assert recon[0]["name"] == "An Trí"
        assert recon[0]["name"] != resolve_persona("reconcile") == "An Đối Soát"
        assert recon[0]["archetype"] == "reconcile"

    def test_every_agent_personal_named_not_random(self):
        # P6a: DATA agents carry a deterministic PERSONAL name from the curated pool (NOT a
        # random LLM name, NOT a role title); NON-op governance gates keep their role label.
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        for a in res["data"]["agents"]:
            assert a["name"].startswith("An "), a["name"]
            if a["archetype"] in ("approval", "notify"):
                assert _base(a["name"]) in _GOVERNANCE_BASES, a["name"]
            else:
                assert _base(a["name"]) in _PERSONAL_NAMES, \
                    f"{a['name']!r} is not a personal pool name (random LLM name?)"

    def test_transform_ops_carry_analysis_provenance(self):
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        # Every spec-backed CHAIN op carries provenance entry_mode='analysis' + a
        # chain-position intake_idx; source/report ops carry none (additive scope, mirrors
        # the intake lane).
        seen_prov = 0
        for spec in _data_specs(res["data"]):
            op = spec["operations"][0]
            if spec["archetype"] in ("reconcile", "detect") or (
                spec["archetype"] == "transform" and op["kind"] in ("merge", "transform", "aggregate")
            ):
                prov = op.get("provenance")
                assert prov and prov.get("entry_mode") == "analysis", f"{spec['agent_id']}: {prov}"
                assert isinstance(prov.get("intake_idx"), int)
                seen_prov += 1
            elif spec["archetype"] in ("fetch", "form_upload", "report"):
                assert "provenance" not in op, f"{spec['agent_id']} source/report op unexpectedly stamped"
        assert seen_prov >= 1, "no transform op carried analysis provenance"

    def test_runnable_ops_have_buildable_params(self):
        # RUNNABLE: every op has concrete (non-empty) params — not a param-less sketch.
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        for spec in _data_specs(res["data"]):
            for op in spec["operations"]:
                assert op.get("params"), f"op {op.get('id')} has empty params"
        # The reconcile op is two-sided with a buildable key (the synthesized scaffold).
        recon = next(s for s in _data_specs(res["data"]) if s["archetype"] == "reconcile")
        rp = recon["operations"][0]["params"]
        assert rp.get("left_ref") and rp.get("right_ref") and rp["left_ref"] != rp["right_ref"]
        assert rp.get("key")

    def test_team_compiles_runnable_definition(self):
        # The composer GATES on build_workflow_definition; a True result means the team
        # compiled into a runnable WorkflowDefinition (contract-valid).
        from services.runtime.ai.spec_workflow import build_workflow_definition
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        g = res["data"]["current_graph"]
        definition = build_workflow_definition(
            g, res["data"]["agent_specs"], workflow_id="wf_p2b", name="x", domain="finance")
        steps = definition.get("steps") or []
        assert steps, "no runnable steps"
        spec_steps = [s for s in steps if (s.get("config") or {}).get("agent_spec")]
        assert len(spec_steps) == len(res["data"]["agent_specs"])

    def test_deterministic(self):
        a = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        b = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        assert json.dumps(a, sort_keys=True, ensure_ascii=False) == \
            json.dumps(b, sort_keys=True, ensure_ascii=False)

    def test_op_derived_one_op_per_data_agent(self):
        # "op-derived": each data agent carries EXACTLY one op (one op = one agent = one job).
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        for spec in _data_specs(res["data"]):
            assert len(spec["operations"]) == 1, f"{spec['agent_id']} is not single-op"

    def test_uses_shared_op_to_agent_factory(self):
        # ONE op→agent path: the classic chain agents have the EXACT spec shape the intake
        # builder's build_transform_agent emits (both go through op_to_agent). Compare keys.
        from services.runtime.ai._intake_build_transforms import build_transform_agent
        intake_spec, _node, issue = build_transform_agent(
            0, "reconcile",
            {"left": "a", "right": "b", "key": ["k"]},
            "Đối soát", input_refs=["a", "b"], upstream_input_types={},
        )
        assert issue is None and intake_spec is not None
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        classic_recon = next(s for s in _data_specs(res["data"]) if s["archetype"] == "reconcile")
        assert set(classic_recon) == set(intake_spec), \
            f"classic vs intake spec key drift: {set(classic_recon) ^ set(intake_spec)}"

    def test_build_refusal_on_no_source(self):
        res = compose_team_from_analysis(
            {"domain_detected": "finance", "data_sources": [], "summary": "x"},
            tenant_id=TENANT, name="x")
        assert res["ok"] is False
        assert isinstance(res.get("issues"), list) and res["issues"]


# ── 2. Classic /propose end-to-end (PG harness) ─────────────────────────────────────


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOPS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AGENT_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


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
def auth_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


_DESC = (
    "Đối soát giao dịch ví điện tử ALEPAY với sổ cái Bravo theo mã giao dịch. "
    "Kế toán trưởng duyệt kết quả. Xuất báo cáo Excel."
)


class TestProposeClassicUnified:
    def test_propose_yields_op_derived_role_named_team(self, client, auth_headers):
        # A TEXT-only requirement (no structured intake) → analyze → classic /propose. The
        # returned team is op-derived, role-named (resolve_persona, NOT random), each card
        # embeds its agent_spec, and at least one transform op carries provenance
        # entry_mode='analysis' — all via the UNIFIED composer (no propose_team, no LLM).
        r = client.post(
            "/v1/teams/from-requirement",
            data={"description": _DESC, "name": "Đội đối soát ví"},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        session_id = r.json()["data"]["session_id"]

        rp = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        assert rp.status_code == 200, rp.text
        agents = rp.json()["data"]["agents"]
        assert len(agents) >= 4

        # Personal-named (deterministic from the curated pool, not random LLM given-names);
        # NON-op governance gates keep their role label (P6a).
        for a in agents:
            assert a["name"].startswith("An "), a["name"]
            if a["archetype"] in ("approval", "notify"):
                assert _base(a["name"]) in _GOVERNANCE_BASES, a["name"]
            else:
                assert _base(a["name"]) in _PERSONAL_NAMES, f"{a['name']!r} not a personal pool name"

        # Every data card embeds its op-derived agent_spec; at least one transform op
        # carries the analysis lineage provenance.
        spec_cards = [a for a in agents if isinstance(a.get("agent_spec"), dict)]
        assert spec_cards, "no card embeds an agent_spec"
        prov_modes = {
            op.get("provenance", {}).get("entry_mode")
            for a in spec_cards for op in a["agent_spec"]["operations"]
        }
        assert "analysis" in prov_modes, f"no op carried analysis provenance: {prov_modes}"

    def test_repropose_is_idempotent_cached(self, client, auth_headers):
        # The idempotency hash keys on the analysis (the canonical chain is derived from it);
        # a second /propose with the SAME analysis returns the SAME team without recomposing.
        r = client.post(
            "/v1/teams/from-requirement",
            data={"description": _DESC, "name": "Đội đối soát ví"},
            headers=auth_headers,
        )
        session_id = r.json()["data"]["session_id"]
        r1 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        ids1 = {a["id"] for a in r1.json()["data"]["agents"]}

        import services.runtime.ai.team_compose as composer
        from unittest.mock import patch
        with patch.object(composer, "compose_team_from_analysis",
                          side_effect=composer.compose_team_from_analysis) as spy:
            r2 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        assert r2.status_code == 200, r2.text
        ids2 = {a["id"] for a in r2.json()["data"]["agents"]}
        assert ids1 == ids2, "re-propose changed the team"
        assert spy.call_count == 0, "same-analysis re-propose must short-circuit (not recompose)"
