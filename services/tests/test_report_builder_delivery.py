"""Focused report-agent builder compatibility tests."""

from services.runtime.ai._intake_build_parts import build_report_agent_for


def test_build_report_agent_for_index_none_is_back_compat_ids():
    spec0, node0 = build_report_agent_for(
        {"name": "R", "format": "xlsx", "description": "r"}, "term_out", index=None
    )
    assert spec0["agent_id"] == "report_output" and node0["id"] == "report_output"
    assert spec0["operations"][0]["id"] == "report_file"
    assert spec0["outputs"][0]["name"] == "report_file"
    assert spec0["operations"][0]["params"]["deliverables"] == [{
        "channel": "download", "format": "xlsx", "filename": "r.xlsx",
    }]

    spec2, node2 = build_report_agent_for(
        {"name": "R", "format": "CSV", "description": "r"}, "term_out", index=2
    )
    assert spec2["agent_id"] == "report_output_2" and node2["id"] == "report_output_2"
    assert spec2["operations"][0]["id"] == "report_file_2"
    assert spec2["outputs"][0]["name"] == "report_file_2"
    assert spec2["operations"][0]["params"]["deliverables"] == [{
        "channel": "download", "format": "csv", "filename": "r_2.csv",
    }]
    assert spec2["operations"][0]["params"]["language"] == "vi"
