"""Pack ``ams-log-trace`` #1899 / #1897 — a real order had rsa_ecom 261, rsa_order 166,
payment_gateway 104 rows; each source read 100 (oldest first), the pack never read ``total``, so
the newest actions vanished in silence; the requester's own reads filled the view count; the
pairwise dedupe failed past ~70 candidates. Offline on the pack's own params and the real ops;
synthetic codes. Each test is red when its property is broken (spec §Reviewer Log Pass 9)."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest
import simpleeval

from services.runtime.activities.handoff import _utc_text
from services.runtime.operations import derive_column, path_template_lookup
from services.runtime.operations._detect_partition import partition
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import MAX_EXPRESSION_LENGTH, ExprEngine
from services.tests.test_ams_log_trace_pack import _bound_steps, _tables

ROOT = Path(__file__).resolve().parents[2]
CTX = OpContext(expr=ExprEngine())
SOURCES = 4
START = "2026-11-03T03:00:00.000000Z"


def _run(coro):
    return asyncio.run(coro)


def _row(i: int, **kw) -> dict:
    sec = 1000 + i * 60
    base = {"id": f"mock-log-{i}", "ts": f"2026-11-03T02:{i % 60:02d}:00.000Z", "ts_sec": sec,
            "method": "GET", "path": f"/v/{i}", "status": 200, "employee_code": "NV1",
            "direction": "inbound", "_join_status": "both", "is_user_action": True,
            "importance": "change", "log_source": "rsa_order", "source_total": "1"}
    return {**base, **kw}


def _s07a(rows: list[dict], started_at=None, dedupe: int = 10) -> dict:
    params = _bound_steps()["s07a_derive"]["params"]
    frame = pd.DataFrame([{"actions": rows, "limits": [{"dedupe_seconds": dedupe}],
                           "started_at": started_at}])
    return _run(derive_column.execute(params, frame, CTX)).iloc[0].to_dict()


def _reply(got: dict, **over) -> str:
    params = _bound_steps()["s07_reply"]["params"]
    row = {"anchor": "00000TEST00000001", "conclusion": "x", "reason": "r", "log_rows": 1,
           "outbound_rows": 0, "other_rows": 0, "employee_rows": 1, "unidentified": 0, "errors": 0,
           "actions": got["shown"], "win_from": "a", "win_to": "b", "scope": "search",
           "saved_run_id": None, "saved_at": None, "filtered": got["filtered"],
           "duplicates": got["duplicates"], "view_rows": got["view_rows"],
           "view_employees": got["view_employees"], "system_rows": 0, "system_kinds": "",
           "unverifiable_expected": 0, "absent_expected": 0, "failed_views": "",
           "no_employee_sources": "", "own_view_rows": got["own_view_rows"],
           "investigators": got["investigators"], "truncated_sources": got["truncated_sources"],
           "unknown_total_sources": got["unknown_total_sources"], **over}
    return _run(derive_column.execute(params, pd.DataFrame([row]), CTX))["reply"].iloc[0]


def _conclude(**facts) -> list[str]:
    base = {"scope": "search", "log_rows": 4, "user_rows": 3, "main_rows": 0, "view_rows": 0,
            "expected_missing": 0, "contradicted_expected": 0, "unverifiable_expected": 0,
            "unread_rows": 0, **facts}
    rules = _bound_steps()["s06_conclusion"]["params"]["rules"]
    out = partition(pd.DataFrame([base]), rules, "exceptions", CTX.expr,
                    check_form="conditions")
    return out["check_id"].tolist()


# --- A. completeness --------------------------------------------------------------------------

def test_a_cut_source_is_counted_per_source_and_named_in_the_reply():
    rows = [_row(i, log_source="rsa_ecom", source_total="261", importance="view")
            for i in range(100)]
    rows += [_row(200 + i, log_source="rsa_order", source_total="166", importance="view")
             for i in range(100)]
    rows += [_row(300, log_source="einvoice", source_total="1", importance="view")]
    got = _s07a(rows)
    assert got["unread_rows"] == 161 + 66
    assert got["truncated_sources"] == ("nguồn rsa_ecom còn 161 dòng chưa đọc (đã đọc 100/261); "
                                        "nguồn rsa_order còn 66 dòng chưa đọc (đã đọc 100/166)")
    reply = _reply(got)
    assert "Chưa đọc hết log: nguồn rsa_ecom còn 161 dòng chưa đọc" in reply
    assert "phần chưa đọc là các dòng mới nhất" in reply


def test_a_fully_read_source_says_nothing():
    got = _s07a([_row(1, source_total="1")])
    assert (got["unread_rows"], got["truncated_sources"]) == (0, "")
    assert "Chưa đọc hết" not in _reply(got)


def test_a_table_saved_without_totals_says_it_cannot_tell():
    """A timeline saved by wf 1.7.x has no source_total: unknown is stated, never 'complete'."""
    rows = [{k: v for k, v in _row(1).items() if k != "source_total"}]
    got = _s07a(rows)
    assert (got["unread_rows"], got["unknown_total_sources"]) == (0, "rsa_order")
    assert "Không rõ tổng số dòng của nguồn rsa_order" in _reply(got)


@pytest.mark.parametrize("facts", [
    {"main_rows": 0, "view_rows": 3},                       # was no_action_in_log (only views)
    {"main_rows": 0, "view_rows": 0},                       # was no_action_in_log (machine rows)
    {"main_rows": 0, "user_rows": 0},                       # was no_action_in_log (no user row)
    {"main_rows": 1, "expected_missing": 1},                # was expected_not_in_log
    {"main_rows": 1, "expected_missing": 1, "unverifiable_expected": 1},
    {"main_rows": 1, "expected_missing": 1, "contradicted_expected": 1},
])
def test_an_absence_is_never_concluded_while_rows_are_unread(facts):
    assert _conclude(unread_rows=5, **facts) == ["log_incomplete"]
    assert _conclude(unread_rows=0, **facts) != ["log_incomplete"]


def test_a_found_action_stays_found_while_rows_are_unread():
    """A positive finding does not depend on the unread rows; the reply states the cut."""
    assert _conclude(main_rows=2, unread_rows=5) == ["action_found"]


def test_every_fact_combination_yields_one_conclusion_with_unread_rows():
    for unread in (0, 5):
        for main in (0, 2):
            for missing in (0, 1):
                got = _conclude(unread_rows=unread, main_rows=main, expected_missing=missing)
                assert len(got) == 1, (unread, main, missing, got)


def test_the_totals_reach_the_timeline_and_the_saved_table_keeps_them():
    steps = _bound_steps()
    rows = steps["s02z_totals"]["inputs"]["rows"]
    assert {r["record"]: r["total"] for r in rows} == {
        s: "${s02_%s.total || null}" % s
        for s in ("rsa_order", "rsa_ecom", "einvoice", "payment_gateway")}
    assert steps["s04c_timeline"]["inputs"]["replacements"] == "${s02z_totals.rows_derived}"
    assert steps["s04c_timeline"]["skill_ref"] == {"skill_id": "column_derive",
                                                   "version": "1.1.0"}
    for name in ("unread_rows", "truncated_sources", "own_view_rows", "unknown_total_sources"):
        assert name in steps["s07a_shown"]["params"]["columns"]


def test_a_source_whose_total_is_missing_is_blank_on_the_timeline_not_a_failed_step():
    """The contract's total is nullable: a null total travels as unknown, never 0 or a crash."""
    steps = _bound_steps()
    table = _run(derive_column.execute(
        steps["s02z_totals"]["params"],
        pd.DataFrame([{"record": "rsa_order", "total": None},
                      {"record": "rsa_ecom", "total": 261}]), CTX))
    ctx = OpContext(expr=ExprEngine(), extra={"_blackboard": {
        "replacements": table.to_dict("records")}})
    rows = [{"ts": "2026-11-03T02:00:00.000Z", "log_source": "rsa_order"},
            {"ts": "2026-11-03T02:00:00.000Z", "log_source": "rsa_ecom"}]
    out = _run(derive_column.execute(steps["s04c_timeline"]["params"], pd.DataFrame(rows), ctx))
    assert out["source_total"].tolist() == ["", "261"]


