"""Dạy việc proposes "work on my machine" steps (spec tax-reconciliation-onboarding
R-3 / T-3) — through the ONE classic composer, grounded by the analysis schema and
repaired/rejected by deterministic validation.

Red when reverted:
* ``_source_adapter`` device branch → the device sources compose as server portals
  (``browser_recording``) and ``test_example_*`` fails;
* ``_device_source.order_for_fan_in`` → the reconcile compares one grouped step against
  a merge that swallows the other source;
* ``validator._recording_fetch_errors`` → the invalid device op tests pass validation;
* ``operation_synthesizer._repair_recording_params`` → the repair tests fail.
"""
from __future__ import annotations

from services.runtime.ai._device_source import fixed_params_of, order_for_fan_in
from services.runtime.ai.device_step import device_fetch_ops
from services.runtime.ai.operation_synthesizer import _normalize_fetch_ops
from services.runtime.ai.portal_detector import detect_required_portals
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.specs.validator import validate_skill_spec

_PORTAL = "https://portal.example.test/login"


def _example_analysis() -> dict:
    """Generic fixture: three downloads from one portal (one fixed code each), one
    download from a second system, merge the three, reconcile against the fourth."""
    portal = [
        {"name": f"File cổng A — mã {code}", "type": "file", "role": "input",
         "access_method": "device_recording", "recording_group": "cong_a",
         "fixed_params": {"account_code": code}, "target_url": _PORTAL,
         "description": f"Mở cổng A, đăng nhập, tải file cho mã {code}"}
        for code in ("0101", "0202", "0303")
    ]
    second = {"name": "Báo cáo hệ thống B", "type": "file", "role": "input",
              "access_method": "device_recording",
              "description": "Mở hệ thống B trên máy, tải báo cáo chi tiết"}
    return {
        "summary": "Gộp 3 file cổng A rồi đối soát với báo cáo hệ thống B",
        "data_sources": [*portal, second],
        "business_rules": [],
        "human_gates": [],
        "detailed_operations": [
            {"kind": "merge", "description": "Gộp 3 file cổng A"},
            {"kind": "reconcile", "description": "Đối soát với báo cáo hệ thống B"},
        ],
    }


def _ops(spec: dict) -> list[str]:
    return [op["kind"] for op in spec.get("operations") or []]


def test_example_yields_four_device_steps_a_merge_and_a_reconcile():
    result = compose_team_from_analysis(_example_analysis(), name="Quy trình mẫu")
    assert result["ok"], result
    specs = result["data"]["skill_specs"]
    device = [s for s in specs if device_fetch_ops(s)]
    assert len(device) == 4
    params = [device_fetch_ops(s)[0]["params"] for s in device]
    assert all(p["access_method"] == "device_recording" for p in params)
    assert all(p["recording_id"].startswith("rec_pending_") for p in params)
    assert sorted(p.get("dynamic_params", {}).get("account_code", "") for p in params) == [
        "", "0101", "0202", "0303"]
    kinds = [_ops(s)[0] for s in specs if not device_fetch_ops(s)]
    assert kinds.count("merge") == 1 and kinds.count("reconcile") == 1
    # Every spec is valid and the definition compiles one machine step per device skill.
    assert all(validate_skill_spec(s).ok for s in specs)
    definition = build_workflow_definition(
        result["data"]["current_graph"], specs, workflow_id="wf", name="wf")
    machine = [st for st in definition["steps"] if st.get("activity") == "edge_dispatch"]
    assert len(machine) == 4


def test_reconcile_compares_the_ungrouped_source_with_the_merged_group():
    result = compose_team_from_analysis(_example_analysis(), name="Quy trình mẫu")
    specs = {s["skill_id"]: s for s in result["data"]["skill_specs"]}
    reconcile = next(s for s in specs.values() if _ops(s)[:1] == ["reconcile"])
    merge = next(s for s in specs.values() if _ops(s)[:1] == ["merge"])
    params = reconcile["operations"][0]["params"]
    assert params["left_ref"].startswith("bao_cao_he_thong_b")
    assert params["right_ref"] == merge["outputs"][0]["name"]
    merged = merge["operations"][0]["input_ref"]
    assert len(merged) == 3 and all(ref.startswith("file_cong_a") for ref in merged)


def test_device_cards_carry_the_step_key_cowork_records_against():
    result = compose_team_from_analysis(_example_analysis(), name="Quy trình mẫu")
    cards = [c for c in result["data"]["skills"]
             if c.get("config_draft", {}).get("access_method") == "device_recording"]
    assert len(cards) == 4
    assert all(c["config_draft"]["step_key"] == c["id"] for c in cards)


def test_device_sources_need_no_server_login_session():
    portals = [{"source_system": "cong_a", "display_name": "cổng A",
                "login_url": _PORTAL}]
    assert detect_required_portals(_example_analysis(), portals) == []


def test_order_is_unchanged_without_a_shared_group():
    sources = [{"name": "x"}, {"name": "y", "recording_group": "g"}]
    assert order_for_fan_in(sources) == sources


def test_fixed_params_are_repaired_to_a_string_map():
    assert fixed_params_of({"code": 101, " k ": " v ", "flag": True, "n": {"a": 1},
                            "": "x", "e": ""}) == {"code": "101", "k": "v"}
    assert fixed_params_of(["not", "a", "map"]) == {}


