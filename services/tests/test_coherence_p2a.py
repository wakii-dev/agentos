"""P2a (teams-wizard-coherence) — structured intake routed through the CANONICAL
op-chain + op-level provenance + the /propose convergence guard.

Proves the three P2a goals:

  1. ``build_from_mapped`` composes its transform agents FROM the canonical op-chain
     (``work_chain.intake_transforms_to_chain``) and STAMPS each built transform op with
     ``provenance = {intake_idx, entry_mode:'intake'}`` — the index matching the op's
     position in the chain (== its index in ``intake.transforms[]``). The built agents/ops
     are OTHERWISE unchanged (role-named via ``resolve_persona``; provenance is the ONLY
     additive key on transform ops; source/report ops are untouched). Deterministic.

  3. The intake-built ``team_proposal`` is marked ``source='intake'`` (the bridge), and
     ``POST /{session}/propose`` returns it AS-BUILT — NEVER running ``propose_team`` —
     even when ``proposal_input_hash`` does NOT match the live analysis hash (the reported
     overwrite bug). The CLASSIC (non-intake) propose path is left UNCHANGED (a classic
     team with hash drift still re-runs ``propose_team``).

All deterministic; intake building is pure (no DB), the propose tests run on the PG harness.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from services.runtime.ai._intake_personas import persona_name
# NOTE: import intake_builder (and its transitive _intake_build_parts/_transforms) BEFORE
# touching _intake_build_transforms directly — importing the latter first hits a known
# partial-init cycle (its module-end re-export from _intake_build_parts). Loading the public
# façade first warms the modules in the correct order.
from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai._intake_build_transforms import _OP_KIND_TO_AGENT_TYPE
from services.runtime.ai.intake_mapper import map_intake
from services.runtime.ai.intake_schema import example

TENANT = "fptshop"
NAME = "Đối soát hóa đơn (P2a)"


# ── helpers (mirror test_intake_builder shape) ─────────────────────────────────────


def _steps_by_id(definition: dict) -> dict[str, dict]:
    return {s["id"]: s for s in definition["steps"]}


def _spec_of(step: dict) -> dict:
    return (step.get("config") or {}).get("agent_spec") or {}


def _stable(definition: dict) -> str:
    return json.dumps(definition, sort_keys=True, ensure_ascii=False)


def _verb_of(agent_id: str) -> str:
    """The transform verb embedded in a built agent id ``transform_{i}_{verb}``."""
    return agent_id.split("_", 2)[2]


def _build_example():
    intake = example()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)
    assert res["ok"] is True, res.get("issues")
    return intake, mapped, res


# ── 1. Op-level provenance on every transform op (Q4) ──────────────────────────────


class TestBuildFromMappedProvenance:
    def test_each_transform_op_carries_provenance_matching_chain_position(self):
        # The example chain: join@0, group@1, derive@2, filter@3 — each built op's
        # provenance.intake_idx == its position in intake.transforms[] (== chain position),
        # entry_mode='intake'. This is the lineage back-pointer to the Phân tích op.
        _, _, res = _build_example()
        steps = _steps_by_id(res["definition"])
        expected_idx = {
            "transform_0_join": 0,
            "transform_1_group": 1,
            "transform_2_derive": 2,
            "transform_3_filter": 3,
        }
        for sid, idx in expected_idx.items():
            op = _spec_of(steps[sid])["operations"][0]
            assert op["provenance"] == {"intake_idx": idx, "entry_mode": "intake"}, (
                f"{sid} provenance wrong: {op.get('provenance')}"
            )

    def test_provenance_intake_idx_tracks_original_transform_index_with_gaps(self):
        # When a non-dict transform sits between real ones, intake_idx must remain the
        # ORIGINAL index in transforms[] (the chain skips the bad item but preserves index),
        # so the lineage still points at the right Phân tích op. Uses a LINEAR chain (no
        # internal "Tn" step-refs) so the splice doesn't break cross-references.
        from services.runtime.ai.intake_schema import make_empty

        intake = make_empty()
        intake["goal"] = "Một nguồn, hai bước tuyến tính"
        intake["sources"] = [
            {"name": "File A", "kind": "file", "auth": "none", "role": "input",
             "match": "*.xlsx", "description": "Dữ liệu A."},
        ]
        intake["transforms"] = [
            {"op": "derive", "params": {"field": "X", "expr": "A + B"}, "description": "Tính X."},
            "not-a-dict",  # a junk transform between the two real ops → index gap
            {"op": "filter", "params": {"column": "X", "predicate": "!= 0"}, "description": "Lọc X."},
        ]
        intake["output"] = [{"name": "R", "format": "xlsx", "description": "r"}]
        mapped = map_intake(intake, tenant_id=TENANT).as_dict()
        res = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)
        assert res["ok"] is True, res.get("issues")
        steps = _steps_by_id(res["definition"])
        # derive is still index 0; the filter is now index 2 (index 1 = the junk item).
        assert _spec_of(steps["transform_0_derive"])["operations"][0]["provenance"]["intake_idx"] == 0
        assert _spec_of(steps["transform_2_filter"])["operations"][0]["provenance"]["intake_idx"] == 2
        # entry_mode is stamped on both.
        assert _spec_of(steps["transform_0_derive"])["operations"][0]["provenance"]["entry_mode"] == "intake"
        assert _spec_of(steps["transform_2_filter"])["operations"][0]["provenance"]["entry_mode"] == "intake"

    def test_provenance_is_the_only_additive_key_on_transform_ops(self):
        # "Otherwise unchanged": provenance is the SOLE new key on a transform op — the
        # structural keys a transform op carried before P2a are intact (id/kind/params/
        # input_ref), proving the op body itself was not altered.
        _, _, res = _build_example()
        steps = _steps_by_id(res["definition"])
        for sid in ("transform_0_join", "transform_1_group", "transform_2_derive", "transform_3_filter"):
            op = _spec_of(steps[sid])["operations"][0]
            assert "provenance" in op
            assert set(op) - {"provenance"} == {"id", "kind", "params", "input_ref"}, (
                f"{sid} op gained/lost a non-provenance key: {set(op)}"
            )

    def test_transform_ops_otherwise_unchanged_known_golden_values(self):
        # Spot-check that the op KIND + PARAMS are byte-identical to the pre-P2a golden
        # (same assertions as test_intake_builder) — provenance did not perturb the op body.
        _, _, res = _build_example()
        steps = _steps_by_id(res["definition"])
        join = _spec_of(steps["transform_0_join"])["operations"][0]
        assert join["kind"] == "merge"
        assert join["params"]["join_key"] == ["Số HĐ", "Ký hiệu"]
        assert join["params"]["join_how"] == "outer"
        assert join["input_ref"] == ["cong_bi_data", "file_cqt_data"]
        filt = _spec_of(steps["transform_3_filter"])["operations"][0]
        assert filt["kind"] == "transform"
        assert filt["params"]["rules"] == [
            {"type": "keep_rows", "conditions": [{"column": "CL", "op": "!=", "value": "0"}], "match": "all"}
        ]

    def test_transform_agents_are_personal_named_role_via_archetype(self):
        # teams-wizard-coherence P6a: the display name is now a deterministic PERSONAL name
        # (assign_team_display_names — the ONE naming SoT), NOT the role persona, NOT the op
        # slug. The ROLE survives on the unchanged ``archetype`` (the FE Tổ bridge). Names are
        # stable per agent_id (the example chain join@0/group@1/derive@2/filter@3).
        _, _, res = _build_example()
        steps = _steps_by_id(res["definition"])
        expected_names = {
            "transform_0_join": "An Phong",
            "transform_1_group": "An Yến",
            "transform_2_derive": "An Giang",
            "transform_3_filter": "An Tuấn",
        }
        for sid, want in expected_names.items():
            spec = _spec_of(steps[sid])
            assert spec["name"] == want, f"{sid} name {spec['name']!r} != {want!r}"
            assert spec["archetype"] == "transform"  # role/Tổ unchanged (the bridge)
            # NOT the old role title for its verb (the name moved off resolve_persona).
            verb = _verb_of(sid)
            role_title = persona_name(
                _OP_KIND_TO_AGENT_TYPE.get(spec["operations"][0]["kind"], "transform"), op_kind=verb
            )
            assert spec["name"] != role_title, f"{sid} still role-named {spec['name']!r}"

    def test_source_and_report_ops_carry_no_provenance(self):
        # P2a stamps provenance on TRANSFORM ops only (the key field links a transform op
        # back to its Phân tích op). Source/report agents are untouched — additive scope.
        _, _, res = _build_example()
        steps = _steps_by_id(res["definition"])
        for sid in ("cong_bi", "file_cqt", "report_output"):
            for op in _spec_of(steps[sid]).get("operations", []):
                assert "provenance" not in op, f"{sid} op unexpectedly gained provenance"

    def test_build_with_provenance_is_deterministic(self):
        # Provenance is derived from a deterministic chain index → byte-identical builds.
        a = build_from_mapped(example(), map_intake(example(), tenant_id=TENANT).as_dict(),
                              tenant_id=TENANT, name=NAME)
        b = build_from_mapped(example(), map_intake(example(), tenant_id=TENANT).as_dict(),
                              tenant_id=TENANT, name=NAME)
        assert a["ok"] and b["ok"]
        assert _stable(a["definition"]) == _stable(b["definition"])

    def test_build_does_not_mutate_inputs_with_provenance(self):
        # Stamping provenance on the OUTPUT op must not leak back into the input intake.
        import copy

        intake = example()
        mapped = map_intake(intake, tenant_id=TENANT).as_dict()
        intake_before = copy.deepcopy(intake)
        mapped_before = copy.deepcopy(mapped)
        build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)
        assert intake == intake_before
        assert mapped == mapped_before
        # The source transform dicts never gained a 'provenance' key.
        assert all("provenance" not in t for t in intake["transforms"])


# ── 3. /propose convergence guard (PG harness) ─────────────────────────────────────

_DOCX_PATH = "docs/requirements/af/long-chau/F-TranBTH-AI_Ready_DoiSoatViDienTu.docx"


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


def _upload_requirement(client: TestClient, headers: dict) -> dict:
    full_path = Path(__file__).parent.parent.parent / _DOCX_PATH
    if not full_path.exists():
        pytest.skip(f"Test fixture not found: {full_path}")
    with open(full_path, "rb") as f:
        resp = client.post(
            "/v1/teams/from-requirement",
            files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"description": "Đối soát ví điện tử", "name": "Team đối soát ví"},
            headers=headers,
        )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _seed_intake_team(store, session_id: str, *, stale_hash: str) -> set[str]:
    """Bridge a REAL intake-built definition onto the session as an intake-sourced team
    with a deliberately-mismatched proposal_input_hash. Returns the intake agent ids."""
    from services.api._intake_activate_bridge import session_blobs_from_definition

    intake = example()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Đối soát intake")
    assert res["ok"] is True, res.get("issues")
    blobs = session_blobs_from_definition(res["definition"], analysis_hash=stale_hash)
    assert blobs["team_proposal"]["source"] == "intake"
    store.update(session_id, **blobs)
    return {a["id"] for a in blobs["team_proposal"]["agents"]}


class TestProposeConvergenceGuard:
    def test_propose_returns_intake_team_without_proposing_on_hash_drift(self, client, auth_headers):
        # The reported overwrite bug: an intake-built team + a stale proposal_input_hash.
        # /propose must return the INTAKE team AS-BUILT and NEVER invoke propose_team.
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        from services.api._teams_session import get_store
        from services.api.routes_teams import _analysis_input_hash
        store = get_store()

        intake_agent_ids = _seed_intake_team(store, session_id, stale_hash="stale-hash-never-matches")

        # Sanity: the stored hash genuinely does NOT match the live analysis hash (drift).
        sess = store.get(session_id)
        assert sess["proposal_input_hash"] != _analysis_input_hash(sess.get("analysis"))

        import services.runtime.ai.team_composer as composer
        with patch.object(composer, "propose_team") as spy:
            resp = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)

        assert resp.status_code == 200, resp.text
        # The op-derived intake team is AUTHORITATIVE — the LLM composer never ran.
        assert spy.call_count == 0, "propose_team must NOT run for an intake-built team (hash drift)"
        data = resp.json()["data"]
        returned_ids = {a["id"] for a in data["agents"]}
        assert returned_ids == intake_agent_ids, "propose must return the intake-built team unchanged"
        # Each returned card still carries its deterministically-built agent_spec.
        assert data["agents"] and all(a.get("agent_spec") for a in data["agents"])

    def test_propose_intake_guard_does_not_regenerate_specs(self, client, auth_headers):
        # The guard reuses the ensure-and-attach path WITHOUT re-running the LLM spec
        # generator (the intake specs already exist) — generate_agent_specs is never called.
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        from services.api._teams_session import get_store
        store = get_store()
        _seed_intake_team(store, session_id, stale_hash="stale-hash-never-matches")

        import services.runtime.ai.spec_generator as specgen
        import services.runtime.ai.team_composer as composer
        with patch.object(composer, "propose_team") as compose_spy, \
                patch.object(specgen, "generate_agent_specs") as spec_spy:
            resp = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)

        assert resp.status_code == 200, resp.text
        assert compose_spy.call_count == 0
        assert spec_spy.call_count == 0, "intake specs already exist — must not regenerate via LLM"

    def test_classic_team_with_hash_drift_still_recomposes(self, client, auth_headers):
        # CONTROL: a CLASSIC (non-intake) team with a stale hash must STILL fall through to
        # the UNIFIED composer — NOT be short-circuited. teams-wizard-coherence P2b retired
        # propose_team for /propose; the classic lane now composes op-first via
        # ``team_compose.compose_team_from_analysis`` (the ONE composer). The intake guard
        # widens ONLY the intake-source case; a classic team is never frozen on hash drift.
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        from services.api._teams_session import get_store
        store = get_store()

        import services.runtime.ai.team_compose as composer
        real_compose = composer.compose_team_from_analysis
        with patch.object(composer, "compose_team_from_analysis", side_effect=real_compose) as spy:
            r1 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
            assert r1.status_code == 200, r1.text

            # The freshly composed classic team carries NO intake source flag.
            sess = store.get(session_id)
            assert (sess.get("team_proposal") or {}).get("source") != "intake"

            # Force hash drift → the classic team must re-compose (not short-circuit).
            store.update(session_id, proposal_input_hash="stale-classic-hash-never-matches")
            r2 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
            assert r2.status_code == 200, r2.text

        assert spy.call_count == 2, "classic team with hash drift must re-run the unified composer (path unchanged)"