def test_page_size_stays_inside_the_contract_and_the_expression_ceiling():
    """page_size is data, so its limits are pinned: the tool's maximum, and the ceiling of a
    single expression (s07a holds two loops over the rows at worst)."""
    page = _tables()["log_trace_limits"][0]["page_size"]
    fx = json.loads((ROOT / "tools/mcp_mock/fixtures/ict-log-read.json").read_text("utf-8"))
    for tool in fx["tools"]:
        assert tool["input_schema"]["properties"]["size"]["maximum"] >= page
    assert page * SOURCES * 2 <= simpleeval.MAX_COMPREHENSION_LENGTH


# --- B. self-noise ----------------------------------------------------------------------------

def _noise() -> list[dict]:
    view = {"importance": "view", "is_user_action": False}
    return [_row(0, employee_code="NV-OTHER", ts="2026-11-03T01:00:00.000Z", **view),
            _row(1, employee_code="NV-ME", ts="2026-11-03T02:00:00.000Z", **view),  # earlier run
            _row(2, employee_code="NV-ME", ts="2026-11-03T03:00:01.000Z", **view),  # this run
            _row(3, employee_code="NV-ME", ts="2026-11-03T03:00:02.000Z", **view),
            _row(4, employee_code="NV-ME", ts="2026-11-03T03:30:00.000Z"),          # a change
            _row(5, employee_code="NV-ME", ts="2026-11-03T01:30:00.000Z", path="/key",
                 importance="key_read")]


