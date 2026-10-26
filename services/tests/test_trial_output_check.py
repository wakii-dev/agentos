"""R-4 (spec teach-unpivot-honest-build): a trial compares its FINAL output with the expected
shape and carries a small preview — "every step ran" is no longer a pass when the output is
the input handed back unchanged."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from services.runtime.ai.sample_source_binding import UploadedSample
from services.runtime.ai.trial_output_check import (
    OUTPUT_COLUMNS_MISSING,
    PREVIEW_CELL_CHARS,
    PREVIEW_ROWS,
    attach_output_check,
    check,
    expected_columns,
    preview,
)
from services.runtime.ai.trial_runner import run_real_trial


@pytest.fixture(autouse=True)
def _mock_env(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")


def _report_skill(columns: list[str] | None = None) -> dict:
    params: dict = {"language": "vi", "deliverables": [
        {"format": "xlsx", "channel": "download", "filename": "ket_qua.xlsx"}]}
    if columns:
        params["columns"] = columns
    spec = {
        "skill_id": "report_output", "name": "An Long", "skill_type": "report",
        "mission": "Xuất kết quả", "version": 1,
        "inputs": [{"name": "rows", "type": "table", "source": "skill"}],
        "outputs": [{"name": "report_file", "type": "table"}],
        "operations": [{"id": "report_file", "kind": "report", "input_ref": "rows",
                        "params": params}],
        "acceptance_criteria": [],
    }
    return {"id": "report_output", "name": "An Long", "skill_type": "report", "skill_spec": spec}


_WANT = ["Mã nhân viên", "Mã ca", "Ngày"]
_LONG = pd.DataFrame({"Mã nhân viên": ["NV01", "NV02"], "Mã ca": ["C1", "C2"],
                      "Ngày": ["06/07/2026", "07/07/2026"]})
_WIDE = pd.DataFrame({"STT": [1, 2], "Mã nhân viên": ["NV01", "NV02"],
                      "Thứ 2 06/07/2026": ["C1", "Off"], "Thứ 3 07/07/2026": ["C2", "C1"]})


# ── pure parts ───────────────────────────────────────────────────────────────


def test_expected_columns_prefers_the_report_declaration():
    samples = [UploadedSample(slot_id="intake:output", filename="mau.xlsx", columns=("X",))]
    assert expected_columns([_report_skill(_WANT)], samples) == (_WANT, "report")


def test_expected_columns_falls_back_to_the_output_sample_header():
    samples = [UploadedSample(slot_id="intake:input", filename="vao.xlsx", columns=("A",)),
               {"slot": "output", "columns": _WANT}]
    assert expected_columns([_report_skill()], samples) == (_WANT, "output_sample")


def test_expected_columns_unknown_without_a_declaration_or_output_sample():
    samples = [UploadedSample(slot_id="intake:input", filename="vao.xlsx", columns=("A",))]
    assert expected_columns([_report_skill()], samples) == ([], None)


def test_check_match_ignores_case_accents_and_extra_columns():
    out = check(["mã nhân viên", "MÃ CA", "Ngày", "Ghi chú"], (_WANT, "report"))
    assert out["status"] == "match"
    assert out["missing"] == [] and out["extra"] == ["Ghi chú"]


def test_check_mismatch_lists_the_missing_columns():
    out = check(list(_WIDE.columns), (_WANT, "output_sample"))
    assert out["status"] == "mismatch"
    assert out["missing"] == ["Mã ca", "Ngày"]
    assert out["source"] == "output_sample"


def test_check_unknown_when_nothing_is_expected():
    out = check(["A"], ([], None))
    assert out == {"status": "unknown", "expected_columns": [], "actual_columns": ["A"],
                   "missing": [], "extra": [], "source": None}


def test_preview_caps_rows_and_truncates_long_cells():
    frame = pd.DataFrame({"a": range(9), "b": ["x" * 500] + [None] * 8})
    out = preview(frame)
    assert out["columns"] == ["a", "b"]
    assert len(out["rows"]) == PREVIEW_ROWS
    assert len(out["rows"][0][1]) == PREVIEW_CELL_CHARS
    assert out["rows"][1] == ["1", ""]
    json.dumps(out)  # persisted with the verdict: JSON-safe


def test_attach_mismatch_fails_the_run_with_a_blocking_item():
    data = {"overall_status": "pass", "real_pass": True, "results": []}
    skill_map = {"report_output": _report_skill(_WANT)}
    results = [{"skill_id": "report_output", "status": "pass"}]
    attach_output_check(data, skill_map, results, {"report_output": {"report_file": _WIDE}})
    assert data["overall_status"] == "fail" and data["real_pass"] is False
    assert data["blocking"][-1]["code"] == OUTPUT_COLUMNS_MISSING
    assert "Mã ca, Ngày" in data["blocking"][-1]["message"]


def test_attach_without_a_terminal_frame_leaves_the_verdict_alone():
    data = {"overall_status": "error", "results": []}
    attach_output_check(data, {}, [{"skill_id": "x", "status": "error"}], {})
    assert data == {"overall_status": "error", "results": []}


@pytest.mark.parametrize("last_status", ["skipped", "error", "fail"])
def test_attach_never_compares_an_upstream_frame_when_the_last_step_did_not_finish(last_status):
    """The report never produced its output (blocked by a simulated fetch, or it errored):
    the upload step's frame is NOT the final output — no check, the status stays honest."""
    data = {"overall_status": "simulated", "results": []}
    skill_map = {"upload": {"id": "upload", "skill_type": "form_upload"},
                 "report_output": _report_skill()}
    results = [{"skill_id": "upload", "status": "pass"},
               {"skill_id": "report_output", "status": last_status}]
    attach_output_check(data, skill_map, results, {"upload": {"rows": _WIDE}},
                        [{"slot": "output", "columns": _WANT}])
    assert data == {"overall_status": "simulated", "results": []}


