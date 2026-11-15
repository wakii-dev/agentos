"""Pack ``ams-log-trace`` on REAL Log Center shapes (#1866, spec ams-log-trace-worker bản 2.4).

The first CI run on a real order exposed three generic gaps; pinned here, offline, on the
pack's own params and the real ops (each red when the property is broken):
  * every guard that asks "does this table have a row" stays EVALUABLE when the table
    crossed the boundary spilled (TableRef) or carries a missing cell (NaN) — the run used
    to fail GUARD_UNEVALUABLE (the fix is generic: ``specs/guard.py``, test_guard_table_values);
  * direction is derived from DATA: ``kind`` CoreService or an absolute URL ⇒ outbound
    (target_service = first host label, path = URL path), no method/path ⇒ other, else
    inbound; only inbound lines reach the catalog;
  * the reply lists only main actions (B 2026-11-06): the duplicate window is the limits
    table's ``dedupe_seconds`` (data), a catalog non-action is filtered, an error is kept;
  * #1873: the conclusion counts the SAME main actions (s07a ``main_rows``) — only views ⇒
    no_action_in_log, never action_found with an empty list;
  * #1875 (B 06/11 "chỉ log quan trọng"): a main action is decided by the catalog's
    ``importance`` (change / key_read), never by ``is_user_action`` alone — a view (even a
    read-only POST the catalog once called a user action, even an error) is never listed, only
    counted with the employees who viewed;
  * #1883: kind InternalException is the failure record of an inbound request (never a system
    row), a failed view is named in one sentence, a free-text kind stays ``other``, a source
    that logs no employee code is named, and an expected step with no log line is not a
    contradiction.
The golden cases real_shape_* / no_employee_code_* run the whole workflow on the mock.
"""
from __future__ import annotations

import asyncio
import re

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations._detect_partition import partition
from services.runtime.operations.base import OpContext
from services.runtime.perf.table_transport import TABLE_REF_KIND
from services.runtime.refs import FRAME_ENVELOPE_KIND
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.guard import eval_guard_strict
from services.tests.test_ams_log_trace_pack import _bound_steps, _tables

CTX = OpContext(expr=ExprEngine(),
                extra={"_blackboard": {"replacements": _tables()["log_record_kinds"]}})
#: a guard term "<step>.<table>.<n>" that is NOT followed by a field (a has-a-row test)
HAS_ROW = re.compile(r"\b(s\w+)\.(\w+)\.(\d+)\b(?!\.)")


def _run(coro):
    return asyncio.run(coro)


def _raise(msg: str, **_kw):
    return RuntimeError(msg)


def _table_guards() -> dict[str, str]:
    return {sid: s["guard"] for sid, s in _bound_steps().items()
            if s.get("guard") and HAS_ROW.search(s["guard"])}


def test_the_table_guards_are_the_ones_gating_the_log_rows():
    assert {"s03d_trace_ref", "s03e_trace_join", "s03f_rows", "s03g_rows", "s04_identify",
            "s04c_timeline", "s04b_log_summary", "s05_compare", "s05b_compare_summary"} \
        <= set(_table_guards())


@pytest.mark.parametrize("shape", ["spilled", "nan_cell"])
def test_every_has_a_row_guard_is_evaluable_on_real_size_tables(shape):
    for sid, guard in _table_guards().items():
        vars_ = {"s01b_scope": {"decisions": [{"check_id": "search"}]},
                 "expected_events": [{"process_step": 2}]}
        for step, table, _n in HAS_ROW.findall(guard):
            value = ({"__kind__": TABLE_REF_KIND, "uri": f"runs/r/spill/{step}/out.parquet",
                      "format": "parquet", "rows": 150, "columns": ["id"]}
                     if shape == "spilled" else
                     {"__kind__": FRAME_ENVELOPE_KIND, "columns": ["id", "employee_code"],
                      "records": [{"id": "mock-log-1", "employee_code": float("nan")}]})
            vars_.setdefault(step, {})[table] = value
        assert eval_guard_strict(guard, vars_, raise_with=_raise) is True, (sid, guard)


def _tag(rows: list[dict], source: str = "rsa_order") -> pd.DataFrame:
    """The ONE normalise step (wf 2.0.0, R-5): the source is a column of the row, set by the
    gather step (s02f_found / s02g_lines), never a step of its own."""
    params = _bound_steps()["s02t_rows"]["params"]
    return _run(derive_column.execute(params, pd.DataFrame([{**r, "source": source}
                                                            for r in rows]), CTX))


