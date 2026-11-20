"""Pack ``ams-log-trace`` from the supporter's point of view (spec ams-log-trace-worker bản 2.13).

Pinned offline on the pack's own params and the real ops (each group red when reverted):
  * #1915: a .NET time (7 fractional digits, +00:00) reads like every other source — Vietnam
    time in the reply, a real second for the duplicate window, one sortable UTC text; an offset
    orders by the moment, not by the text; a time that cannot be read says so;
  * #1915: the two real paths left unidentified are catalog views, read from source;
  * #1880: importance system_key is listed as 'Hệ thống: …' with no employee, internal calls stay
    filtered, and it is NOT a user action: alone it concludes no_action_in_log;
  * #1881: consecutive rows of the same action + employee + HTTP are one line ×N with their ids,
    and max_listed_actions counts lines after that.
The golden cases dotnet_timestamps_*, system_outcomes_* and repeats_* run the whole workflow.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import derive_column, reconcile
from services.runtime.operations._detect_partition import partition
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_ams_log_trace_pack import _bound_steps, _identify, _tables

CTX = OpContext(expr=ExprEngine())
DOTNET = "2026-11-05T16:58:08.4531607+00:00"  # the shape of CI run_925aab7de3954bc8
NEST = "2026-11-06T03:49:52.120Z"
START = "2026-11-03T03:00:00.000000Z"  # the shape of _handoff.parent_started_at
STATUS_ROUTE = "/api/v1/order/{orderCode}/payment/{paymentRequestId}/status/{paymentStatus}"


def _run(coro):
    return asyncio.run(coro)


def _timeline(rows: list[dict]) -> pd.DataFrame:
    ctx = OpContext(expr=ExprEngine(), extra={"_blackboard": {"replacements": [
        {"record": "payment_gateway", "total_text": str(len(rows))}]}})
    frame = pd.DataFrame([{"log_source": "payment_gateway", "direction": "inbound", "last_ts": "",
                           **r}
                          for r in rows])
    return _run(derive_column.execute(_bound_steps()["s04c_timeline"]["params"], frame, ctx))


def _row(i: int, **kw) -> dict:
    """A timeline row as s04c / s04s leave it."""
    base = {"id": f"mock-log-{i}", "ts": f"2026-11-03T02:{i % 60:02d}:00.000Z",
            "ts_utc": f"2026-11-03T02:{i % 60:02d}:00.000000Z",
            "ts_vn": f"03/11/2026 09:{i % 60:02d}:00", "ts_sec": 1000 + i * 60,
            "method": "PUT", "path": "/api/v1/order/X", "status": 200, "employee_code": "NV1",
            "direction": "inbound", "_join_status": "both", "is_user_action": True,
            "importance": "change", "action_vi": "Sửa đơn", "listed_action": "Sửa đơn",
            "log_source": "rsa_order", "source_total": "1", "error_message": ""}
    return {**base, **kw}


def _s07a(rows: list[dict], started_at=None, **limits) -> dict:
    limit = {**_tables()["log_trace_limits"][0], **limits}
    frame = pd.DataFrame([{"actions": rows, "limits": [limit], "started_at": started_at}])
    params = _bound_steps()["s07a_derive"]["params"]
    return _run(derive_column.execute(params, frame, CTX)).iloc[0].to_dict()


def _reply(got: dict) -> str:
    row = {"anchor": "00000TEST00000001", "conclusion": "x", "reason": "r", "log_rows": 1,
           "outbound_rows": 0, "other_rows": 0, "employee_rows": 1, "unidentified": 0, "errors": 0,
           "journal": got["journal"], "win_from": "a", "win_to": "b", "scope": "search",
           "saved_run_id": None, "saved_at": None, "filtered": got["filtered"],
           "duplicates": got["duplicates"], "view_rows": got["view_rows"], "system_rows": 0,
           "system_kinds": "", "unverifiable_expected": 0, "absent_expected": 0,
           "failed_views": "", "no_employee_sources": got["no_employee_sources"],
           "view_breakdown": got["view_breakdown"], "incomplete_text": got["incomplete_text"],
           "unlisted_rows": got["unlisted_rows"], "truncated_sources": got["truncated_sources"],
           "unknown_total_sources": got["unknown_total_sources"],
           "unreadable_ts_rows": got["unreadable_ts_rows"]}
    params = _bound_steps()["s07_reply"]["params"]
    return _run(derive_column.execute(params, pd.DataFrame([row]), CTX))["reply"].iloc[0]


def _conclude(**facts) -> list[str]:
    base = {"all_unavailable": 0, "scope": "search", "log_rows": 4, "user_rows": 3, "main_rows": 0, "view_rows": 0,
            "system_key_rows": 0, "expected_missing": 0, "contradicted_expected": 0, "unlike_type_expected": 0,
            "unverifiable_expected": 0, "incomplete_parts": 0, "window_exact": 1, "head_expired": 0, **facts}
    rules = _bound_steps()["s06_conclusion"]["params"]["rules"]
    out = partition(pd.DataFrame([base]), rules, "exceptions", CTX.expr, check_form="conditions")
    return out["check_id"].tolist()


# --- #1915: time ----------------------------------------------------------------------------

def test_a_dotnet_time_reads_like_every_other_source():
    out = _timeline([{"ts": DOTNET}, {"ts": NEST}])
    assert out["ts_vn"].tolist() == ["05/11/2026 23:58:08", "06/11/2026 10:49:52"]
    assert out["ts_utc"].tolist() == ["2026-11-05T16:58:08.453160Z",
                                      "2026-11-06T03:49:52.120000Z"]
    assert out["ts"].tolist() == [DOTNET, NEST]  # the log's own text stays, as evidence
    assert out["ts_sec"].iloc[0] > 0  # was 0: the duplicate window never applied to these rows


def test_a_log_with_only_dotnet_rows_does_not_refuse_the_step():
    """The old fixed format parsed none of them, which refuses the whole step (fail-loud for a
    wrong format): an order with only payment-gateway lines would have failed the run."""
    assert _timeline([{"ts": DOTNET}])["ts_vn"].tolist() == ["05/11/2026 23:58:08"]


@pytest.mark.parametrize(("raw", "vn"), [
    ("2026-11-03T02:15:04Z", "03/11/2026 09:15:04"),
    ("2026-11-03T02:15:04.1Z", "03/11/2026 09:15:04"),
    ("2026-11-03T02:15:04.123456789+00:00", "03/11/2026 09:15:04"),
    ("2026-11-03T09:15:04.1234567+07:00", "03/11/2026 09:15:04"),
])
def test_every_iso_shape_reaches_one_moment(raw, vn):
    assert _timeline([{"ts": raw}])["ts_vn"].tolist() == [vn]


def test_an_offset_orders_by_the_moment_not_by_the_text():
    rows = [{"ts": "2026-11-02T16:58:08.4531607+00:00"},
            {"ts": "2026-11-03T00:10:00.1234567+07:00"},  # 17:10 UTC: text sorts it last
            {"ts": "2026-11-02T17:30:00.5000000+00:00"}]
    out = _timeline(rows)
    listed = [_row(i, ts=r["ts"], ts_utc=out["ts_utc"].iloc[i], ts_vn=out["ts_vn"].iloc[i],
                   ts_sec=out["ts_sec"].iloc[i], listed_action=f"Bước {i}")
              for i, r in enumerate(rows)]
    got = _s07a(listed)
    assert [r["ts_vn"] for r in got["cand"]] == ["02/11/2026 23:58:08", "03/11/2026 00:10:00",
                                                 "03/11/2026 00:30:00"]


def test_the_time_window_comparison_takes_a_dotnet_time():
    """s05 parses ISO-8601 itself: this shape was never wrong there, pinned so it stays so."""
    params = dict(_bound_steps()["s05_compare"]["params"])
    params["key"] = params.pop("keys")
    actual = pd.DataFrame([{"process_step": 2.0, "employee_code": "NV1", "ts": DOTNET}])
    near = pd.DataFrame([{"process_step": 2, "employee_code": "NV1",
                          "ts": "2026-11-05T23:58:00+07:00"}])
    far = pd.DataFrame([{"process_step": 2, "employee_code": "NV1",
                         "ts": "2026-11-05T22:00:00+07:00"}])
    for other, buckets in ((near, ["match"]), (far, ["missing_left", "missing_right"])):
        out = _run(reconcile.execute(params, {"left": actual, "right": other}, CTX))
        assert sorted(out["_match"].astype(str)) == buckets


def test_the_investigator_is_found_by_the_moment_not_by_the_text():
    """A view at 02:10 UTC written +07:00 is before START, though its text sorts after it."""
    view = {"importance": "view", "is_user_action": False}
    rows = [_row(1, ts="2026-11-03T09:10:00+07:00", ts_utc="2026-11-03T02:10:00.000000Z", **view),
            _row(2, employee_code="NV2", ts="2026-11-03T03:30:00.1234567+00:00",
                 ts_utc="2026-11-03T03:30:00.123456Z", **view)]
    assert _s07a(rows, started_at=START)["investigators"] == ["NV2"]


def test_a_saved_table_of_an_older_version_gets_its_times_back():
    """A table saved by 1.8.0 holds the raw .NET time, ts_vn blank and ts_sec 0."""
    saved = [{"id": "mock-log-1", "ts": DOTNET, "ts_vn": "", "ts_sec": 0, "_join_status": "both",
              "action_vi": "Sửa đơn", "importance": "change", "method": "PUT", "path": "/x",
              "_saved_run_id": "run_1", "_saved_finished_at": "2026-11-05T17:00:00+00:00"}]
    params = _bound_steps()["s04s_saved_timeline"]["params"]
    out = _run(derive_column.execute(params, pd.DataFrame(saved), CTX)).iloc[0]
    assert (out["ts_vn"], out["ts_utc"]) == ("05/11/2026 23:58:08", "2026-11-05T16:58:08.453160Z")
    assert out["ts_sec"] > 0 and out["listed_action"] == "Sửa đơn"


def test_a_time_that_cannot_be_read_says_so_and_never_claims_utc():
    out = _timeline([{"ts": "hôm qua"}, {"ts": NEST}])
    assert out["ts_vn"].tolist()[1] == "06/11/2026 10:49:52"
    assert not out["ts_vn"].iloc[0] and not out["ts_utc"].iloc[0]
    got = _s07a([_row(1, ts="hôm qua", ts_utc="", ts_vn="", ts_sec=0), _row(2)])
    assert got["unreadable_ts_rows"] == 1
    reply = _reply(got)
    assert "giờ gốc hôm qua (chưa đọc được giờ)" in reply and " UTC" not in reply
    assert "Có 1 dòng log không đọc được giờ" in reply


# --- #1915: the two real paths --------------------------------------------------------------

@pytest.mark.parametrize(("source", "method", "path", "ref"), [
    ("rsa_order", "GET", "/api/v1/order-rule/can-create-internal-rotation/X1",
     "order-rule.controller.ts:49@1377245d"),
    ("rsa_ecom", "GET", "/api/v1/order-rule/can-create-internal-rotation/X1",
     "order-rule.controller.ts:25@d2fcadf8"),
    ("rsa_order", "POST", "/api/v1/notification/all", "notification.controller.ts:80@1377245d"),
    ("rsa_ecom", "POST", "/api/v1/notification/all", "notification.controller.ts:89@d2fcadf8"),
])
def test_the_paths_of_the_real_run_are_views(source, method, path, ref):
    out = _identify([{"id": "log-1", "ts": NEST, "method": method, "path": path,
                      "svc_path": f"/{source}{path}", "status": 200, "direction": "inbound",
                      "log_source": source}])
    assert out["_join_status"].tolist() == ["both"]
    assert out["importance"].tolist() == ["view"]
    assert out["is_user_action"].tolist() == [False]
    assert out["source_ref"].iloc[0].endswith(ref)


# --- #1880: system_key ----------------------------------------------------------------------

def _system_key(i: int, action: str = "VNPay báo kết quả thanh toán (webhook)", **kw) -> dict:
    return _row(i, importance="system_key", is_user_action=False, employee_code="",
                action_vi=action, listed_action=f"Hệ thống: {action}", path=f"/hook/{i}",
                log_source="payment_gateway", **kw)


def test_the_system_key_rows_are_the_chosen_outcomes_and_internal_calls_stay_system():
    rows = _tables()["log_action_catalog"]
    chosen = {(r["service"], r["path_template"]) for r in rows if r["importance"] == "system_key"}
    assert chosen == {
        ("payment_gateway", "/api/PaymentGateway/integration/webhook/vnpay"),
        ("payment_gateway", "/api/PaymentGateway/integration/webhook/momo"),
        ("einvoice", "/api/fis/e-invoice/{typeInvoice}/create"),
        ("einvoice", "/api/fis/e-invoice/{typeInvoice}/adjust"),
        ("einvoice", "/api/fis/e-invoice/cancel"),
        ("einvoice", "/api/fis-callback/e-invoice"),
        ("einvoice", "/api/fis-callback/e-invoice/bulk-status-later"),
        ("rsa_ecom", STATUS_ROUTE),
    }
    internal = {(r["service"], r["path_template"]) for r in rows if r["importance"] == "system"}
    assert ("payment_gateway", "/api/PaymentGateway/core/payment-request") in internal
    assert ("rsa_order", STATUS_ROUTE) in internal  # a no-op there, rsa_ecom writes to OMS


def test_a_system_outcome_is_listed_without_an_employee_and_an_internal_call_is_not():
    internal = _row(3, importance="system", is_user_action=False, employee_code="",
                    action_vi="Tạo yêu cầu thanh toán", listed_action="Tạo yêu cầu thanh toán",
                    path="/internal")
    got = _s07a([_system_key(1), _system_key(2, "Phát hành hoá đơn điện tử sang FIS", status=500),
                 internal])
    assert (got["main_rows"], got["system_key_rows"]) == (0, 2)
    assert got["filtered"] == 1  # the internal call, counted, never listed
    reply = _reply(got)
    assert ("03/11/2026 09:01:00 · Hệ thống: VNPay báo kết quả thanh toán (webhook) · HTTP 200"
            " · log mock-log-1") in reply
    assert ("03/11/2026 09:02:00 · Hệ thống: Phát hành hoá đơn điện tử sang FIS · HTTP 500"
            " · ❌ chưa lấy được câu lỗi · log mock-log-2") in reply
    assert "chưa có mã NV" not in reply and "Tạo yêu cầu thanh toán" not in reply


def test_a_system_outcome_never_names_its_source_as_not_logging_employees():
    got = _s07a([_system_key(1), _row(2, employee_from="log")])
    assert got["no_employee_sources"] == ""


def test_a_system_outcome_is_not_a_user_action_for_the_conclusion():
    """B's question "who did it" is not answered by a gateway callback: only system outcomes ⇒
    no_action_in_log, and the reason says they are listed (not "đã lọc")."""
    got = _s07a([_system_key(1)])
    assert got["main_rows"] == 0
    facts = {"main_rows": got["main_rows"], "system_key_rows": got["system_key_rows"]}
    assert _conclude(**facts) == ["no_action_in_log"]
    rules = _bound_steps()["s06_conclusion"]["params"]["rules"]
    base = {"all_unavailable": 0, "scope": "search", "log_rows": 4, "user_rows": 3, "view_rows": 0,
            "expected_missing": 0, "contradicted_expected": 0,
            "unlike_type_expected": 0, "unverifiable_expected": 0,
            "incomplete_parts": 0, "window_exact": 1, "head_expired": 0, **facts}
    out = partition(pd.DataFrame([base]), rules, "exceptions", CTX.expr, check_form="conditions")
    assert "chỉ có kết quả phía hệ thống" in out["reason"].iloc[0]
    # with a user action beside it the finding stands
    both = _s07a([_system_key(1), _row(2)])
    assert (both["main_rows"], both["system_key_rows"]) == (1, 1)
    assert _conclude(main_rows=1, system_key_rows=1) == ["action_found"]
    # a system outcome does not settle an incomplete log
    assert _conclude(system_key_rows=1, incomplete_parts=5) == ["log_incomplete"]


@pytest.mark.parametrize("system_key", [0, 2])
def test_every_fact_combination_yields_one_conclusion_with_system_outcomes(system_key):
    for user in (0, 3):
        for main in (0, 2):
            for view in (0, 2):
                for missing in (0, 1):
                    for unread in (0, 5):
                        if main > user:
                            continue
                        got = _conclude(user_rows=user, main_rows=main, view_rows=view,
                                        expected_missing=missing, incomplete_parts=unread,
                                        system_key_rows=system_key if user else 0,
                                        contradicted_expected=missing)
                        assert len(got) == 1, (user, main, view, missing, unread, got)


# --- #1881: repeats -------------------------------------------------------------------------

def test_consecutive_repeats_are_one_line_with_their_evidence():
    rows = [_row(1), _row(2), _row(3)]
    got = _s07a(rows)
    assert (got["main_rows"], len(got["shown"]), len(got["listed"])) == (3, 3, 1)
    line = got["listed"][0]
    assert (line["run_count"], line["run_ids"]) == (3, ["mock-log-1", "mock-log-2", "mock-log-3"])
    assert ("03/11/2026 09:01:00 · Sửa đơn ×3 (từ 09:01:00 đến 09:03:00) · mã chưa rõ loại NV1 · HTTP 200"
            " · log mock-log-1 … mock-log-3 (3 dòng)") in _reply(got)


@pytest.mark.parametrize("other", [{"status": 500}, {"employee_code": "NV2"},
                                   {"listed_action": "Huỷ đơn"}])
def test_another_result_employee_or_action_is_another_line(other):
    got = _s07a([_row(1), _row(2, **other), _row(3)])
    assert [r["run_count"] for r in got["listed"]] == [1, 1, 1]
    assert "×" not in _reply(got)


def test_a_run_over_midnight_names_the_day_it_ends():
    got = _s07a([_row(1, ts_vn="03/11/2026 23:59:00"),
                 _row(2, ts_vn="04/11/2026 00:01:00", ts_sec=999999)])
    assert "Sửa đơn ×2 (từ 23:59:00 đến 04/11/2026 00:01:00)" in _reply(got)


def test_the_listed_bound_counts_lines_after_collapsing():
    """400 rows of 4 alternating lines each repeated are 4 lines: all listed, nothing hidden; the
    bound still cuts when the lines themselves are too many."""
    rows = [_row(i, listed_action=f"Việc {i // 100}", ts_sec=1000 + i * 60,
                 ts_utc=f"2026-11-03T{i // 60:02d}:{i % 60:02d}:00.000000Z") for i in range(400)]
    got = _s07a(rows)
    assert (len(got["listed"]), got["unlisted_rows"]) == (4, 0)
    many = [_row(i, listed_action=f"Việc {i}", ts_sec=1000 + i * 60,
                 ts_utc=f"2026-11-03T{i // 60:02d}:{i % 60:02d}:00.000000Z") for i in range(30)]
    got = _s07a(many, max_listed_actions=10)
    assert (len(got["listed"]), got["unlisted_rows"]) == (10, 20)


def test_a_full_read_does_not_hit_the_comprehension_ceiling():
    rows = [_row(i, ts_sec=1000 + i * 60, listed_action=f"Việc {i // 7}",
                 ts_utc=f"2026-11-03T{i // 3600:02d}:{i // 60 % 60:02d}:{i % 60:02d}.000000Z")
            for i in range(2000)]
    got = _s07a(rows)
    assert got["main_rows"] == 2000 and len(got["runs"]) == 286
