"""#2123 — SR-23.1 MR-A: the OMS is the main source, the log only adds (D-2, D-9, B4).

Pack ``ams-log-trace`` 2.4.0 / ``order_employee_steps`` 1.1.0. Reproduced on CI before the fix
(report-e2e-ict-2 / -3): the OMS answered the order's three steps, the log had no row for the
anchor ⇒ ``s04_identify`` was skipped ⇒ the whole run was ``degraded`` («cần anh chị xử lý tiếp»)
though the person had the answer. Pinned here (each test is red when its fix is reverted):
  * A1 — ``s04_identify.degrade_when_skipped.unless`` also holds when the OMS read the order
    (``s01q.read_ok == 1``): order read + 0 log rows ⇒ ``succeeded`` and the log conclusion still
    shows in the reply; order NOT read + 0 log rows ⇒ still ``degraded`` (fail-loud), an
    unevaluable ``read_ok`` degrades too;
  * A2 — the chat answer carries the order table (state, creation time, the time of the step that
    stands in for «hoàn tất» — said so —, creator / last editor) built from ONE derivation
    (``s01q.order_rows``), the image header is the same rows; the step standing in for the
    completion is a COLUMN of ``order_employee_steps`` (``finish_substitute``), not a constant in
    an expression; an order with no such step says «chưa có»; no ``orderStatus`` enum decides
    «hoàn tất» any more.
Offline: the pack's own params on the real ops, and the golden on the fake engine.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.specs.run_terminal import degrade_causes
from services.tests.test_ams_log_trace_multi_chain import _run as _engine_run
from services.tests.test_ams_log_trace_oms_steps import (  # noqa: F401 - shared module fixture
    _head, _oms_row, _records, runs,
)
from services.tests.test_ams_log_trace_pack import CTX, WF, _bound_steps, _pack, _run, _tables

FULL = "00000TEST00000001"      # OMS: steps 1 + 2, status Completed, created 03/11 09:15:04 VN
NO_LOG_ROWS = "00000TEST00000003"  # OMS answers the order (steps 1, 2, an unlabelled 9); no log hit
NO_STEP_2 = "00000TEST00000009"  # OMS: steps 1 + 5 only (online order)
FINISH_LABEL = "Giờ hoàn tất (thay thế: giờ xác nhận thu tiền — OMS không lưu giờ hoàn tất)"
WINDOW = {"as_of": "2026-11-04", "window_from": "2026-11-03", "window_to": "2026-11-03"}


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _status(run: dict) -> dict[str, str]:
    return {s["step_id"]: s["status"] for s in run["steps"]}


# ── A1: the degrade declaration ─────────────────────────────────────────────────────────


def _causes(scope: str, oms: dict | None) -> list[tuple[str, bool]]:
    """The run's degrade causes when ``s04_identify`` was skipped, on the SHIPPED declaration."""
    step = _steps()["s04_identify"]
    vars_ = {"s01b_scope": {"decisions": [{"check_id": scope}]},
             "s04_identify": {"skipped": True}}
    if oms is not None:
        vars_["s01q_oms_facts"] = {"rows_derived": [oms]}
    return degrade_causes([step], {}, vars_=vars_)


def test_a_read_order_stands_for_the_missing_log_rows():
    assert _causes("search", {"read_ok": 1}) == []


def test_no_log_rows_and_no_order_read_still_degrade_the_run():
    (cause,) = _causes("search", {"read_ok": 0})
    assert cause[0].startswith("Không có dòng log nào của mốc tra")


def test_an_unevaluable_oms_read_never_passes_as_read():
    """Tristate (R-18): a missing ``read_ok`` is not TRUE, so a doubtful skip degrades."""
    assert len(_causes("search", None)) == 1
    assert len(_causes("search", {})) == 1


@pytest.mark.parametrize("scope", ["use_saved", "log_expired", "no_source", "no_log_coverage"])
def test_a_scope_that_never_searches_is_expected_whatever_the_oms_gave(scope):
    assert _causes(scope, {"read_ok": 0}) == [] and _causes(scope, None) == []


def test_o3_an_order_read_with_no_log_rows_is_a_succeeded_run_that_still_says_what_the_log_gave(runs):  # noqa: F811
    run = runs[NO_LOG_ROWS]
    assert run["status"] == "succeeded" and not run.get("error")
    assert _status(run)["s04_identify"] == "skipped"
    decision = _records(run["outputs"]["s06_conclusion"]["decisions"])[0]
    assert (decision["check_id"], decision["log_rows"]) == ("no_action_in_log", 0)
    reply = _records(run["outputs"]["s07_reply"]["rows_derived"])[0]["reply"]
    # the log's own answer is a visible note of the reply, not a degraded run
    assert "Không có thao tác người dùng nào của mốc tra trong khoảng tra" in reply


