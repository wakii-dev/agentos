"""Verify-cluster and apply-fix tests for the generic intake pipeline."""
from __future__ import annotations

import pytest
import services.runtime.ai.intake_from_columns as columns_engine
from services.tests.test_intake_from_example import (TENANT, _SALES_INTAKE, _SALES_INPUT, _SALES_EXPECTED)


def _ratio_case() -> tuple[list[dict], dict, list[dict]]:
    inputs = [{**_SALES_INPUT[0], "sample_rows": [
        {"MaSP": "A", "SoLuong": 2, "DonGia": 10},
        {"MaSP": "B", "SoLuong": 3, "DonGia": 6},
        {"MaSP": "C", "SoLuong": 4, "DonGia": 8},
    ]}]
    expected = {**_SALES_EXPECTED, "sample_rows": [
        {"MaSP": "A", "SoLuong": 2, "DonGia": 10, "ThanhTien": 10},
        {"MaSP": "B", "SoLuong": 3, "DonGia": 6, "ThanhTien": 9},
        {"MaSP": "C", "SoLuong": 4, "DonGia": 8, "ThanhTien": 16},
    ]}
    confirmed = [
        {"output_col": col,
         "sources": ([{"file": "Bán hàng", "col": col}]
                     if col in inputs[0]["columns"] else
                     [{"file": "Bán hàng", "col": "SoLuong"},
                      {"file": "Bán hàng", "col": "DonGia"}]),
         "description": f"Mô tả đã chốt cho {col}"}
        for col in expected["columns"]
    ]
    return inputs, expected, confirmed


def test_build_contract_projects_verify_clusters(monkeypatch):
    from services.api import _intake_dry_run_exec

    preview_calls = []
    run_preview = _intake_dry_run_exec.run_chained_preview

    def counted_preview(*args, **kwargs):
        preview_calls.append(True)
        return run_preview(*args, **kwargs)

    monkeypatch.setattr(_intake_dry_run_exec, "run_chained_preview", counted_preview)
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    monkeypatch.setattr(columns_engine, "extract_intake", lambda *_a, **_kw: {
        "ok": True, "data": {"intake": _SALES_INTAKE}, "security_events": [],
        "redaction_report": {}})
    inputs, expected, confirmed = _ratio_case()

    result = columns_engine.build_team_from_columns(
        inputs, expected, [], confirmed, tenant_id=TENANT,
    )

    assert result["ok"] is True
    assert len(preview_calls) == 1  # clusters use the same run as the verify verdict
    cluster = result["data"]["verify"]["clusters"][0]
    assert cluster["reason_code"] == "systematic_ratio"
    assert isinstance(cluster["message"], str) and cluster["message"]
    assert "message_key" not in cluster
    assert cluster["suggested_fix"]["requires_user_input"] is True
    assert isinstance(cluster["suggested_fix"]["input_hint"], str)
    assert cluster["suggested_fix"]["params"] == {"field": "ThanhTien", "expr": ""}


def test_apply_fix_uses_persisted_intake_and_reduces_clusters(monkeypatch):
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    inputs, expected, _confirmed = _ratio_case()
    before = columns_engine._build_verify_contract(
        _SALES_INTAKE, inputs, expected, [], tenant_id=TENANT, name="Kết quả",
    )
    cluster_id = before["data"]["verify"]["clusters"][0]["cluster_id"]

    result = columns_engine.apply_fix_on_team(
        inputs, expected, [], _SALES_INTAKE, cluster_id,
        params={"kind": "free", "field": "ThanhTien",
                "expr": "num(SoLuong) * num(DonGia) / 2"},
        tenant_id=TENANT,
    )

    assert result["ok"] is True
    assert result["data"]["verify"]["match_pct"] == 1.0
    assert result["data"]["verify"]["clusters"] == []
    assert result["data"]["intake"]["transforms"][0]["params"]["kind"] == "free"
    assert set(result["data"]) == {
        "intake", "mapped", "columns", "verify", "readiness", "definition",
    }


def test_apply_fix_fails_loud_for_invalid_intake_and_missing_cluster(monkeypatch):
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    inputs, expected, _confirmed = _ratio_case()
    invalid = columns_engine.apply_fix_on_team(
        inputs, expected, [], {**_SALES_INTAKE, "transforms": ["bad"]},
        "systematic_ratio:000", tenant_id=TENANT,
    )
    missing = columns_engine.apply_fix_on_team(
        inputs, expected, [], _SALES_INTAKE, "does-not-exist", tenant_id=TENANT,
    )

    assert invalid["error"] == "INVALID_INTAKE_OUTPUT"
    assert invalid["validation_errors"]
    assert missing["error"] == "CLUSTER_NOT_FOUND"


