"""Sample trial ("Chạy mẫu") fills a template report from the uploaded sample workbook.

Regression: a report deliverable with ``template.input`` always failed the /trial lane with
"không tìm thấy workbook mẫu của input …" because only the intake dry-run threaded the
sample workbook bytes (``template_files``) into the interpreter; the trial runner did not.
"""
from __future__ import annotations

import pandas as pd
import pytest

from services.runtime.ai.trial_runner import run_real_trial
from services.tests._excel_multisheet_fixtures import overtime_workbook


@pytest.fixture(autouse=True)
def _mock_env(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")


_ROWS = pd.DataFrame({
    "Mã nhân viên": ["NV001", "NV002"],
    "Họ và tên": ["Nguyễn Văn An", "Trần Thị Bình"],
    "Ngày": ["05/08/2026", "06/08/2026"],
    "Số giờ tăng ca": [2.0, 3.5],
})


def _team():
    spec = {
        "skill_id": "report_output", "name": "An Long", "skill_type": "report",
        "mission": "Biểu mẫu", "version": 1,
        "inputs": [{"name": "valid_rows", "type": "table", "source": "skill"}],
        "outputs": [{"name": "report_file", "type": "table"}],
        "operations": [{
            "id": "report_file", "kind": "report", "input_ref": "valid_rows",
            "params": {"language": "vi", "deliverables": [{
                "format": "xlsx", "channel": "download", "filename": "bieu_mau.xlsx",
                "template": {"input": "tang_ca_thang_upload", "sheet": "Biểu mẫu"},
            }]},
        }],
        "acceptance_criteria": [],
    }
    team = {"skills": [{"id": "report_output", "name": "An Long", "skill_type": "report",
                        "skill_spec": spec}]}
    graph = {"nodes": [{"id": "report_output", "type": "report"}], "edges": []}
    return team, graph


def _run(template_files):
    team, graph = _team()
    out = run_real_trial(
        team, graph, mode="A",
        sample_fixtures={"report_output": {"inputs": {"valid_rows": _ROWS}}},
        template_files=template_files,
    )
    (result,) = out["data"]["results"]
    return result


def test_template_report_passes_when_sample_workbook_is_threaded():
    result = _run({"tang_ca_thang_upload": overtime_workbook()})
    assert result["status"] == "pass", result


def test_template_report_without_sample_workbook_still_fails_loud():
    result = _run(None)
    assert result["status"] == "error"
    assert "tang_ca_thang_upload" in result["output_summary"]


def test_prepare_fixtures_returns_bound_template_files(monkeypatch):
    """The durable sample resolver's workbook bytes reach the trial route."""
    import asyncio
    from types import SimpleNamespace

    from services.api import _source_sample_resolver as resolver
    from services.api import _teams_trial_fixtures as fixtures_mod

    workbook = overtime_workbook()
    bound = SimpleNamespace(
        fixtures={"tang_ca_thang": {"inputs": {"tang_ca_thang_upload": _ROWS}}},
        template_files={"tang_ca_thang_upload": workbook},
    )
    monkeypatch.setattr(resolver, "load_persisted_samples", lambda *a, **k: object())
    monkeypatch.setattr(resolver, "bind_persisted_samples", lambda *a, **k: bound)
    monkeypatch.setattr(
        "services.runtime.ai.sample_data_generator.generate_pipeline_fixtures",
        lambda specs: {},
    )
    upload_spec = {
        "skill_id": "tang_ca_thang", "skill_type": "form_upload",
        "inputs": [{"name": "tang_ca_thang_upload", "type": "table", "source": "upload"}],
    }
    sess = {"intake_spec": {"intake": {}}}
    fixtures, available, template_files = asyncio.run(
        fixtures_mod.prepare_trial_sample_fixtures(
            [upload_spec], sess, tenant_id="t1", session_id="ts_x",
        )
    )
    assert available is True
    assert template_files == {"tang_ca_thang_upload": workbook}
    assert "tang_ca_thang_upload" in fixtures["tang_ca_thang"]["inputs"]