def test_an_order_the_oms_refused_with_no_log_rows_is_still_degraded(tmp_path):
    """Full engine: the same anchor, but the OMS answers a refusal (SSO) ⇒ nothing read, nothing
    in the log ⇒ the run says it needs follow-up, with the table naming why."""
    runs_, _engine = _engine_run(tmp_path, [{"id": "refused", "inputs": {
        "order_code": NO_LOG_ROWS, **WINDOW}}], failing={"ict-order-read": "sso_required"})
    run = runs_["refused"]
    assert run["status"] == "degraded"
    assert run["error"].startswith("Không có dòng log nào của mốc tra")
    assert _status(run)["s04_identify"] == "skipped"
    table = _records(run["outputs"]["s01u_order_table"]["rows_templated"])
    assert [r["field"] for r in table] == ["Đơn (OMS)"]
    assert table[0]["value_vn"].startswith("chưa đọc được OMS (cần đăng nhập SSO công ty")


def test_the_golden_o3_pins_only_what_does_not_depend_on_the_oms_read():
    """The pack_goldens lane does not control the OMS (``ict-order-read`` is not a declared mock:
    a synthetic code is no order of the real OMS, a persona without SSO is refused) ⇒ the golden
    pins the conclusion / reply / the skipped identification and NOT the run status — the two
    statuses are pinned by the tests above."""
    golden = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
    case = next(json.loads(line) for line in golden.read_text("utf-8").splitlines()[1:]
                if json.loads(line)["id"] == "o3_no_action_in_log")
    decisions = case["expect"]["decisions"]
    assert "run.status" not in decisions
    assert decisions["steps.s04_identify.status"] == "skipped"
    assert decisions["steps.s01u_order_table.status"] == "succeeded"


# ── A2: the order table, one source ─────────────────────────────────────────────────────

ISO_CREATED = "2026-11-03T02:15:04.120Z"
ISO_STEP2 = "2026-11-03T02:19:02.317Z"
ISO_COMMIT = "2026-11-03T02:15:04.120Z"


def _employee(step: int, code: str, created: str) -> dict:
    return {"employeeCode": code, "step": step, "createdDate": created, "orderCancelChannel": 0}


def _facts(steps: list[dict] | None = None, **over) -> pd.Series:
    """``s01q_oms_facts`` on the pack's own params, an order the OMS gave."""
    params = _bound_steps()["s01q_oms_facts"]["params"]
    row = {"anchor": "X1", "lookup": ["X1"], "skip_reason": "", "found": "X1", "error": None,
           "tool_error": None, "reasons": [r for r in _tables()["order_read_reasons"]
                                           if r["chain"] == "fptshop"],
           "steps": steps if steps is not None else _tables()["order_employee_steps"],
           "employees": [_employee(1, "NV1", ISO_CREATED), _employee(2, "NV2", ISO_STEP2)],
           "order_status": 4, "order_status_name": "Completed", "order_created": ISO_CREATED,
           "order_commit": ISO_COMMIT, "cancel_reason": "", "created_by": "NV1",
           "modified_by": "NV3"}
    return _run(derive_column.execute(params, pd.DataFrame([{**row, **over}]), CTX)).iloc[0]


def _fields(facts: pd.Series) -> dict[str, tuple[str, str]]:
    return {r["field"]: (r["value"], r["iso"]) for r in facts["order_rows"]}


def test_the_order_rows_are_the_orders_state_times_and_people():
    rows = _fields(_facts())
    assert rows == {
        "Trạng thái đơn": ("Completed", ""),
        "Giờ tạo": ("OMS không trả giờ tạo", ISO_CREATED),
        "Giờ xác nhận thu tiền (Bước 2)": ("chưa có", ISO_STEP2),
        FINISH_LABEL: ("chưa có", ISO_STEP2),
        "Giờ chốt đơn (không phải giờ hoàn tất)": ("", ISO_COMMIT),
        "Người tạo": ("NV1", ""),
        "Người sửa cuối": ("NV3", ""),
    }


def test_an_order_with_no_step_two_says_chua_co_for_the_finish_rows():
    facts = _facts(employees=[_employee(1, "NV1", ISO_CREATED), _employee(5, "NV5", ISO_STEP2)])
    rows = _fields(facts)
    assert rows["Giờ xác nhận thu tiền (Bước 2)"] == ("chưa có", "")
    assert rows[FINISH_LABEL] == ("chưa có", "")  # a step 5 is NOT the finish: only the table says which


