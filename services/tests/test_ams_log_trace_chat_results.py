"""Pack ``ams-log-trace`` — the result shown IN THE CHAT (#2081, spec ams-log-trace-worker).

The chat card draws the definition's ``result_steps`` through the ONE generic projection
(``run_result_tables.result_tables`` → ``run_result_chat.chat_results``): ≤ 40 columns,
≤ 20 rows, ≤ 500 characters a cell, ≤ 16 KiB in all, else ``too_large_for_chat``. Before
#2081 the chat showed only the conclusion: the journal ``s04c_timeline`` (51 columns) never
fits. Pinned here, on the pack's own params and the real ops (red when reverted):
  * the first two result tables are a short conclusion (``s06b_result``, a small column set)
    and the main actions (``s07c_main_actions``: VN time, action, description, employee, source of
    the employee code, HTTP, log id — #2083);
  * the main actions are the journal's rows (views / outbound / filtered rows are not), in
    time order (#2079 for this table), every one of them in the table: the chat shows 20
    and the card's ``row_count`` says how many more ("Còn N dòng"), nothing silently cut;
  * on the golden runs that find actions, both tables reach the chat (never too large).
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.ai.chat_card_run_result import (
    CHAT_RESULT_MAX_COLUMNS, CHAT_RESULT_MAX_ROWS, CHAT_RESULTS_MAX_BYTES, TOO_LARGE,
)
from services.runtime.operations import transform
from services.runtime.run_result_chat import chat_results
from services.runtime.run_result_tables import result_tables
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests.test_ams_log_trace_pack import CTX, WF, _bound_steps, _pack, _run
from services.tests.test_ams_log_trace_support_view import _row, _s07a

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
#: #2083 (SR-23.1): + «Mô tả» and «Nguồn mã NV» (log / OMS bước N / chưa có + reason)
MAIN_COLUMNS = ["ts_vn", "action", "description", "employee", "employee_source", "status",
                "log_id"]


def _definition() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)["definition"]


def _chat(outputs: dict[str, dict], statuses: dict[str, str] | None = None) -> list[dict]:
    """The chat ``results`` of a run whose steps produced ``outputs`` (step id → outputs)."""
    steps = [{"step_id": sid, "status": (statuses or {}).get(sid, "succeeded"),
              "outputs_json": out} for sid, out in outputs.items()]
    return chat_results(result_tables(steps, _definition(), max_rows=CHAT_RESULT_MAX_ROWS))


def _select(step_id: str, rows: list[dict]) -> list[dict]:
    """The step's own template_columns_select (the library op) on ``rows``."""
    cols = _bound_steps()[step_id]["params"]["columns"]
    frame = _run(transform.execute({"rules": [{"type": "select", "columns": cols}]},
                                   pd.DataFrame(rows), CTX))
    return json.loads(frame.to_json(orient="records"))


def _moment(text: str) -> datetime:
    return datetime.strptime(text, "%d/%m/%Y %H:%M:%S")


def test_result_steps_start_with_the_conclusion_and_the_main_actions():
    declared = _definition()["result_steps"]
    assert [r["step"] for r in declared[:2]] == ["s06b_result", "s07c_main_actions"]
    conclusion, main = declared[0], declared[1]
    assert conclusion["headline"] == "reason" and len(conclusion["columns"]) <= 15
    assert main["columns"] == MAIN_COLUMNS
    steps = _bound_steps()
    # the step output carries ONLY the declared columns (undeclared ones would be appended)
    assert steps["s06b_result"]["params"]["columns"] == conclusion["columns"]
    assert steps["s07c_main_actions"]["params"]["columns"] == MAIN_COLUMNS
    assert len(steps["s06b_result"]["title"]) <= 40
    assert len(steps["s07c_main_actions"]["title"]) <= 40
    # the full journal stays a result step: prior_run_table reads it back (R-14)
    assert "s04c_timeline" in [r["step"] for r in declared]


