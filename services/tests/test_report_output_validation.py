from __future__ import annotations

from services.api._teams_contract import _contract_issues_for_session, _summarize_contract_issues
from services.runtime.ai._intake_build_parts import build_report_skill_for
from services.runtime.ai.report_output_validation import unsupported_report_format_issues
from services.runtime.ai.team_compose import _deliverables
from services.runtime.report_delivery.capabilities import supported_formats
from services.runtime.ai.intake_extractor_mock import mock_extract_intake


def _report_spec(fmt: str, *, deliverables: bool = False) -> dict:
    params = ({"deliverables": [{"channel": "download", "format": fmt}]}
              if deliverables else {"format": fmt})
    return {
        "skill_id": "report_1", "name": "An Xuất Báo Cáo", "skill_type": "report",
        "operations": [{"id": "report_file", "kind": "report", "params": params}],
    }


def test_unknown_report_format_is_preserved_for_user_resolution():
    spec, _ = build_report_skill_for(
        {"name": "Báo cáo", "format": "pages"}, "input", index=None,
    )
    params = spec["operations"][0]["params"]
    assert params["deliverables"] == [{
        "channel": "download", "format": "pages", "filename": "bao_cao.pages",
    }]


def test_natural_excel_label_is_normalized_to_executable_xlsx_contract():
    spec, _ = build_report_skill_for(
        {"name": "Báo cáo", "format": "Excel"}, "input", index=None,
    )
    assert spec["operations"][0]["params"]["deliverables"] == [{
        "channel": "download", "format": "xlsx", "filename": "bao_cao.xlsx",
    }]


def test_validator_accepts_known_natural_format_aliases_but_not_unknown_values():
    assert unsupported_report_format_issues({"skill_specs": [_report_spec("Excel")]}) == []
    assert unsupported_report_format_issues({"skill_specs": [_report_spec("pages")]})


def test_distinct_legacy_binary_formats_are_not_silently_rewritten():
    from services.runtime.report_delivery.capabilities import normalize_report_format

    assert normalize_report_format("xls") == "xls"
    assert normalize_report_format("doc") == "doc"
    assert normalize_report_format(0, default="xlsx") == "0"
    assert unsupported_report_format_issues({"skill_specs": [_report_spec("xls")]})


def test_implicit_extraction_output_defaults_to_inline_text_and_pdf():
    spec, _ = build_report_skill_for(
        {"name": "Báo cáo", "implicit_extraction_default": True},
        "extract_out", index=None, input_type="structured_data",
    )
    assert spec["inputs"][0]["type"] == "structured_data"
    assert spec["operations"][0]["params"] == {
        "deliverables": [
            {"channel": "inline", "format": "text"},
            {"channel": "download", "format": "pdf", "filename": "report.pdf"},
        ],
        "language": "vi",
    }


def test_intake_analysis_does_not_invent_output_for_input_pdf():
    intake = mock_extract_intake("Đọc tài liệu PDF và trích xuất ngày ban hành.")
    assert intake["output"] == []
    assert all(source.get("role") != "output" for source in intake["sources"])


def test_intake_analysis_preserves_explicit_report_intent():
    intake = mock_extract_intake("Đọc tài liệu và xuất báo cáo kết quả.")
    assert len(intake["output"]) == 1
    assert any(source.get("role") == "output" for source in intake["sources"])


def test_analysis_deliverable_preserves_explicit_unsupported_format_and_filename():
    outputs = _deliverables({"data_sources": [{
        "name": "Biên bản", "type": "file", "role": "output",
        "format": "pages", "filename": "bien-ban.pages", "description": "Kết quả",
    }]})
    assert outputs == [{
        "name": "Biên bản", "format": "pages", "filename": "bien-ban.pages",
        "description": "Kết quả",
    }]


def test_validator_names_skill_requested_and_supported_formats():
    issue = unsupported_report_format_issues({"skill_specs": [_report_spec("pages")]})[0]
    assert issue["code"] == "UNSUPPORTED_REPORT_FORMAT"
    assert issue["skill_id"] == "report_1"
    assert issue["skill_name"] == "An Xuất Báo Cáo"
    assert issue["requested_format"] == "pages"
    assert issue["supported_formats"] == list(supported_formats())
    assert "Vui lòng sửa config output tại An Xuất Báo Cáo" in issue["message"]


def test_validator_reads_multi_deliverables_and_clears_after_supported_edit():
    session = {"skill_specs": [_report_spec("odt", deliverables=True)]}
    assert len(unsupported_report_format_issues(session)) == 1
    session["skill_specs"][0]["operations"][0]["params"]["deliverables"][0]["format"] = "docx"
    assert unsupported_report_format_issues(session) == []


def test_report_alias_normalizes_at_the_capability_boundary_while_unknown_stays_unsupported():
    """SoT = ``report_delivery.capabilities``: a KNOWN alias (``excel``) normalizes to
    its canonical id at the registry boundary on EVERY path (validator, executable
    deliverables, v2 output config); an UNKNOWN format is never rewritten and fails
    loud on every path."""
    from services.runtime.report_delivery.capabilities import (
        CAPABILITIES, normalize_deliverables, normalize_output_config, normalize_report_format,
    )
    import pytest

    assert normalize_report_format("excel") == "xlsx" and "xlsx" in CAPABILITIES
    assert unsupported_report_format_issues({"skill_specs": [_report_spec("excel")]}) == []
    assert [d.format for d in normalize_deliverables({"format": "excel"})] == ["xlsx"]
    assert normalize_output_config({"format": "excel", "filename": "sales"}) == {
        "format": "xlsx", "filename": "sales.xlsx",
    }

    assert "pages" not in CAPABILITIES
    issues = unsupported_report_format_issues({"skill_specs": [_report_spec("pages")]})
    assert [i["requested_format"] for i in issues] == ["pages"]
    with pytest.raises(ValueError, match="unsupported report format"):
        normalize_deliverables({"format": "pages"})


def test_contract_summary_blocks_unknown_format_even_when_definition_cannot_build(monkeypatch):
    from services.api import _teams_contract

    monkeypatch.setattr(_teams_contract, "_build_definition_for_validation",
                        lambda *_a, **_kw: (None, []))  # real seam takes source_store=…
    issues, definition = _contract_issues_for_session({"skill_specs": [_report_spec("pages")]}, "t")
    summary = _summarize_contract_issues(issues, definition)
    assert summary["ok"] is False
    assert [item["code"] for item in summary["blocking"]] == ["UNSUPPORTED_REPORT_FORMAT"]