def test_the_step_that_stands_for_the_finish_is_a_column_of_the_steps_table():
    """Move ``finish_substitute`` to step 3 in the DATA: the rows follow, no expression changes."""
    steps = copy.deepcopy(_tables()["order_employee_steps"])
    for row in steps:
        row["finish_substitute"] = "đảm trách" if row["step"] == 3 else ""
    employees = [_employee(2, "NV2", ISO_STEP2), _employee(3, "NV3", "2026-11-03T03:00:00Z")]
    rows = _fields(_facts(steps=steps, employees=employees))
    assert rows["Giờ đảm trách (Bước 3)"] == ("chưa có", "2026-11-03T03:00:00Z")
    assert rows["Giờ hoàn tất (thay thế: giờ đảm trách — OMS không lưu giờ hoàn tất)"][1] == (
        "2026-11-03T03:00:00Z")
    assert not [f for f in rows if "xác nhận thu tiền" in f]


def test_a_chain_with_no_finish_step_has_no_finish_rows_and_the_table_names_it():
    steps = [dict(r, finish_substitute="") for r in _tables()["order_employee_steps"]]
    rows = _fields(_facts(steps=steps))
    assert not [f for f in rows if f.startswith("Giờ ") and f != "Giờ tạo"
                and "chốt" not in f]
    table = next(t for t in _pack()["tables"] if t["name"] == "order_employee_steps")
    assert [r["step"] for r in table["rows"] if r["finish_substitute"]] == [2]
    assert {r["finish_substitute"] for r in table["rows"] if r["finish_substitute"]} == {
        "xác nhận thu tiền"}


def test_a_cancelled_order_shows_its_reason_and_an_unread_one_shows_why_not():
    assert _fields(_facts(cancel_reason="Khách đổi ý"))["Lý do huỷ"] == ("Khách đổi ý", "")
    assert "Lý do huỷ" not in _fields(_facts())
    unread = _facts(found=None)
    assert unread["order_rows"] == [{"field": "Đơn (OMS)", "value": unread["oms_note_public"],
                                     "iso": ""}]


def test_a_time_the_oms_gave_that_is_not_iso_8601_is_never_shown_as_a_time():
    rows = _fields(_facts(order_created="03/11/2026", order_commit="not-a-date",
                          employees=[_employee(2, "NV2", "yesterday")]))
    assert rows["Giờ tạo"] == ("OMS không trả giờ tạo", "")
    assert rows[FINISH_LABEL] == ("chưa có", "")
    assert "Giờ chốt đơn (không phải giờ hoàn tất)" not in rows
    assert _facts(order_created="03/11/2026")["created_at"] == ""  # the scope's creation time too


def test_the_times_of_the_table_are_vietnam_time():
    params = _steps()["s01u2_order_vn"]["params"]
    frame = pd.DataFrame(_facts()["order_rows"])
    got = _run(derive_column.execute(params, frame, CTX))
    assert dict(zip(got["field"], got["value_vn"])) == {
        "Trạng thái đơn": "Completed", "Giờ tạo": "03/11/2026 09:15:04",
        "Giờ xác nhận thu tiền (Bước 2)": "03/11/2026 09:19:02",
        FINISH_LABEL: "03/11/2026 09:19:02",
        "Giờ chốt đơn (không phải giờ hoàn tất)": "03/11/2026 09:15:04",
        "Người tạo": "NV1", "Người sửa cuối": "NV3"}


def test_the_order_table_is_a_result_step_fed_from_the_one_derivation():
    declared = _wf()["definition"]["result_steps"]
    assert [r["step"] for r in declared].index("s01u_order_table") == 2  # right after the answer
    table = next(r for r in declared if r["step"] == "s01u_order_table")
    assert table["columns"] == ["field", "value_vn"]
    assert table["labels"] == {"field": "Thông tin đơn (OMS)", "value_vn": "Giá trị"}
    steps = _steps()
    assert steps["s01u_order_table"]["skill_ref"]["skill_id"] == "template_columns_select"
    assert steps["s01u_order_table"]["params"]["columns"] == table["columns"]
    assert steps["s01u1_order_rows"]["params"] == {"carry": [], "column": "order_rows"}
    assert steps["s01u1_order_rows"]["inputs"]["rows"] == "${s01q_oms_facts.rows_derived}"
    assert "order_rows" in {d["as"] for d in steps["s01q_oms_facts"]["params"]["derivations"]}
    # the image header reads the SAME rows (after the Vietnam-time step), not the snapshot again
    head = steps["s07d_evidence_head"]
    assert head["inputs"]["rows"][0]["order_table"] == "${s01u2_order_vn.rows_derived || null}"
    assert "s01u2_order_vn" in head["depends_on"]
    assert not {"order_status", "order_status_name", "order_created", "order_commit",
                "cancel_reason", "created_by", "modified_by"} & set(head["inputs"]["rows"][0])


