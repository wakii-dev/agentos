"""Generic intake coverage for period-retention write/read composition."""
from __future__ import annotations

from services.api._intake_activate_bridge import session_blobs_from_definition
from services.api._intake_dry_run_exec import _seed_retention_preview
from services.api._teams_contract import _build_definition_for_validation
from services.api.teams_draft_mutations import assert_membership_coherent
from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake
from services.runtime.ai.intake_schema import validate_intake
from services.runtime.ai.rule_coverage import evaluate_rule_coverage
from services.runtime.ai.spec_workflow import build_workflow_definition, find_unspecified_nodes


def _intake(mode: str = "write_then_read") -> dict:
    return {
        "goal": "Giữ dữ liệu hàng ngày và xuất báo cáo từ đầu tuần đến nay",
        "sources": [{
            "name": "Cổng báo cáo", "kind": "portal", "auth": "login",
            "role": "input", "description": "Tải dữ liệu hàng ngày từ https://report.frt.vn/report/ict/serviceRequestReport",
        }],
        "sessions": [{"portal": "Cổng báo cáo", "login_kind": "login"}],
        "transforms": [{
            "op": "filter", "description": "Chỉ giữ đơn từ shop",
            "params": {"mode": "keep", "match": "all", "conditions": [{
                "column": "Đơn hàng từ shop", "op": "==", "value": "Có",
            }]},
        }],
        "retentions": [{
            "name": "Yêu cầu dịch vụ", "mode": mode, "source_ref": "Cổng báo cáo",
            "period": "wtd", "natural_key": ["Mã yêu cầu"],
            "business_date_field": "Ngày yêu cầu", "date_format": "dd/MM/yyyy",
            "coverage_mode": "previous_day",
        }],
        "output": [{
            "name": "Kết quả Excel", "format": "xlsx",
            "description": "File kết quả từ đầu tuần đến hiện tại",
        }],
        "schedule": {"mode": "cron", "cron": "0 9 * * *"},
    }


def test_retention_intake_maps_both_activity_skill_types():
    intake = _intake()
    assert validate_intake(intake) == []
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    mappings = {item["element_ref"]: item["primitive"] for item in mapped["mapped"]}
    assert mappings["retentions[0].write"] == "dataset_sink"
    assert mappings["retentions[0].read"] == "dataset_source"
    assert mappings["output[0]"] == "report"
    assert mapped["readiness"]["ok"] is True


def test_builder_wires_fetch_sink_source_filter_wtd_report():
    intake = _intake()
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    result = build_from_mapped(
        intake, mapped, tenant_id="fptshop", name="Retention",
        source_columns={"Cổng báo cáo": ["Mã yêu cầu", "Ngày yêu cầu", "Giá trị"]},
    )
    assert result["ok"] is True
    steps = result["definition"]["steps"]
    by_id = {step["id"]: step for step in steps}
    assert by_id["dataset_sink_0"]["activity"] == "dataset_store"
    assert by_id["dataset_sink_0"]["config"]["portal_url"] == "https://report.frt.vn/report/ict/serviceRequestReport"
    assert by_id["dataset_sink_0"]["config"]["schema_columns"] == [
        "Mã yêu cầu", "Ngày yêu cầu", "Giá trị",
    ]
    assert by_id["dataset_sink_0"]["config"]["coverage_mode"] == "previous_day"
    fetch = next(step for step in steps if step.get("config", {}).get("skill_spec", {}).get("skill_type") == "fetch")
    assert by_id["dataset_sink_0"]["depends_on"] == [fetch["id"]]
    assert by_id["dataset_source_0"]["activity"] == "dataset_read"
    assert by_id["dataset_source_0"]["depends_on"] == ["dataset_sink_0"]
    assert by_id["dataset_source_0"]["config"]["period"] == "wtd"
    assert by_id["transform_0_filter"]["depends_on"] == ["dataset_source_0"]
    assert by_id["report_output"]["depends_on"] == ["transform_0_filter"]


def test_retention_activity_provenance_covers_legacy_append_then_fetch_rule():
    intake = _intake()
    analysis = {
        "business_rules": [{"id": "BR-STORE", "condition": "after fetch", "action": "retain"}],
        "detailed_operations": [{
            "kind": "merge", "source_br": ["BR-STORE"],
            "params_sketch": {"mode": "append_then_fetch", "scope": "week_to_date"},
        }],
    }
    result = build_from_mapped(
        intake, map_intake(intake, tenant_id="fptshop").as_dict(),
        tenant_id="fptshop", name="Retention", analysis=analysis,
    )
    assert result["ok"] is True
    definition = result["definition"]
    by_id = {step["id"]: step for step in definition["steps"]}
    expected = {"source_br": ["BR-STORE"]}
    assert by_id["dataset_sink_0"]["provenance"] == expected
    assert by_id["dataset_source_0"]["provenance"] == expected
    specs = [
        step["config"]["skill_spec"] for step in definition["steps"]
        if (step.get("config") or {}).get("skill_spec")
    ]
    coverage = evaluate_rule_coverage(analysis, specs, definition)
    assert coverage["status"] == "covered"
    assert coverage["covered"] == ["BR-STORE"]


