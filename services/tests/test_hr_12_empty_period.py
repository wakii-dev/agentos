"""#2542 — HR-12: a period with no employee ends "no data", never "wrong template".

Inside answers ``totalEmployee 0`` (``data []``). Before: every table step passed the untyped-empty
table down (AD-13) and the fill step failed with "ô đánh dấu không có cột dữ liệu: …" — the run
read as a broken HR template. Now (both tenants, the real ops on the fake engine):

* the run SUCCEEDS, the fill step makes no file and leaves the note ``report.NO_DATA_NOTE``;
* the approval ``s09_approval`` is skipped by its guard ``s08_fill.report.row_count > 0`` — HR is
  not asked to approve an empty D02-LT.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.operations.report import NO_DATA_NOTE
from services.tests.test_hr_bhxh_decrease_pack import GOLDEN, WF, _records, _run

HR_12 = ("wf_hr_12a", "wf_hr_12b", "wf_hr_12c", "wf_hr_12d", "wf_hr_12e", "wf_hr_12f")
SOURCE = {"lc-inside-hr": "getResignedEmployees", "ict-inside-hr": "getResignedEmployees"}
GUARD = "s08_fill.report.row_count > 0"


def _empty_source(monkeypatch):
    """Every getResignedEmployees answer is ``{"totalEmployee": 0, "data": []}``."""
    import tools.mcp_mock as mcp_mock

    load = mcp_mock.load_fixture

    def load_fixture(server_key: str) -> dict:
        data = copy.deepcopy(load(server_key))
        for tool in data["tools"]:
            if tool["name"] == SOURCE.get(server_key):
                tool["fixtures"] = {"default": {"totalEmployee": 0, "data": []}}
                tool.pop("fixture_by_argument", None)
                tool.pop("fixture_overrides", None)
        return data

    monkeypatch.setattr(mcp_mock, "load_fixture", load_fixture)


def _empty_case_golden(tmp_path: Path, tenant: str) -> Path:
    """The golden's first case, no approval expected, its mock server named for ``tenant``."""
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    head, case = json.loads(lines[0]), json.loads(lines[1])
    if tenant == "fptshop":
        servers = head["golden_config"]["mock_servers"]
        servers["ict-inside-hr"] = servers.pop("lc-inside-hr").replace("lc-inside", "ict-inside")
    case.update(id="hr12_empty_period", approvals=[], expect={"decisions": {"run.outcome": "succeeded"}, "evidence": [{"conclusion": "run.outcome", "no_tools": True}]})
    golden = tmp_path / "hr12_empty_period.jsonl"
    golden.write_text(f"{json.dumps(head, ensure_ascii=False)}\n"
                      f"{json.dumps(case, ensure_ascii=False)}\n", "utf-8")
    return golden


@pytest.mark.parametrize("tenant", ["long_chau", "fptshop"])
def test_a_period_with_no_employee_succeeds_with_no_file_and_no_approval(
        tmp_path, monkeypatch, tenant):
    _empty_source(monkeypatch)
    _run(tmp_path, _empty_case_golden(tmp_path, tenant), tenant)
    run = _records(tmp_path)["hr12_empty_period"]["run"]
    assert run["status"] == "succeeded" and not run["error"], run.get("error")
    fill = run["outputs"]["s08_fill"]["report"]
    assert fill["deliverables"] == [] and fill["row_count"] == 0
    assert NO_DATA_NOTE in run["outputs"]["s08_fill"]["_warnings"]
    assert "không có cột dữ liệu" not in json.dumps(run, ensure_ascii=False)
    assert run["outputs"]["s09_approval"].get("skipped") is True


def test_every_hr_12_approval_is_asked_only_when_the_file_has_rows():
    from services.runtime.workforce_seed.loader import load_pack

    workflows = {w["id"]: w for w in load_pack("hr-h6-social-insurance")["workflows"]}
    for wf_id in HR_12:
        steps = {s["id"]: s for s in workflows[wf_id]["definition"]["steps"]}
        assert steps["s09_approval"]["guard"] == GUARD, wf_id
        assert steps["s09_approval"]["depends_on"] == ["s08_fill"], wf_id