def test_no_order_status_enum_decides_that_an_order_is_finished():
    """Gap (b) / D-9: «hoàn tất» had a second definition in s07d (orderStatus == 4, in [1, 6]);
    the OMS has no completion time, the table says which step's time stands in."""
    for step_id, step in _steps().items():
        text = json.dumps(step, ensure_ascii=False)
        assert not re.search(r"order_status'\] or 0\)\) (==|in) ", text), step_id
        assert "[1, 6]" not in text, step_id
        assert "đã hoàn tất — hệ thống không lưu giờ hoàn tất riêng" not in text, step_id


def test_the_chat_gets_the_order_table_with_the_substitute_time_said_so(runs):  # noqa: F811
    from services.runtime.ai.chat_card_run_result import CHAT_RESULT_MAX_ROWS
    from services.runtime.run_result_chat import chat_results
    from services.runtime.run_result_tables import result_tables

    run = runs[FULL]
    steps = [{"step_id": s["step_id"], "status": s["status"], "outputs_json": s["outputs"]}
             for s in run["steps"]]
    results = chat_results(result_tables(steps, _wf()["definition"],
                                         max_rows=CHAT_RESULT_MAX_ROWS))
    table = next(r for r in results if r["step_id"] == "s01u_order_table")
    assert table["columns"] == ["field", "value_vn"]
    assert table["column_labels"] == ["Thông tin đơn (OMS)", "Giá trị"]
    assert table["title"] == "Thông tin đơn (OMS)" and table["row_count"] == 7
    assert [list(r) for r in table["rows"]] == [
        ["Trạng thái đơn", "Completed"], ["Giờ tạo", "03/11/2026 09:15:04"],
        ["Giờ xác nhận thu tiền (Bước 2)", "03/11/2026 09:19:02"],
        [FINISH_LABEL, "03/11/2026 09:19:02"],
        ["Giờ chốt đơn (không phải giờ hoàn tất)", "03/11/2026 09:15:04"],
        ["Người tạo", "NV000123"], ["Người sửa cuối", "chưa có"]]
    assert [r["step_id"] for r in results][:3] == ["s06b_result", "s07c_main_actions",
                                                   "s01u_order_table"]


def test_the_image_header_is_the_rows_of_the_order_table(runs):  # noqa: F811
    for anchor in (FULL, NO_LOG_ROWS, NO_STEP_2):
        run = runs[anchor]
        table = _records(run["outputs"]["s01u_order_table"]["rows_templated"])
        head = _records(run["outputs"]["s07d_evidence_head"]["rows_derived"])[0]
        assert head["order_head"] == " · ".join(f"{r['field']}: {r['value_vn']}" for r in table)


def test_an_online_order_without_step_two_says_chua_co_in_the_run(runs):  # noqa: F811
    table = _records(runs[NO_STEP_2]["outputs"]["s01u_order_table"]["rows_templated"])
    rows = {r["field"]: r["value_vn"] for r in table}
    assert rows["Giờ xác nhận thu tiền (Bước 2)"] == "chưa có"
    assert rows[FINISH_LABEL] == "chưa có"
    assert rows["Giờ tạo"] == "03/11/2026 10:00:30"


def test_an_unread_order_header_is_still_the_reason_not_a_table_of_blanks():
    head = _head([], [_oms_row(1, read_ok=0, note="chưa đọc được OMS (lý do X)")],
                 order_table=[{"field": "Đơn (OMS)", "value_vn": "chưa đọc được OMS (lý do X)"}])
    assert head["order_head"] == "chưa đọc được OMS (lý do X)"
    read = _head([], [_oms_row(1, "NV9", 1)], order_table=[
        {"field": "Trạng thái đơn", "value_vn": "Completed"}, {"field": "Giờ tạo", "value_vn": "t"}])
    assert read["order_head"] == "Trạng thái đơn: Completed · Giờ tạo: t"
    assert _head([], [_oms_row(1, "NV9", 1)])["order_head"] == (
        "đã đọc đơn, OMS không trả thông tin đơn")