def test_direction_target_and_path_come_from_the_data():
    out = _tag([
        {"method": "GET", "path": "http://ict-oms-service/api/oms/order/X1?y=1"},
        {"method": "GET", "path": "/api/v1/x", "kind": "CoreService"},
        {"method": "POST", "path": "https://svc-a.ns.svc.cluster.local:8080/p/q"},
        {"method": None, "path": "", "kind": "InternalException"},
        {"method": "GET", "path": "/api/v1/order/X1?isReal=true", "kind": "NestLogger"},
    ])
    assert out["direction"].tolist() == ["outbound", "outbound", "outbound", "other", "inbound"]
    assert out["target_service"].tolist() == ["ict-oms-service", "", "svc-a", "", ""]
    assert out["path"].tolist() == ["/api/oms/order/X1", "/api/v1/x", "/p/q", "",
                                    "/api/v1/order/X1"]
    assert out["svc_path"].tolist() == ["", "", "", "", "/rsa_order/api/v1/order/X1"]
    # a field the source does not send is an empty cell, never a failed step
    assert out["employee_code"].tolist() == [""] * 5 and out["kind"].iloc[0] == ""


def test_only_an_inbound_line_with_an_employee_lends_it_to_its_trace():
    out = _tag([
        {"method": "GET", "path": "/a", "trace_id": "t-1", "employee_code": "NV1"},
        {"method": "GET", "path": "http://h/b", "trace_id": "t-1"},
        {"method": "GET", "path": "/c", "trace_id": "t 2", "employee_code": "NV2"},
        {"method": "GET", "path": "/d", "trace_id": "t-3"},
    ])
    assert out["trace_key"].tolist() == ["/trace/t-1", "/trace/t-1", "/trace-unknown",
                                         "/trace/t-3"]
    assert out["trace_ref"].tolist() == ["/trace/t-1", "/trace-none", "/trace-none",
                                         "/trace-none"]


def _row(i: int, ts: str, sec: int, **kw) -> dict:
    row = {"id": f"mock-log-{i}", "ts": ts, "ts_utc": ts, "ts_sec": sec, "method": "GET",
           "path": "/v", "status": 200, "employee_code": "NV1", "direction": "inbound",
           "_join_status": "both", "is_user_action": True, "importance": "change",
           "error_message": "", **kw}
    return {"listed_action": f"{row['method']} {row['path']}", **row}


def _shown(rows: list[dict], dedupe: int) -> dict:
    params = _bound_steps()["s07a_derive"]["params"]
    frame = pd.DataFrame([{"actions": rows, "limits": [{"dedupe_seconds": dedupe}]}])
    return _run(derive_column.execute(params, frame, CTX)).iloc[0].to_dict()


def test_the_reply_keeps_main_actions_and_the_window_is_data():
    assert _tables()["log_trace_limits"][0]["dedupe_seconds"] == 10
    rows = [_row(1, "2026-11-03T03:00:00.000Z", 100),
            _row(2, "2026-11-03T03:00:03.000Z", 103),                    # same view, 3 s later
            _row(3, "2026-11-03T03:00:04.000Z", 104, is_user_action=False,
                 importance="system"),                                   # machine record
            _row(4, "2026-11-03T03:00:05.000Z", 105, is_user_action=False, importance="system",
                 status=500),
            _row(5, "2026-11-03T03:00:06.000Z", 106, direction="outbound"),
            _row(6, "2026-11-03T03:00:07.000Z", 107, method=""),
            _row(7, "2026-11-03T03:00:08.000Z", 108, _join_status="left_only", path="/w")]
    got = _shown(rows, 10)
    assert [r["id"] for r in got["shown"]] == ["mock-log-1", "mock-log-4", "mock-log-7"]
    assert (got["filtered"], got["duplicates"]) == (4, 1)
    got = _shown(rows, 0)  # the window is the table's number, not code
    assert [r["id"] for r in got["shown"]] == ["mock-log-1", "mock-log-2", "mock-log-4",
                                               "mock-log-7"]