# ── through the trial runner (Mode A, the Cowork / Portal "Chạy thử" lane) ────


def _run(frame: pd.DataFrame, *, columns=None, samples=None) -> dict:
    team = {"skills": [_report_skill(columns)]}
    graph = {"nodes": [{"id": "report_output", "type": "report"}], "edges": []}
    out = run_real_trial(team, graph, mode="A",
                         sample_fixtures={"report_output": {"inputs": {"rows": frame}}},
                         uploaded_samples=samples)
    assert out["ok"], out
    return out["data"]


def test_trial_input_handed_back_unchanged_is_not_a_pass():
    """The reported case: the output is the wide input, the person asked for 3 columns."""
    data = _run(_WIDE, samples=[{"slot": "intake:output", "columns": _WANT}])
    assert data["results"][0]["status"] == "pass"  # the step itself ran
    assert data["overall_status"] == "fail"
    assert data["output_check"]["status"] == "mismatch"
    assert data["output_preview"]["columns"] == list(_WIDE.columns)
    assert any(b["code"] == OUTPUT_COLUMNS_MISSING for b in data["blocking"])
    json.dumps({k: v for k, v in data.items() if k != "results"})


def test_trial_output_with_the_declared_columns_passes():
    data = _run(_LONG, columns=_WANT)
    assert data["overall_status"] == "pass"
    assert data["output_check"]["status"] == "match"
    assert data["output_check"]["source"] == "report"
    assert data["output_preview"]["rows"][0] == ["NV01", "C1", "06/07/2026"]


def test_trial_without_an_expected_shape_reports_unknown_and_does_not_block():
    data = _run(_WIDE)
    assert data["overall_status"] == "pass"
    assert data["output_check"]["status"] == "unknown"
    assert "blocking" not in data


# ── the trial route (persisted verdict + the session's samples) ───────────────


def test_summarize_trial_persists_the_check_and_preview_with_the_verdict():
    """OQ-4: GET detail (resume) shows the same comparison + preview the POST returned."""
    from services.api.routes_teams_trial import _summarize_trial

    data = _run(_WIDE, samples=[{"slot": "intake:output", "columns": _WANT}])
    summary = _summarize_trial(data)
    assert summary["output_check"] == data["output_check"]
    assert summary["output_preview"] == data["output_preview"]
    json.dumps(summary)
    assert "output_check" not in _summarize_trial({})


def test_the_trial_route_hands_the_session_samples_to_the_runner():
    """Without ``uploaded_samples`` the ``output`` sample fallback never fires in the
    product (structural on the AST, like ``test_teach_rec_trial``)."""
    import ast
    import inspect
    import textwrap

    from services.api.routes_teams_trial import trial_run

    tree = ast.parse(textwrap.dedent(inspect.getsource(trial_run)))
    kwargs = {kw.arg for node in ast.walk(tree) if isinstance(node, ast.Call)
              for kw in node.keywords
              if getattr(node.func, "id", "") == "run_trial_with_optional_sandbox"
              or any(getattr(a, "id", "") == "run_trial_with_optional_sandbox" for a in node.args)}
    assert "uploaded_samples" in kwargs
