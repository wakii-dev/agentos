"""#3099 (FADS-53609): when the use case drew no conclusion (``no_conclusion``, e.g. INC-02.3 with
the AI «chưa rõ»), W1-02 writes nothing and keeps the ticket. The card used to read «Không có trường
nào để ghi lên Jira (priority ngoài luật hạn, PL chưa có người phụ trách, …)» + «Kết luận không cần
chuyển đội dự án…», which reads like a system fault. Such a run now says, in one plain line, that the
check could not conclude, why, and that AMS checks by hand. Text only; behaviour unchanged."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

PACK = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
NC = "s00_run_inputs.rows_derived.0.no_conclusion_run"


def _steps() -> dict:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")
    return {s["id"]: s for s in wf["definition"]["steps"]}


@pytest.mark.parametrize(("sid", "text"), [
    ("s06kc_jira_update_issue", "Chưa kiểm được tự động: ${no_conclusion_reason?} AMS (Monitor) kiểm tra tay"),
    ("s06kmc_jira_update_issue", "Chưa kiểm được tự động: ${no_conclusion_reason?} AMS (Monitor) kiểm tra tay"),
    ("s07kc_jira_transition", "Ticket giữ nguyên Assignee và trạng thái."),
    ("s07kmc_jira_transition", "Ticket giữ nguyên Assignee và trạng thái."),
])
def test_a_no_conclusion_run_says_so_first(sid, text):
    first = _steps()[sid]["degrade_when_skipped"]["cases"][0]
    assert first["when"] == NC and first["reason"].startswith(text)
    assert "priority ngoài luật hạn" not in first["reason"] and "chuyển đội dự án" not in first["reason"]


def test_the_case_reads_the_flag_w1_02_already_derives():
    from services.runtime.specs.guard import eval_guard

    yes = {"s00_run_inputs": {"rows_derived": [{"no_conclusion_run": True}]}}
    no = {"s00_run_inputs": {"rows_derived": [{"no_conclusion_run": False}]}}
    assert eval_guard(NC, yes, default=False) is True
    assert eval_guard(NC, no, default=False) is False
    names = {e["as"] for e in _steps()["s00_run_inputs"]["params"]["derivations"]}
    assert "no_conclusion_run" in names