def _conclude(**facts) -> list[str]:
    base = {"all_unavailable": 0, "scope": "search", "log_rows": 4, "user_rows": 3, "main_rows": 0, "view_rows": 0,
            "system_key_rows": 0, "expected_missing": 0, "contradicted_expected": 0,
            "unlike_type_expected": 0, "unverifiable_expected": 0,
            "incomplete_parts": 0, "window_exact": 1, "head_expired": 0}
    rules = _bound_steps()["s06_conclusion"]["params"]["rules"]
    out = partition(pd.DataFrame([{**base, **facts}]), rules, "exceptions", CTX.expr,
                    check_form="conditions")
    return out["check_id"].tolist()


def test_the_conclusion_counts_main_actions_from_the_one_definition():
    """#1873: log rows that are ALL catalog views concluded action_found with an empty list.
    s06 reads main_rows from s07a (the same ``cand`` the reply lists) — never a second
    predicate — and only views ⇒ no_action_in_log, saying what was there."""
    s06 = _bound_steps()["s06_conclusion"]
    assert s06["inputs"]["facts"][0]["main_rows"] == "${s07a_shown.rows_templated.0.main_rows || 0}"
    assert "s07a_shown" in s06["depends_on"]
    views = [_row(1, "2026-11-03T03:00:00.000Z", 100, is_user_action=False, importance="view"),
             _row(2, "2026-11-03T03:30:00.000Z", 1900, is_user_action=False, importance="view")]
    got = _shown(views, 10)
    assert (got["main_rows"], got["shown"]) == (0, [])
    assert _conclude(main_rows=got["main_rows"], view_rows=got["view_rows"]) == \
        ["no_action_in_log"]
    got = _shown(views + [_row(3, "2026-11-03T03:40:00.000Z", 2500)], 10)
    assert got["main_rows"] == 1 and _conclude(main_rows=got["main_rows"]) == ["action_found"]
    # every fact combination yields exactly ONE conclusion (the rules never overlap)
    for user, main, missing in [(0, 0, 0), (0, 0, 1), (3, 0, 0), (3, 0, 1), (3, 2, 0),
                                (3, 2, 1)]:
        for view in (0, 2):
            # #1878: a missing expected event is either contradicted or unverifiable
            # #1883: ... or its step has no log line at all (absent)
            for contradicted, unverifiable in sorted({(0, 0), (0, missing), (missing, 0),
                                                      (missing, missing)}):
                assert len(_conclude(user_rows=user, main_rows=main, view_rows=view,
                                     expected_missing=missing,
                                     contradicted_expected=contradicted,
                                     unverifiable_expected=unverifiable)) == 1
    reason = _bound_steps()["s06_conclusion"]["params"]["rules"]
    assert any("chỉ có lượt xem" in r["reason"] for r in reason if r["id"] == "no_action_in_log")


def _reason(**facts) -> str:
    rules = _bound_steps()["s06_conclusion"]["params"]["rules"]
    base = {"all_unavailable": 0, "scope": "search", "log_rows": 4, "user_rows": 3, "main_rows": 0, "view_rows": 0,
            "system_key_rows": 0, "expected_missing": 0, "contradicted_expected": 0,
            "unlike_type_expected": 0, "unverifiable_expected": 0,
            "incomplete_parts": 0, "window_exact": 1, "head_expired": 0, **facts}
    out = partition(pd.DataFrame([base]), rules, "exceptions", CTX.expr, check_form="conditions")
    return out["reason"].iloc[0]


def test_a_view_is_never_a_main_action_whatever_else_the_row_says():
    """#1875: the reply's main actions follow the catalog ``importance`` — a view that the
    catalog still flags is_user_action (read-only POST check-bill), a view answered 500, a plain
    order view: none is listed; each is counted once in view_rows with its employee. A
    key_read and a change are listed; an unidentified line stays listed (labelling queue).
    Red when s07a goes back to ``is_user_action``."""
    rows = [_row(1, "2026-11-03T03:00:00.000Z", 100, importance="view", is_user_action=False),
            _row(2, "2026-11-03T03:01:00.000Z", 160, importance="view", path="/bill"),
            _row(3, "2026-11-03T03:02:00.000Z", 220, importance="view", path="/x", status=500,
                 employee_code="NV2"),
            _row(4, "2026-11-03T03:03:00.000Z", 280, importance="key_read", path="/resume"),
            _row(5, "2026-11-03T03:04:00.000Z", 340, path="/cancel"),
            _row(6, "2026-11-03T03:05:00.000Z", 400, importance="", _join_status="left_only",
                 path="/new")]
    got = _shown(rows, 10)
    assert [r["id"] for r in got["shown"]] == ["mock-log-4", "mock-log-5", "mock-log-6"]
    assert (got["main_rows"], got["view_rows"], got["view_employees"]) == (3, 3, "NV1, NV2")
    assert got["filtered"] == 3 and got["duplicates"] == 0