def test_apply_fix_requires_user_input_and_rejects_empty_expression(monkeypatch):
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    monkeypatch.setattr(columns_engine, "extract_intake", lambda *_a, **_kw: pytest.fail("LLM called"))
    inputs, expected, _ = _ratio_case()
    for params in (None, {}, {"field": "ThanhTien", "expr": " "}):
        result = columns_engine.apply_fix_on_team(
            inputs, expected, [], _SALES_INTAKE, "systematic_ratio:000",
            params=params, tenant_id=TENANT,
        )
        assert result["error"] == "INVALID_FIX_PARAMS"


@pytest.mark.parametrize("rule_key", ["derivations", "rules"])
def test_apply_fix_updates_only_matching_nested_derivation(monkeypatch, rule_key):
    from copy import deepcopy

    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    monkeypatch.setattr(columns_engine, "extract_intake", lambda *_a, **_kw: pytest.fail("LLM called"))
    intake = deepcopy(_SALES_INTAKE)
    intake["transforms"][0]["params"] = {rule_key: [
        {"as": "ThanhTien", "expr": "num(SoLuong) * num(DonGia)"},
        {"as": "AuditValue", "expr": "num(SoLuong) + 1"},
    ]}
    inputs, expected, _ = _ratio_case()
    result = columns_engine.apply_fix_on_team(
        inputs, expected, [], intake, "systematic_ratio:000",
        params={"field": "ThanhTien", "expr": "num(SoLuong) * num(DonGia) / 2"},
        tenant_id=TENANT,
    )
    assert result["ok"] is True
    assert result["data"]["verify"]["match_pct"] == 1.0
    transforms = result["data"]["intake"]["transforms"]
    assert len(transforms) == 1
    assert transforms[0]["params"][rule_key][1] == intake["transforms"][0]["params"][rule_key][1]
    assert intake["transforms"][0]["params"][rule_key][0]["expr"].endswith("num(DonGia)")


def test_apply_fix_rejects_ambiguous_transform_target():
    intake = {**_SALES_INTAKE, "transforms": _SALES_INTAKE["transforms"] * 2}
    cluster = {"suggested_fix": {"op": "derive", "requires_user_input": True}}
    with pytest.raises(ValueError, match="nhiều bước"):
        columns_engine._apply_suggested_fix(
            intake, cluster, {"field": "ThanhTien", "expr": "num(SoLuong)"},
        )


def test_date_failure_blocker_and_verify_only_fix(monkeypatch):
    from copy import deepcopy

    monkeypatch.setattr("services.api.config_flags.intake_from_example_enabled", lambda **_kw: True)
    intake = deepcopy(_SALES_INTAKE)
    intake["transforms"] = [
        {"op": "derive", "params": {"field": "Hour", "expr": "dt_hour(col['When'])"},
         "from_ref": "Bán hàng", "description": "Giờ từ cột ngày."},
        {"op": "derive", "params": {"field": "Next", "expr": "num(Hour) + 1"},
         "description": "Giờ kế tiếp."},
    ]
    intake["output"][0]["columns"] = ["When", "Hour", "Next"]
    inputs = [{"name": "Bán hàng", "kind": "file", "columns": ["When"],
               "sample_rows": [{"When": "31/07/2026 21:35:59"}]}]
    expected = {"name": "Kết quả", "columns": ["When", "Hour", "Next"],
                "sample_rows": [{"When": "31/07/2026 21:35:59", "Hour": 21, "Next": 22}]}
    before = columns_engine._build_verify_contract(
        intake, inputs, expected, [], tenant_id=TENANT, name="Kết quả",
    )
    assert before["ok"] is True
    blockers = before["data"]["verify"]["blockers"]
    assert len(blockers) == 1
    blocker = blockers[0]
    assert blocker["reason_code"] == "date_format_needed"
    assert {"When", "Hour", "Next"} <= set(blocker["affected_columns"])
    options = blocker["suggested_fix"]["options"]
    assert any(item["params"]["format"] == "dd/MM/yyyy HH:mm:ss" for item in options)
    after = columns_engine.apply_fix_on_team(
        inputs, expected, [], intake, blocker["cluster_id"],
        params={"format": "dd/MM/yyyy HH:mm:ss"}, tenant_id=TENANT,
    )
    assert after["ok"] is True
    assert after["data"]["verify"]["blockers"] == []
    assert after["data"]["verify"]["match_pct"] == 1.0


def test_unknown_op_failure_projects_generic_blocker():
    from services.runtime.ai._intake_verify_blockers import project_blockers, raw_blockers

    raw = raw_blockers([{"skill_id": "transform_0_derive", "status": "error",
                         "error": "Lỗi phép tính lạ", "error_meta": {"error_code": "EXEC_ERROR"}}],
                       _SALES_INTAKE)
    blocker = project_blockers(raw, {})[0]
    assert blocker["reason_code"] == "op_error"
    assert blocker["suggested_fix"]["op"] == ""
    legacy = {**_SALES_INTAKE, "output": [{**_SALES_INTAKE["output"][0], "format": "pages"}]}
    delivery = columns_engine._output_format_blockers(legacy)[0]
    assert any(option["params"]["format"] == "xlsx" for option in delivery["suggested_fix"]["options"])
    assert columns_engine._apply_suggested_fix(legacy, delivery, {"format": "csv"})["output"][0]["format"] == "csv"