def test_write_then_read_provenance_covers_legacy_merge_append_rules():
    intake = _intake()
    analysis = {
        "business_rules": [
            {"id": "RULE-WRITE", "condition": "after fetch", "action": "retain"},
            {"id": "RULE-READ", "condition": "after retain", "action": "read period"},
        ],
        "detailed_operations": [{
            "kind": "merge", "source_br": ["RULE-WRITE", "RULE-READ"],
            "params_sketch": {"mode": "append", "scope": "week_to_date"},
        }],
    }
    result = build_from_mapped(
        intake, map_intake(intake, tenant_id="fptshop").as_dict(),
        tenant_id="fptshop", name="Retention", analysis=analysis,
    )
    assert result["ok"] is True
    definition = result["definition"]
    by_id = {step["id"]: step for step in definition["steps"]}
    expected = {"source_br": ["RULE-WRITE", "RULE-READ"]}
    assert by_id["dataset_sink_0"]["provenance"] == expected
    assert by_id["dataset_source_0"]["provenance"] == expected
    specs = [
        step["config"]["skill_spec"] for step in definition["steps"]
        if (step.get("config") or {}).get("skill_spec")
    ]
    coverage = evaluate_rule_coverage(analysis, specs, definition)
    assert coverage["status"] == "covered"
    assert coverage["covered"] == ["RULE-READ", "RULE-WRITE"]


def test_unrelated_merge_rule_is_not_claimed_by_retention_activity():
    intake = _intake()
    analysis = {
        "business_rules": [{"id": "BR-MERGE", "condition": "two inputs", "action": "join"}],
        "detailed_operations": [{
            "kind": "merge", "source_br": ["BR-MERGE"],
            "params_sketch": {"mode": "concat", "expected_parts": 2},
        }],
    }
    result = build_from_mapped(
        intake, map_intake(intake, tenant_id="fptshop").as_dict(),
        tenant_id="fptshop", name="Retention", analysis=analysis,
    )
    assert result["ok"] is True
    activities = [step for step in result["definition"]["steps"] if step["type"] == "activity"]
    assert all("provenance" not in step for step in activities)


def test_activity_only_definition_participates_in_rule_coverage():
    analysis = {
        "business_rules": [{"id": "BR-STORE"}],
        "detailed_operations": [{"source_br": ["BR-STORE"]}],
    }
    definition = {"steps": [{
        "id": "store", "type": "activity",
        "provenance": {"source_br": ["BR-STORE"]},
    }]}
    coverage = evaluate_rule_coverage(analysis, [], definition)
    assert coverage == {
        "status": "covered", "covered": ["BR-STORE"],
        "uncovered": [], "ambiguous": [],
    }


def test_activity_only_graph_rebuilds_for_current_draft_coverage():
    graph = {"nodes": [{
        "id": "read", "type": "dataset_source", "data": {
            "stepType": "dataset_source", "activity_backed": True,
            "config": {"dataset_ref": {"mode": "catalog", "dataset_id": "d1"}, "period": "today"},
            "provenance": {"source_br": ["BR-READ"]},
        },
    }], "edges": []}
    definition, issues = _build_definition_for_validation({
        "session_id": "s1", "name": "Read", "current_graph": graph, "skill_specs": [],
    }, "tenant")
    assert issues == []
    assert definition is not None
    assert definition["steps"][0]["provenance"] == {"source_br": ["BR-READ"]}


def test_dry_run_retention_boundary_passes_sample_without_storage():
    definition = build_from_mapped(
        _intake(), map_intake(_intake(), tenant_id="fptshop").as_dict(),
        tenant_id="fptshop", name="Retention",
    )["definition"]
    fetch = next(step for step in definition["steps"]
                 if step.get("config", {}).get("skill_spec", {}).get("skill_type") == "fetch")
    output_name = fetch["config"]["skill_spec"]["outputs"][0]["name"]
    sample = object()
    blackboard = {output_name: sample}
    assert _seed_retention_preview(definition, blackboard) is True
    assert blackboard["frame"] is sample


def test_legacy_single_source_transform_ref_is_rebased_after_retention_read():
    intake = _intake()
    intake["retentions"][0]["source_ref"] = "T1"
    intake["transforms"][0]["from_ref"] = "Cổng báo cáo"
    result = build_from_mapped(
        intake, map_intake(intake, tenant_id="fptshop").as_dict(),
        tenant_id="fptshop", name="Retention",
    )
    assert result["ok"] is True
    by_id = {step["id"]: step for step in result["definition"]["steps"]}
    assert by_id["transform_0_filter"]["depends_on"] == ["dataset_source_0"]