def test_a_saved_row_without_importance_falls_back_to_the_old_flag():
    """A timeline saved by 1.4.0 has no importance cell: it is judged by is_user_action (the
    rule it was saved under) — never silently dropped from the reply."""
    rows = [_row(1, "2026-11-03T03:00:00.000Z", 100, importance=""),
            _row(2, "2026-11-03T03:01:00.000Z", 160, importance="", is_user_action=False,
                 path="/v2")]
    got = _shown(rows, 10)
    assert [r["id"] for r in got["shown"]] == ["mock-log-1"] and got["view_rows"] == 0


def test_no_main_action_says_whether_views_or_only_machine_records():
    assert "chỉ có lượt xem/tra cứu" in _reason(view_rows=2)
    assert "chỉ có dòng hệ thống tự ghi nhận" in _reason(view_rows=0)


def test_a_multi_valued_trace_or_request_id_collapses_to_its_first_value():
    """#1876: .NET Serilog sources (payment-gateway, einvoice) log ``fields.TraceId`` /
    ``RequestId`` as an ARRAY of strings; aegis passes it through. Every s02t normalise step
    keeps ONE text (the first non-blank element) so the trace join and dedupe keep working —
    never the Python repr ``"['c09…']"`` (which silently fell to /trace-unknown)."""
    rows = [{"method": "POST", "path": "/api/PaymentGateway/core/payment-request",
             "trace_id": ["c09abaca6095c1ddfe17388388b4ae6c"], "request_id": ["", "r-1", "r-2"],
             "employee_code": "NV1"},
            {"method": "GET", "path": "/x", "trace_id": [], "request_id": None},
            {"method": "GET", "path": "/y", "trace_id": "t-9", "request_id": "r-9"}]
    for sid in ("rsa_order", "rsa_ecom", "einvoice", "payment_gateway"):
        out = _tag(rows, sid)
        assert out["trace_id"].tolist() == ["c09abaca6095c1ddfe17388388b4ae6c", "", "t-9"], sid
        assert out["request_id"].tolist() == ["r-1", "", "r-9"], sid
        assert out["trace_key"].tolist() == ["/trace/c09abaca6095c1ddfe17388388b4ae6c",
                                             "/trace-unknown", "/trace/t-9"], sid


def _tag_with(rows: list[dict], kinds: list[dict]) -> pd.DataFrame:
    params = _bound_steps()["s02t_rows"]["params"]
    ctx = OpContext(expr=ExprEngine(), extra={"_blackboard": {"replacements": kinds}})
    frame = pd.DataFrame([{**r, "source": "rsa_ecom"} for r in rows])
    return _run(derive_column.execute(params, frame, ctx))


