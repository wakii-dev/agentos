"""Dry-run reads the configured sheet (spec excel-multi-sheet-selection T-6). DB-free."""

import pytest
from fastapi import HTTPException

from services.api._intake_dry_run import (
    build_sample_fixtures,
    read_sample_frames,
    template_files_for_samples,
)
from services.api._intake_dry_run_read import _read_capped_frame, sample_sheet_headers
from services.tests._excel_multisheet_fixtures import (
    DIRECTORY_HEADER,
    OVERTIME_HEADER,
    TEMPLATE_HEADER,
    overtime_workbook,
)


def _definition(*skills):
    """Minimal definition: each skill = one upload input ``tang_ca_upload`` with sheet facets."""
    steps = []
    for skill_id, facets in skills:
        steps.append({"id": skill_id, "config": {"skill_spec": {
            "skill_id": skill_id,
            "inputs": [{"name": "tang_ca_upload", "type": "table", "source": "upload", **facets}],
            "outputs": [{"name": f"{skill_id}_data", "type": "table"}],
        }}})
    return {"inputs": [{"name": "tang_ca_upload", "type": "file"}], "steps": steps}


def test_read_capped_frame_reads_named_sheet_and_400s_on_missing():
    content = overtime_workbook()
    frame = _read_capped_frame("tang_ca.xlsx", content, sheet="Tăng ca Tháng 8")
    assert list(frame.columns) == OVERTIME_HEADER
    with pytest.raises(HTTPException) as exc:
        _read_capped_frame("tang_ca.xlsx", content, sheet="Không có")
    assert exc.value.status_code == 400 and "Danh bạ" in str(exc.value.detail)


def test_fixtures_give_each_sheet_skill_its_own_sheet_of_one_sample():
    files = [("tang_ca.xlsx", overtime_workbook())]
    frames = read_sample_frames(files)
    definition = _definition(
        ("tang_ca_danh_ba", {"sheet": "Danh bạ"}),
        ("tang_ca_tang_ca_thang_8", {"sheet": "Tăng ca Tháng 8"}),
    )
    fixtures, matched = build_sample_fixtures(definition, frames, raw_files=files)
    assert list(fixtures["tang_ca_danh_ba"]["inputs"]["tang_ca_upload"].columns) == DIRECTORY_HEADER
    assert list(fixtures["tang_ca_tang_ca_thang_8"]["inputs"]["tang_ca_upload"].columns) == OVERTIME_HEADER
    assert matched == ["tang_ca_upload", "tang_ca_upload"]


def test_fixtures_without_sheet_facet_keep_first_sheet_frame():
    files = [("tang_ca.xlsx", overtime_workbook())]
    frames = read_sample_frames(files)
    fixtures, _ = build_sample_fixtures(_definition(("tang_ca", {})), frames, raw_files=files)
    assert list(fixtures["tang_ca"]["inputs"]["tang_ca_upload"].columns) == DIRECTORY_HEADER


def test_sample_sheet_headers_cover_named_sheets_only():
    spec = {"intake": {"sources": [{"name": "Tăng ca", "sheets": ["tăng ca tháng 8", "Biểu mẫu"]}]}}
    headers = sample_sheet_headers(spec, [("tang_ca.xlsx", overtime_workbook()), ("a.csv", b"x\n1\n")])
    assert headers == OVERTIME_HEADER + [c for c in TEMPLATE_HEADER if c not in OVERTIME_HEADER]
    assert sample_sheet_headers({"intake": {"sources": [{"name": "x"}]}}, [("t.xlsx", overtime_workbook())]) == []


def test_template_files_match_report_template_inputs_to_samples():
    content = overtime_workbook()
    definition = {"steps": [{"id": "report_output", "config": {"skill_spec": {"operations": [{
        "id": "report_file", "kind": "report", "params": {"deliverables": [{
            "channel": "download", "format": "xlsx", "filename": "out.xlsx",
            "template": {"input": "tang_ca_upload", "sheet": "Biểu mẫu"}}]}}]}}}]}
    assert template_files_for_samples(definition, [("tang_ca.xlsx", content)]) == {"tang_ca_upload": content}
    assert template_files_for_samples({"steps": []}, [("tang_ca.xlsx", content)]) == {}