def test_unknown_legacy_step_ref_is_not_silently_rebased():
    intake = _intake()
    intake["retentions"][0]["source_ref"] = "T99"
    result = build_from_mapped(
        intake, map_intake(intake, tenant_id="fptshop").as_dict(),
        tenant_id="fptshop", name="Retention",
    )
    assert result["ok"] is False
    assert any("T99" in issue and "không tồn tại" in issue for issue in result["issues"])


def test_legacy_step_ref_does_not_guess_between_multiple_sources():
    intake = _intake()
    intake["sources"].append({
        "name": "Cổng báo cáo phụ", "kind": "portal", "auth": "login",
        "role": "input", "description": "Tải dữ liệu bổ sung",
    })
    intake["retentions"][0]["source_ref"] = "T1"
    result = build_from_mapped(
        intake, map_intake(intake, tenant_id="fptshop").as_dict(),
        tenant_id="fptshop", name="Retention",
    )
    assert result["ok"] is False
    assert any("T1" in issue and "không tồn tại" in issue for issue in result["issues"])


def test_activation_bridge_preserves_activity_cards_and_nodes_in_topological_order():
    intake = _intake()
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    analysis = {
        "business_rules": [{"id": "BR-STORE", "condition": "after fetch", "action": "retain"}],
        "detailed_operations": [{
            "kind": "merge", "source_br": ["BR-STORE"],
            "params_sketch": {"mode": "append_then_fetch"},
        }],
    }
    definition = build_from_mapped(
        intake, mapped, tenant_id="fptshop", name="Retention", analysis=analysis,
    )["definition"]
    blobs = session_blobs_from_definition(definition, analysis_hash=None)
    skills = blobs["team_proposal"]["skills"]
    ids = [skill["id"] for skill in skills]
    assert ids.index("dataset_sink_0") < ids.index("dataset_source_0") < ids.index("report_output")
    activity_skills = {skill["id"]: skill for skill in skills if skill.get("activity_backed")}
    assert activity_skills["dataset_sink_0"]["skill_type"] == "dataset_sink"
    assert activity_skills["dataset_source_0"]["skill_type"] == "dataset_source"
    nodes = {node["id"]: node for node in blobs["current_graph"]["nodes"]}
    assert nodes["dataset_sink_0"]["data"]["_activity"] == "dataset_store"
    assert nodes["dataset_source_0"]["data"]["config"]["period"] == "wtd"
    assert nodes["dataset_sink_0"]["data"]["provenance"] == {"source_br": ["BR-STORE"]}
    assert nodes["dataset_source_0"]["data"]["provenance"] == {"source_br": ["BR-STORE"]}
    assert nodes["dataset_sink_0"]["data"].get("needs_spec") is not True
    rebuilt = build_workflow_definition(
        blobs["current_graph"], blobs["skill_specs"],
        workflow_id="wf-retention-rebuilt", name="Retention rebuilt",
    )
    rebuilt_by_id = {step["id"]: step for step in rebuilt["steps"]}
    assert rebuilt_by_id["dataset_sink_0"]["provenance"] == {"source_br": ["BR-STORE"]}
    assert rebuilt_by_id["dataset_source_0"]["provenance"] == {"source_br": ["BR-STORE"]}
    assert_membership_coherent(
        blobs["current_graph"], blobs["skill_specs"], blobs["team_proposal"],
    )
    assert find_unspecified_nodes(blobs["current_graph"], blobs["skill_specs"]) == []


def test_write_only_does_not_invent_dataset_read():
    intake = _intake("write")
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    result = build_from_mapped(intake, mapped, tenant_id="fptshop", name="Write only")
    activities = [step.get("activity") for step in result["definition"]["steps"]]
    assert "dataset_store" in activities
    assert "dataset_read" not in activities


def test_retention_without_dataset_identity_is_not_ready_or_buildable():
    intake = _intake()
    retention = intake["retentions"][0]
    retention.pop("natural_key")
    retention.pop("business_date_field")
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    assert mapped["readiness"]["ok"] is False
    result = build_from_mapped(intake, mapped, tenant_id="fptshop", name="Incomplete")
    assert result["ok"] is False
    assert any("khóa định danh" in issue for issue in mapped["readiness"]["issues"])


def test_retention_date_column_without_format_is_not_ready_or_buildable():
    intake = _intake()
    intake["retentions"][0].pop("date_format")
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    assert mapped["readiness"]["ok"] is False
    result = build_from_mapped(intake, mapped, tenant_id="fptshop", name="Incomplete")
    assert result["ok"] is False
    assert any("kiểu dữ liệu ngày" in issue for issue in mapped["readiness"]["issues"])


def test_output_role_source_and_output_deliverable_map_to_one_report():
    intake = _intake()
    intake["sources"].append({
        "name": "Kết quả Excel", "kind": "file", "role": "output", "auth": "none",
    })
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()["mapped"]
    reports = [item for item in mapped if item["primitive"] == "report"]
    assert len(reports) == 1
    primitives = [item["primitive"] for item in mapped]
    assert primitives.index("dataset_source") < primitives.index("report")