def test_a_non_http_record_is_system_by_the_kinds_table():
    """#1878 (run_8aa06112e1d44416): rsa-ecom logs Redis cache records (kind REDIS, method
    SET / GET, path 'REDIS - SET - …'); they reached the reply as "thao tác chưa định danh".
    Which logger kinds / methods are HTTP is the DATA table log_record_kinds: a line whose
    method or kind is not in it is ``system`` (never sent to the catalog, never a user action);
    a missing kind keeps the old path rule. Red when s02t loses the table rule, and the table
    really decides: drop the NestLogger row ⇒ a NestLogger line becomes system too."""
    redis = "REDIS - SET - undefinedNOTI_PHONE_ORDER_AT_SHOP:00000TEST00000009"
    rows = [{"method": "SET", "path": redis, "kind": "REDIS"},
            {"method": "GET", "path": redis.replace("SET", "GET"), "kind": "REDIS"},
            {"method": "POST", "path": "/api/v1/order", "kind": "NestLogger"},
            {"method": "GET", "path": "/api/v1/order-online?orderCode=X1"},
            {"method": "GET", "path": "/api/v1/x", "kind": "CoreService"},
            {"method": "GET", "path": "/api/v1/y", "kind": "SomeNewLogger"},
            {"method": None, "path": "", "kind": "InternalException"}]
    kinds = _tables()["log_record_kinds"]
    out = _tag_with(rows, kinds)
    assert out["direction"].tolist() == ["system", "system", "inbound", "inbound", "outbound",
                                         "system", "other"]
    assert out["svc_path"].tolist() == ["", "", "/rsa_ecom/api/v1/order",
                                        "/rsa_ecom/api/v1/order-online", "", "", ""]
    assert set(out.loc[out["direction"] == "system", "trace_ref"]) == {"/trace-none"}
    no_nest = [k for k in kinds if k["record_type"] != "kind:NestLogger"]
    assert _tag_with(rows, no_nest)["direction"].tolist()[2] == "system"
    roles = {k["record_type"]: k["role"] for k in kinds}
    assert {r for r, v in roles.items() if v == "http_method"} == {
        f"method:{m}" for m in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")}


def _identity(expected: list[dict], log: list[dict]) -> dict:
    params = _bound_steps()["s05c_identity"]["params"]
    frame = pd.DataFrame([{"expected": {"records": expected}, "log": {"records": log},
                           "identity": _tables()["log_source_identity"]}])
    return _run(derive_column.execute(params, frame, CTX)).iloc[0].to_dict()


def _log(step, employee, **kw) -> dict:
    return {"process_step": step, "employee_code": employee, "direction": "inbound",
            "_join_status": "both", "employee_id_type": "order_employee_code", **kw}


def test_a_missing_expected_event_is_contradicted_only_on_positive_evidence():
    """#1878 + #1883: claim_contradicted needs a line of the step that carries an employee code
    (someone else, or the same one outside the time window). A step only on a line WITHOUT a
    code (rsa-ecom on CI) ⇒ unverifiable; NO identified inbound line of the step ⇒ absent, which
    is not evidence that someone else did it. Steps compare as text (1 == 1.0 after a frame)."""
    missing = [{"_match": "missing_right", "process_step": 1, "employee_code": "NV1"},
               {"_match": "missing_right", "process_step": 2, "employee_code": "NV1"},
               {"_match": "missing_right", "process_step": 4, "employee_code": "NV1"},
               {"_match": "missing_right", "process_step": 5, "employee_code": "NV1"},
               {"_match": "missing_left", "process_step": 1.0, "employee_code": ""}]
    log = [_log(1.0, ""), _log(2.0, "NV2"), _log(None, ""),
           _log(4.0, "", direction="system"), _log(4.0, "", _join_status="left_only")]
    got = _identity(missing, log)
    assert (got["unverifiable_expected"], got["contradicted_expected"],
            got["absent_expected"]) == (1, 1, 2)
    assert got["anonymous_steps"] == ["1"] and got["attributed_steps"] == ["2"]
    got = _identity(missing[:1], [_log(1.0, ""), _log(1.0, "NV9")])
    assert (got["unverifiable_expected"], got["contradicted_expected"],
            got["absent_expected"]) == (1, 0, 0)


def test_a_code_of_another_type_is_unverifiable_and_each_side_is_named():
    """#1923: a step whose line carries a code of another identity type (or of no declared type,
    a table saved by an older version) is unverifiable, never contradicted; a mix on one step is
    unverifiable too. side_text names both sides. Red when s05c ignores employee_id_type."""
    missing = [{"_match": "missing_right", "process_step": 1, "employee_code": "E1"},
               {"_match": "missing_right", "process_step": 2, "employee_code": "E2"},
               {"_match": "missing_right", "process_step": 3, "employee_code": "E3"},
               {"_match": "missing_right", "process_step": 4, "employee_code": "E4"}]
    inside = {"employee_id_type": "token_inside_id", "employee_id_label": "ID Inside",
              "action_vi": "Đặt đơn"}
    log = [_log(1.0, "L1", **inside), _log(1.0, "L1", **inside),
           _log(2.0, "L2", employee_id_type="", employee_id_label=""),
           _log(3.0, "L3", employee_id_label="mã NV", action_vi="Huỷ"),
           _log(4.0, "L4", employee_id_label="mã NV"), _log(4.0, "L5", **inside)]
    got = _identity(missing, log)
    assert (got["unverifiable_expected"], got["unlike_type_expected"],
            got["contradicted_expected"], got["absent_expected"]) == (3, 3, 1, 0)
    assert got["attributed_steps"] == ["3", "4"] and got["unlike_steps"] == ["1", "2", "4"]
    text = got["side_text"]
    assert text.startswith("Bước 1 (Đặt đơn): dữ liệu đơn ghi mã NV trên đơn E1; log ghi ID Inside L1")
    assert "Bước 2 (): dữ liệu đơn ghi mã NV trên đơn E2; log ghi mã chưa rõ loại L2" in text
    assert "Bước 3 (Huỷ): dữ liệu đơn ghi mã NV trên đơn E3; log ghi mã NV L3" in text


def test_two_code_types_conclude_unverifiable_with_their_own_reason():
    """#1923: one conclusion per fact combination; the sentence says the code types differ."""
    assert _conclude(main_rows=1, expected_missing=1, unverifiable_expected=1,
                     unlike_type_expected=1) == ["employee_unverifiable"]
    assert "hai loại mã khác nhau" in _reason(expected_missing=1, unverifiable_expected=1,
                                              unlike_type_expected=1)
    assert "nguồn log không ghi mã NV" in _reason(expected_missing=1, unverifiable_expected=1)
    assert _conclude(main_rows=1, expected_missing=2, unverifiable_expected=1,
                     unlike_type_expected=1, contradicted_expected=1) == ["claim_contradicted"]


def test_unverifiable_identity_never_concludes_a_contradiction():
    """#1878: the conclusion of run_8aa06112e1d44416 (expected_missing 2, no employee code
    on the step's lines) is employee_unverifiable — a resolvable "không đủ dữ liệu", never
    claim_contradicted; one verifiable miss keeps the contradiction (never hidden)."""
    assert _conclude(main_rows=1, expected_missing=2, unverifiable_expected=2) == \
        ["employee_unverifiable"]
    assert "Không đủ dữ liệu để đối chiếu người thao tác" in _reason(
        expected_missing=2, unverifiable_expected=2)
    assert _conclude(main_rows=1, expected_missing=2, unverifiable_expected=1,
                     contradicted_expected=1) == ["claim_contradicted"]
    assert _conclude(user_rows=0, main_rows=0, expected_missing=2,
                     unverifiable_expected=2) == ["no_action_in_log"]


def test_the_conclusion_priority_is_explicit():
    """#1883 (run_5fe75e34a69c47e0: step 1 without an employee code + step 5 with no line):
    claim_contradicted > employee_unverifiable > expected_not_in_log, and the rules stay in
    that order in the table."""
    assert _conclude(main_rows=1, expected_missing=3, contradicted_expected=1,
                     unverifiable_expected=1) == ["claim_contradicted"]
    assert _conclude(main_rows=1, expected_missing=2, unverifiable_expected=1) == \
        ["employee_unverifiable"]
    assert _conclude(main_rows=1, expected_missing=1) == ["expected_not_in_log"]
    assert _conclude(user_rows=0, main_rows=0, expected_missing=1) == ["no_action_in_log"]
    ids = [r["id"] for r in _bound_steps()["s06_conclusion"]["params"]["rules"]]
    assert ids.index("claim_contradicted") < ids.index("employee_unverifiable") < \
        ids.index("expected_not_in_log") < ids.index("action_found")
    assert "chưa đủ căn cứ kết luận mâu thuẫn" in _reason(main_rows=1, expected_missing=1)
    assert "ghi mã NV khác" in _reason(main_rows=1, expected_missing=1, contradicted_expected=1)


FAILED_ROW = {"method": "GET", "path": "/api/v1/deposit-cancel/get-for-ecom/X1", "status": 400,
              "kind": "InternalException", "trace_id": "t-1"}


def test_internal_exception_is_the_failure_of_an_inbound_request():
    """#1883 (run_375eba3840d946b9, regression from #1878): the row went to ``system``, so the
    reply said "lỗi: 0". The table's http_failure role keeps it inbound and sent to the catalog.
    It lends no employee to its trace: a trace crosses services, and a second inbound row with a
    code would make the trace join ambiguous for every other row. Red when the table row or the
    s02t rule is removed."""
    kinds = _tables()["log_record_kinds"]
    out = _tag_with([dict(FAILED_ROW, employee_code="NV1")], kinds)
    assert out["direction"].tolist() == ["inbound"]
    assert out["svc_path"].tolist() == ["/rsa_ecom/api/v1/deposit-cancel/get-for-ecom/X1"]
    assert out["trace_ref"].tolist() == ["/trace-none"]
    no_row = [k for k in kinds if k["record_type"] != "kind:InternalException"]
    assert _tag_with([FAILED_ROW], no_row)["direction"].tolist() == ["system"]


def test_free_text_kinds_without_a_method_stay_other():
    """Real docs: a logger message lands in ``kind`` with no method ("COD Enought stock: …",
    "log noti hot …"), and 4 rsa_order rows have a status but no method. All are ``other``:
    out of the main actions, out of the error count (error_row needs inbound)."""
    rows = [{"method": None, "path": "", "kind": "COD Enought stock: X1"},
            {"method": None, "path": "log/cod-noti-hot/X1", "kind": "log noti hot X1"},
            {"method": None, "path": "", "status": 200,
             "kind": "OrderButtonService resolveButtonsByOrder ctx"},
            {"method": None, "path": "", "status": 400, "kind": "free text"},
            {"method": "GET", "path": "/x", "status": 400, "kind": "free text"}]
    out = _tag_with(rows, _tables()["log_record_kinds"])
    assert out["direction"].tolist() == ["other", "other", "other", "other", "system"]
    checks = _bound_steps()["s04b_log_summary"]["params"]["checks"]
    error = next(c for c in checks if c["id"] == "error_row")
    assert {"column": "direction", "op": "==", "value": "inbound"} in error["conditions"]


def test_a_failed_request_reaches_the_reply_whatever_the_catalog_says():
    """#1883: unidentified or change ⇒ a listed action; view ⇒ still not a main action (#1875)
    but named once in failed_views, a repeated failure collapsed."""
    rows = [_row(1, "2026-11-03T03:00:00.000Z", 100, importance="", _join_status="left_only",
                 status=400, kind="InternalException", path="/get-for-ecom/X1"),
            _row(2, "2026-11-03T03:01:00.000Z", 160, status=400, path="/cancel"),
            _row(3, "2026-11-03T03:02:00.000Z", 220, importance="view", status=400, path="/v"),
            _row(4, "2026-11-03T03:03:00.000Z", 280, importance="view", status=400, path="/v"),
            _row(5, "2026-11-03T03:04:00.000Z", 340, importance="view", path="/ok")]
    got = _shown(rows, 10)
    assert [r["id"] for r in got["shown"]] == ["mock-log-1", "mock-log-2"]
    assert got["failed_views"] == "GET /v · HTTP 400 · log mock-log-3 · ❌ chưa lấy được câu lỗi"
    assert (got["main_rows"], got["view_rows"]) == (2, 3)


def test_a_failed_request_with_a_sibling_line_is_listed_once():
    """Source: the NestJS interceptor logs NestLogger on success only and the exception filter
    logs InternalException, so a failed request has one line. Were a sibling ever logged with the
    same method, path, employee and status, the existing dedupe window lists it once."""
    rows = [_row(1, "2026-11-03T03:00:00.000Z", 100, status=400, kind="NestLogger"),
            _row(2, "2026-11-03T03:00:00.000Z", 100, status=400, kind="InternalException")]
    got = _shown(rows, 10)
    assert [r["id"] for r in got["shown"]] == ["mock-log-1"] and got["duplicates"] == 1


def test_a_source_that_logs_no_employee_code_is_named():
    """rsa-ecom logs insideId on 0 of 64 real rows. Named from the rows, not hardcoded: a source
    with a code of its own, or only machine rows, or a code lent by the trace, is told apart."""
    rows = [_row(1, "2026-11-03T03:00:00.000Z", 100, employee_code="", log_source="rsa_ecom"),
            _row(2, "2026-11-03T03:01:00.000Z", 160, employee_code="NV1", employee_from="trace",
                 log_source="rsa_ecom"),
            _row(3, "2026-11-03T03:02:00.000Z", 220, employee_from="log",
                 log_source="rsa_order"),
            _row(4, "2026-11-03T03:03:00.000Z", 280, employee_code="", importance="system",
                 log_source="einvoice")]
    assert _shown(rows, 10)["no_employee_sources"] == "rsa_ecom"