def _spec(*ops: dict) -> dict:
    return {"skill_id": "s1", "name": "An Lấy", "skill_type": "fetch", "version": 1,
            "inputs": [], "outputs": [{"name": "s1_data", "type": "table"}],
            "operations": list(ops)}


def _device_op(op_id: str, **extra) -> dict:
    return {"id": op_id, "kind": "fetch",
            "params": {"source": "recording", "access_method": "device_recording",
                       "recording_id": "rec_pending_s1", **extra}}


def test_validator_rejects_an_unknown_recording_mode():
    op = {"id": "f", "kind": "fetch", "params": {
        "source": "recording", "access_method": "laptop", "recording_id": "rec_x"}}
    result = validate_skill_spec(_spec(op))
    assert not result.ok
    assert [e.code for e in result.errors] == ["recording_access_method"]


def test_validator_rejects_two_device_ops_in_one_skill():
    result = validate_skill_spec(_spec(_device_op("f1"), _device_op("f2")))
    assert [e.code for e in result.errors] == ["device_fetch_count"]


def test_validator_rejects_non_string_fixed_params():
    assert not validate_skill_spec(_spec(_device_op("f", dynamic_params={"code": 1}))).ok


def test_validator_accepts_one_device_op():
    assert validate_skill_spec(_spec(_device_op("f", dynamic_params={"code": "1"}))).ok


def test_repair_keeps_device_mode_and_fixes_params():
    raw = {"id": "f", "kind": "fetch", "params": {
        "source": "recording", "access_method": "device_recording",
        "dynamic_params": {"code": 7, "bad": [1]}, "action": "download"}}
    (fixed,) = _normalize_fetch_ops([raw], skill_id="s1")
    assert fixed["params"] == {"source": "recording", "access_method": "device_recording",
                               "recording_id": "rec_pending_s1",
                               "dynamic_params": {"code": "7"}}
    assert validate_skill_spec(_spec(fixed)).ok


def test_repair_maps_an_unknown_recording_mode_to_the_server_replay():
    raw = {"id": "f", "kind": "fetch", "params": {
        "source": "recording", "access_method": "laptop", "recording_id": "rec_x"}}
    (fixed,) = _normalize_fetch_ops([raw], skill_id="s1")
    assert fixed["params"]["access_method"] == "browser_recording"
    assert validate_skill_spec(_spec(fixed)).ok


def test_chat_spec_edit_door_refuses_an_invalid_device_op():
    """``edit_skill_operations`` (chat tool) → ``prepare_spec_edit`` → the validator:
    a model-emitted second device op is refused, the stored spec is untouched."""
    from services.api._teams_spec import prepare_spec_edit

    base = _spec(_device_op("f1"))
    sess = {"skill_specs": [base], "team_proposal": {"skills": [{"id": "s1", "skill_spec": base}]}}
    bad = {**base, "operations": [_device_op("f1"), _device_op("f2")]}
    outcome = prepare_spec_edit(sess, "s1", bad)
    assert outcome["status"] == "invalid"
    assert [e["code"] for e in outcome["errors"]] == ["device_fetch_count"]
    good = {**base, "operations": [_device_op("f1", dynamic_params={"code": "9"})]}
    assert prepare_spec_edit(sess, "s1", good)["status"] == "ok"


def test_activation_publishes_the_recordings_the_contract_gate_bound(monkeypatch):
    """RED when ``activate_workflow`` derives recording bindings from the STORED proposal
    snapshot instead of the bound one the route passes: a recording saved after propose
    (Cowork "Ghi trên Cowork") then never reaches the published definition and every
    machine step fails ``recording_missing`` (device_recon lane, 2026-10-20)."""
    import copy
    import json

    from services.runtime.ai import activate_flow
    from services.tests.test_group_key_reconcile import _RecordingStore

    composed = compose_team_from_analysis(_example_analysis(), name="Quy trình mẫu")["data"]
    stored = {"analysis": {}, "skill_specs": composed["skill_specs"],
              "team_proposal": {"skills": copy.deepcopy(composed["skills"])}}
    bound = {"skills": copy.deepcopy(composed["skills"])}
    for card in bound["skills"]:
        if card.get("config_draft", {}).get("access_method") == "device_recording":
            card["config_draft"]["recording_id"] = "rec_e2e_real"

    class _SessStore:
        def get(self, sid):
            return stored

    monkeypatch.setattr("services.api.teams_session_store.get_teams_session_store",
                        lambda: _SessStore())
    monkeypatch.setattr(activate_flow, "_create_temporal_schedule", lambda *a, **k: None)
    store = _RecordingStore()
    result = activate_flow.activate_workflow(
        "s1", composed["current_graph"], "", [], [], "user1", tenant_id="t1",
        workflow_name="wf", schedule_mode="manual", store=store, team_proposal=bound)
    assert result["ok"] is True, result
    insert = next(c for c in store.calls if "INTO workflows" in c[0])
    machine = [s for s in json.loads(insert[1][6])["steps"]
               if s.get("activity") == "edge_dispatch"]
    assert len(machine) == 4
    assert {s["inputs"]["recording_id"] for s in machine} == {"rec_e2e_real"}
