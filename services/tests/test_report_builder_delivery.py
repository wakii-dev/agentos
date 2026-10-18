"""Focused report-skill builder compatibility tests."""

from services.runtime.ai._intake_build_parts import build_report_skill_for


def test_build_report_skill_for_index_none_is_back_compat_ids():
    spec0, node0 = build_report_skill_for(
        {"name": "R", "format": "xlsx", "description": "r"}, "term_out", index=None
    )
    assert spec0["skill_id"] == "report_output" and node0["id"] == "report_output"
    assert spec0["operations"][0]["id"] == "report_file"
    assert spec0["outputs"][0]["name"] == "report_file"
    assert spec0["operations"][0]["params"]["deliverables"] == [{
        "channel": "download", "format": "xlsx", "filename": "r.xlsx",
    }]

    spec2, node2 = build_report_skill_for(
        {"name": "R", "format": "CSV", "description": "r"}, "term_out", index=2
    )
    assert spec2["skill_id"] == "report_output_2" and node2["id"] == "report_output_2"
    assert spec2["operations"][0]["id"] == "report_file_2"
    assert spec2["outputs"][0]["name"] == "report_file_2"
    assert spec2["operations"][0]["params"]["deliverables"] == [{
        "channel": "download", "format": "csv", "filename": "r_2.csv",
    }]
    assert spec2["operations"][0]["params"]["language"] == "vi"


def test_inline_output_without_format_gets_an_inline_capable_default():
    """Teach E2E 2026-10-18: the analysis said ``channel: inline`` and no format; the
    composer defaulted to xlsx ⇒ the report op failed at trial ("format 'xlsx' does not
    support channel 'inline'"). The default follows the channel; red when it does not."""
    from services.runtime.ai.team_compose import _deliverables
    from services.runtime.report_delivery.capabilities import normalize_deliverables

    outputs = _deliverables({"data_sources": [
        {"name": "Báo cáo chênh lệch", "type": "file", "role": "output", "channel": "inline",
         "description": "Danh sách giao dịch lệch."},
    ]})
    assert "format" not in outputs[0]  # the composer no longer pins xlsx
    spec, _node = build_report_skill_for(outputs[0], "detect_out", index=None)
    params = spec["operations"][0]["params"]
    assert params["deliverables"][0]["channel"] == "inline"
    normalize_deliverables(params)  # must NOT raise: the op is runnable


def test_missing_format_and_channel_keeps_the_xlsx_download_default():
    spec, _node = build_report_skill_for({"name": "Báo cáo"}, "x", index=None)
    assert spec["operations"][0]["params"]["deliverables"][0] == {
        "channel": "download", "format": "xlsx", "filename": "bao_cao.xlsx"}


def test_explicit_incompatible_format_is_kept_for_the_validator():
    """An EXPLICIT choice is never silently rewritten — it stays visible and fails loud."""
    spec, _node = build_report_skill_for(
        {"name": "Báo cáo", "format": "xlsx", "channel": "inline"}, "x", index=None)
    assert spec["operations"][0]["params"]["deliverables"][0]["format"] == "xlsx"