def test_the_investigators_views_are_marked_and_their_change_stays_listed():
    got = _s07a(_noise(), started_at=START)
    assert got["investigators"] == ["NV-ME"] and got["own_view_rows"] == 3
    assert got["view_employees"] == "NV-OTHER" and got["view_rows"] == 4
    assert [r["id"] for r in got["shown"]] == ["mock-log-5", "mock-log-4"]
    assert got["main_rows"] == 2
    reply = _reply(got)
    assert "có 3 lượt của mã NV NV-ME, người đang tra" in reply
    assert "lượt xem/tra cứu: 4 của NV-OTHER;" in reply


def test_a_run_not_handed_off_marks_nobody():
    """No start time (a run started by hand reads no order) ⇒ nothing is told apart: '' would
    compare lower than every timestamp and mark everyone."""
    for started in (None, ""):
        got = _s07a(_noise(), started_at=started)
        assert got["investigators"] == [] and got["own_view_rows"] == 0
        assert got["view_employees"] == "NV-ME, NV-OTHER"
        assert "người đang tra" not in _reply(got)


def test_only_a_view_identifies_the_investigator():
    """Someone who CHANGED the order after the start is not told apart as an investigator."""
    rows = [_row(1, employee_code="NV-X", ts="2026-11-03T03:30:00.000Z")]
    assert _s07a(rows, started_at=START)["investigators"] == []


def test_the_handoff_stamps_the_start_in_the_log_time_shape():
    moment = datetime(2026, 11, 3, 10, 0, 1, 5, tzinfo=timezone(timedelta(hours=7)))
    assert _utc_text(moment) == "2026-11-03T03:00:01.000005Z"
    assert _utc_text(None) is None and _utc_text("2026-11-03") is None
    assert _utc_text(moment) < "2026-11-03T03:00:02.000Z"


# --- C. size ----------------------------------------------------------------------------------

def _candidates(n: int) -> list[dict]:
    return [_row(i, _join_status="left_only", importance="", path="/same",
                 ts_sec=1000 + i * 100, ts=f"2026-11-03T{i // 3600:02d}:{i // 60 % 60:02d}:"
                                           f"{i % 60:02d}.000Z") for i in range(n)]


def test_300_candidates_dedupe():
    """run_480c4d508fef460c: 'shown' failed past ~70 candidates (#1897)."""
    got = _s07a(_candidates(300))
    assert got["main_rows"] == 300 and len(got["shown"]) == 300 and got["duplicates"] == 0
    near = _candidates(300)
    for i, row in enumerate(near):
        row["ts_sec"] = 1000 + i
    assert len(_s07a(near)["shown"]) == 1


def test_the_whole_budget_of_rows_goes_through_s07a():
    """inb used to fail at ~1666 rows; 4 sources × page_size is now the most a run can read."""
    page = _tables()["log_trace_limits"][0]["page_size"]
    rows = [_row(i, importance="view", ts_sec=1000 + i, source_total=str(page * SOURCES))
            for i in range(page * SOURCES)]
    got = _s07a(rows)
    assert (got["view_rows"], got["unread_rows"], got["truncated_sources"]) == (
        page * SOURCES, 0, "")


def test_every_expression_of_the_touched_steps_fits_the_engine():
    for sid in ("s02z_totals", "s04c_timeline", "s07a_derive", "s07_reply"):
        for spec in _bound_steps()[sid]["params"]["derivations"]:
            assert len(spec.get("expr", "")) <= MAX_EXPRESSION_LENGTH, (sid, spec["as"])


# --- D. catalog -------------------------------------------------------------------------------

def _identify(rows: list[dict]) -> pd.DataFrame:
    catalog = _run(derive_column.execute(
        _bound_steps()["s02c_catalog"]["params"], pd.DataFrame(_tables()["log_action_catalog"]),
        CTX))
    params = _bound_steps()["s04_identify"]["params"]
    return _run(path_template_lookup.execute(params, [pd.DataFrame(rows), catalog], CTX))


@pytest.mark.parametrize(("method", "path", "importance"), [
    ("POST", "/payment_gateway/api/PaymentGateway/core/get-list-redis", "view"),
    ("GET", "/payment_gateway/api/PaymentGateway/core/es-history", "view"),
    ("GET", "/payment_gateway/api/paymentGateway/core/es-history", "view"),  # the log's own case
    ("GET", "/payment_gateway/ict-oms-service/api/oms/es/get-by-orderCode", "view"),
    ("POST", "/payment_gateway/api/PaymentGateway/core/deposit/deposit-all", "change"),
])
def test_the_payment_gateway_paths_of_the_real_order_are_identified(method, path, importance):
    out = _identify([{"method": method, "svc_path": path}])
    assert out["_join_status"].tolist() == ["both"]
    assert out["importance"].tolist() == [importance]


def test_every_new_row_cites_the_source():
    rows = [r for r in _tables()["log_action_catalog"]
            if r["path_template"] in {"/api/PaymentGateway/core/get-list-redis",
                                      "/api/PaymentGateway/core/es-history",
                                      "/ict-oms-service/api/oms/es/get-by-orderCode"}]
    assert len(rows) == 3
    assert all(r["source_ref"].endswith("@7981786e") and r["reviewed_by"] == "" for r in rows)
