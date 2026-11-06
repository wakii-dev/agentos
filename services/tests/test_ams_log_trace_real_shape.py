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
    counted with the employees who viewed.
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

CTX = OpContext(expr=ExprEngine())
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


def _tag(rows: list[dict]) -> pd.DataFrame:
    params = _bound_steps()["s02t_rsa_order"]["params"]
    return _run(derive_column.execute(params, pd.DataFrame(rows), CTX))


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
    return {"id": f"mock-log-{i}", "ts": ts, "ts_sec": sec, "method": "GET", "path": "/v",
            "status": 200, "employee_code": "NV1", "direction": "inbound",
            "_join_status": "both", "is_user_action": True, "importance": "change", **kw}


def _shown(rows: list[dict], dedupe: int) -> dict:
    params = _bound_steps()["s07a_shown"]["params"]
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
    base = {"scope": "search", "log_rows": 4, "user_rows": 3, "main_rows": 0, "view_rows": 0,
            "expected_missing": 0}
    rules = _bound_steps()["s06_conclusion"]["params"]["rules"]
    out = partition(pd.DataFrame([{**base, **facts}]), rules, "exceptions", CTX.expr,
                    check_form="conditions")
    return out["check_id"].tolist()


def test_the_conclusion_counts_main_actions_from_the_one_definition():
    """#1873: log rows that are ALL catalog views concluded action_found with an empty list.
    s06 reads main_rows from s07a (the same ``cand`` the reply lists) — never a second
    predicate — and only views ⇒ no_action_in_log, saying what was there."""
    s06 = _bound_steps()["s06_conclusion"]
    assert s06["inputs"]["facts"][0]["main_rows"] == "${s07a_shown.rows_derived.0.main_rows || 0}"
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
            assert len(_conclude(user_rows=user, main_rows=main, view_rows=view,
                                 expected_missing=missing)) == 1
    reason = _bound_steps()["s06_conclusion"]["params"]["rules"]
    assert any("chỉ có lượt xem" in r["reason"] for r in reason if r["id"] == "no_action_in_log")


def _reason(**facts) -> str:
    rules = _bound_steps()["s06_conclusion"]["params"]["rules"]
    base = {"scope": "search", "log_rows": 4, "user_rows": 3, "main_rows": 0, "view_rows": 0,
            "expected_missing": 0, **facts}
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
    for sid in ("s02t_rsa_order", "s02t_rsa_ecom", "s02t_einvoice", "s02t_payment_gateway"):
        params = _bound_steps()[sid]["params"]
        out = _run(derive_column.execute(params, pd.DataFrame(rows), CTX))
        assert out["trace_id"].tolist() == ["c09abaca6095c1ddfe17388388b4ae6c", "", "t-9"], sid
        assert out["request_id"].tolist() == ["r-1", "", "r-9"], sid
        assert out["trace_key"].tolist() == ["/trace/c09abaca6095c1ddfe17388388b4ae6c",
                                             "/trace-unknown", "/trace/t-9"], sid