def test_output_config_rejects_unsafe_filename(monkeypatch):
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    monkeypatch.setattr(columns_engine, "extract_intake", lambda *_a, **_kw: {
        "ok": True, "data": {"intake": _SALES_INTAKE}, "security_events": [],
        "redaction_report": {}})
    _inputs, expected, confirmed = _ratio_case()

    result = columns_engine.build_team_from_columns(
        _SALES_INPUT, expected, [], confirmed, tenant_id=TENANT,
        output_config={"format": "xlsx", "filename": "../report.xlsx"},
    )

    assert result["ok"] is False
    assert result["error"] == "INVALID_INTAKE_OUTPUT"
    assert "filename" in result["validation_errors"][0]


def test_unsupported_report_format_returns_chooser_and_apply_fix_reruns_verify(monkeypatch):
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    legacy = {**_SALES_INTAKE, "output": [{**_SALES_INTAKE["output"][0],
              "format": "pages", "filename": "legacy.pages"}]}

    before = columns_engine._build_verify_contract(
        legacy, _SALES_INPUT, _SALES_EXPECTED, [], tenant_id=TENANT, name="Kết quả",
    )

    assert before["ok"] is True
    blocker = before["data"]["verify"]["blockers"][-1]
    assert blocker["reason_code"] == "report_format_needed"
    assert blocker["suggested_fix"]["op"] == "set_report_format"
    assert blocker["suggested_fix"]["params"]["filename"] == "legacy.pages"
    assert {item["params"]["format"] for item in blocker["suggested_fix"]["options"]} == {
        "xlsx", "csv", "pdf", "docx", "md", "txt",
    }

    after = columns_engine.apply_fix_on_team(
        _SALES_INPUT, _SALES_EXPECTED, [], legacy, blocker["cluster_id"],
        params={"format": "Excel"}, tenant_id=TENANT,
    )

    assert after["ok"] is True
    assert after["data"]["intake"]["output"][0]["format"] == "xlsx"
    assert after["data"]["intake"]["output"][0]["filename"] == "legacy.xlsx"
    assert after["data"]["verify"]["blockers"] == []
    assert after["data"]["verify"]["match_pct"] == 1.0


def test_persist_built_team_retains_effective_output_config(monkeypatch):
    from services.api import _v2_setup_persist as persistence

    class Store:
        saved: dict = {}

        def update(self, _session_id, **values):
            self.saved = values

    monkeypatch.setattr(persistence, "session_blobs_from_definition", lambda *_a, **_kw: {})
    store = Store()
    result = {"ok": True, "data": {
        "intake": {**_SALES_INTAKE, "output": [{**_SALES_INTAKE["output"][0],
                   "format": "docx", "filename": "review.docx"}]},
        "mapped": {}, "columns": [], "readiness": {}, "verify": {}, "definition": {"steps": []},
    }}

    persistence.persist_built_team(
        result, session_id="session-1", sess={}, store=store, confirmed_columns=[],
    )

    assert store.saved["v2_setup"]["output_config"] == {
        "format": "docx", "filename": "review.docx",
    }


def test_persist_built_team_drops_stale_full_validation(monkeypatch):
    """A rebuild produces a NEW definition → a prior full-data validation (computed on the
    OLD cách tính) must not survive into the persisted state (stale-result guard, §k)."""
    from services.api import _v2_setup_persist as persistence

    class Store:
        saved: dict = {}

        def update(self, _session_id, **values):
            self.saved = values

    monkeypatch.setattr(persistence, "session_blobs_from_definition", lambda *_a, **_kw: {})
    store = Store()
    prior_sess = {"v2_setup": {"full_validation": {"status": "failed", "summary": {"mismatched_rows": 94}}}}
    result = {"ok": True, "data": {
        "intake": _SALES_INTAKE, "mapped": {}, "columns": [], "readiness": {},
        "verify": {}, "definition": {"steps": []},
    }}

    persistence.persist_built_team(
        result, session_id="session-1", sess=prior_sess, store=store, confirmed_columns=[],
    )

    assert "full_validation" not in store.saved["v2_setup"]


def test_invalidate_stale_full_validation_is_idempotent():
    from services.api._v2_setup_persist import invalidate_stale_full_validation

    state = {"built": {"x": 1}, "full_validation": {"status": "passed"}}
    invalidate_stale_full_validation(state)
    assert "full_validation" not in state
    assert state["built"] == {"x": 1}  # only the stale key is dropped
    invalidate_stale_full_validation(state)  # safe when already absent