def test_main_actions_are_the_journal_rows_in_time_order_and_all_counted():
    """30 actions given out of order (+ a view and an outbound call that are NOT main):
    the table holds the 30, sorted by time; the chat shows 20 and counts the other 10."""
    rows = [_row(i, employee_code=f"NV{i:03d}") for i in reversed(range(30))]
    rows += [_row(40, importance="view", listed_action="Xem đơn", method="GET"),
             _row(41, direction="outbound", target_service="oms")]
    got = _s07a(rows)
    table = got["main_table"]
    assert len(table) == 30 and set(table[0]) == set(MAIN_COLUMNS)
    times = [_moment(r["ts_vn"]) for r in table]
    assert times == sorted(times)
    assert table[0] == {"ts_vn": "03/11/2026 09:00:00", "action": "Sửa đơn",
                        "description": "bản đồ thao tác chưa ghi màn hình / bước của thao tác này",
                        "employee": "mã chưa rõ loại NV000", "employee_source": "log",
                        "status": 200, "log_id": "mock-log-0"}
    decision = {c: 0 for c in _definition()["result_steps"][0]["columns"]}
    decision.update(check_id="action_found", reason="Tìm thấy thao tác trong log của mốc tra",
                    log_rows=32, main_rows=30)
    results = _chat({"s06b_result": {"rows_templated": _select("s06b_result", [decision])},
                     "s07c_main_actions": {"rows_templated": _select("s07c_main_actions",
                                                                     table)}})
    conclusion, main = results[0], results[1]
    assert conclusion["status"] == "succeeded" and conclusion["rows"]
    assert main["status"] == "succeeded" and main["columns"] == MAIN_COLUMNS
    assert len(main["rows"]) == CHAT_RESULT_MAX_ROWS and main["row_count"] == 30
    assert main["truncated"] is True
    assert [r[0] for r in main["rows"]] == [r["ts_vn"] for r in table[:CHAT_RESULT_MAX_ROWS]]


def test_a_repeat_and_a_row_without_employee_read_in_the_table():
    rows = [_row(1), _row(2), _row(3, employee_code="", status=500, error_message="lỗi")]
    table = _s07a(rows)["main_table"]
    assert [r["action"] for r in table] == ["Sửa đơn ×2 (đến 03/11/2026 09:02:00)", "Sửa đơn"]
    assert table[0]["log_id"] == "mock-log-1 … mock-log-2 (2 dòng)"
    assert (table[1]["employee"], table[1]["status"]) == ("chưa có mã NV", 500)


@pytest.fixture(scope="module")
def golden_runs(tmp_path_factory) -> list[dict]:
    workflows = compile_workflows(load_pack_file("ams-log-trace.json"), "fptshop",
                                  deploy_env="ci")
    code, _scores, engine = run_golden(GOLDEN, tmp_path_factory.mktemp("golden"), workflows,
                                       tenant="fptshop")
    assert code == 0
    return list(engine.runs.values())


def _records(value):
    return value.get("records") if isinstance(value, dict) else value


def test_golden_runs_that_find_actions_show_both_tables_in_the_chat(golden_runs):
    seen = 0
    for run in golden_runs:
        main_out = run["outputs"].get("s07c_main_actions")
        if not main_out:
            continue
        seen += 1
        results = _chat({s["step_id"]: s["outputs"] for s in run["steps"]},
                        {s["step_id"]: s["status"] for s in run["steps"]})
        conclusion, main = results[0], results[1]
        assert conclusion["step_id"] == "s06b_result" and conclusion["status"] == "succeeded"
        assert main["step_id"] == "s07c_main_actions" and main["status"] == "succeeded"
        for table in (conclusion, main):
            assert table["status"] != TOO_LARGE
            assert len(table["columns"]) <= CHAT_RESULT_MAX_COLUMNS
        assert main["columns"] == MAIN_COLUMNS
        assert 1 <= len(main["rows"]) <= CHAT_RESULT_MAX_ROWS
        times = [_moment(r[0]) for r in main["rows"] if not r[0].startswith("giờ gốc")]
        assert times == sorted(times)
        decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
        assert conclusion["rows"][0][conclusion["columns"].index("reason")] == decision["reason"]
        size = len(json.dumps(results[:2], ensure_ascii=False, default=str).encode("utf-8"))
        assert size <= CHAT_RESULTS_MAX_BYTES
    assert seen >= 5
