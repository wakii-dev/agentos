"""Stage 3 · S3-M — the propose door and the analyzer repair turn say what really went
wrong (spec ``teach-recorded-workflow-e2e`` R-2; rules §0 fail-loud).

Red when removed:
* ``routes_teams_propose`` string-issue normalisation → a composer refusal written as a
  sentence is a 500 (``'str' object has no attribute 'get'``) instead of a 422;
* the ``_AnalysisChanged`` split → a membership incoherence is reported as "Phân tích
  đã đổi trong lúc dựng đội" (hid S3-K defect #1) instead of its own reason;
* ``_job_analyzer_repair._located`` → the repair turn is told only the schema rule, not
  which item misses which field.
"""
from __future__ import annotations

from unittest.mock import patch

from services.runtime.ai._job_analyzer_output import repair_shape
from services.runtime.ai._job_analyzer_repair import output_problems
from services.runtime.ai.injection_defense import validate_output
from services.runtime.ai.job_analyzer import ANALYSIS_TOOL_SCHEMA
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    _upload_requirement,
    auth_headers,
    client,
)


def test_a_sentence_refusal_from_the_composer_is_a_422(client, auth_headers):
    sid = _upload_requirement(client, auth_headers)["data"]["session_id"]
    import services.runtime.ai.team_compose as composer

    with patch.object(composer, "compose_team_from_analysis",
                      return_value={"ok": False, "issues": ["Không có nguồn dữ liệu."]}):
        resp = client.post(f"/teach/{sid}/propose", headers=auth_headers)
    assert resp.status_code == 422, resp.text
    assert resp.json()["errors"][0]["detail"] == "Không có nguồn dữ liệu."


def test_a_membership_incoherence_names_its_own_reason(client, auth_headers):
    sid = _upload_requirement(client, auth_headers)["data"]["session_id"]
    from services.api import teams_draft_mutations as mutations

    def refuse(*_a, **_k):
        raise mutations.DraftInvariantError("executable membership differs: specs=['a']")

    with patch.object(mutations, "assert_membership_coherent", side_effect=refuse):
        resp = client.post(f"/teach/{sid}/propose", headers=auth_headers)
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert "Phân tích đã đổi" not in body["detail"]
    assert body["errors"][0]["code"] == "DRAFT_INVARIANT_INVALID"
    assert "membership differs" in body["errors"][0]["detail"]


def test_repair_problems_locate_every_missing_field_without_user_values():
    schema = ANALYSIS_TOOL_SCHEMA["input_schema"]
    bad = {"domain_detected": "ops", "confidence": 0.5, "summary": "s", "business_rules": [],
           "decision_points": [], "human_gates": [],
           "data_sources": [{"name": "secret-name-value", "type": "file"}],
           "detailed_operations": [{"kind": "SECRET-KIND", "description": "d"}]}
    problems = output_problems(bad, lambda a: validate_output(a, schema), schema=schema)
    assert "/data_sources/0: missing required 'description'" in problems
    assert any(p.startswith("/detailed_operations/0/kind: value is not one of [") for p in problems)
    assert "secret-name-value" not in str(problems) and "SECRET-KIND" not in str(problems)


def test_the_model_analysis_is_grounded_at_the_analyzer_boundary(monkeypatch):
    """A message / approval the model adds without the person's words is dropped, and the
    analysis carries the grounding stamp (R-2 / R-15) — the mock heuristic is untouched."""
    import services.runtime.ai.job_analyzer as ja

    monkeypatch.setenv("LLM_MOCK", "0")
    monkeypatch.setattr(ja, "_call_llm", lambda *a, **k: {
        "domain_detected": "ops", "confidence": 0.8, "summary": "Tải báo cáo kho.",
        "notify": {"requested": True, "quote": "gửi cho giám đốc"},
        "human_gates": [{"role": "trưởng kho", "trigger": "t", "required_action": "duyệt",
                         "quote": "trưởng kho duyệt"}]})
    text = "Mỗi sáng tải báo cáo tồn kho tháng trước, trưởng kho duyệt rồi lưu file."
    result = ja.analyze_requirement(text, llm=object(), mock=False)
    analysis = result["data"]["analysis"]
    assert analysis["notify"]["requested"] is False
    assert analysis["human_gates"][0]["quote"] == "trưởng kho duyệt"
    assert analysis["grounding"]["period"]["start"] == "M-1:SOM"
    mock = ja.analyze_requirement(text, mock=True)["data"]["analysis"]
    assert "grounding" not in mock


def test_meaningless_shape_slips_are_repaired_not_refused():
    raw = {"data_sources": [{"type": "csv", "access_method": "upload", "description": "Sổ kho"}],
           "detailed_operations": ["gộp", {"kind": "merge", "params_sketch": "mode=concat"}]}
    out, fixed = repair_shape(raw)
    assert out["data_sources"][0] == {"type": "file", "access_method": "upload",
                                      "description": "Sổ kho", "name": "Sổ kho"}
    assert out["detailed_operations"] == [{"kind": "merge"}]
    assert len(fixed) == 4 and raw["detailed_operations"][0] == "gộp"  # input untouched


def test_both_analyzer_turns_get_the_shape_repair(monkeypatch):
    import services.runtime.ai.job_analyzer as ja

    monkeypatch.setenv("LLM_MOCK", "0")
    base = {"domain_detected": "ops", "confidence": 0.8, "summary": "Tải sổ kho.",
            "detailed_operations": [{"kind": "fetch", "description": "tải",
                                     "quote": "Tải sổ kho", "params_sketch": "x"}]}
    turns = iter([{"confidence": 0.8}, base])  # 1st: unusable → repair turn
    monkeypatch.setattr(ja, "_call_llm", lambda *a, **k: next(turns))
    result = ja.analyze_requirement("Tải sổ kho mỗi sáng.", llm=object(), mock=False)
    assert result["ok"] is True, result
    assert "params_sketch" not in result["data"]["analysis"]["detailed_operations"][0]
