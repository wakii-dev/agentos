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
            "importance": "change", "log_source": "rsa_order", "source_total": "1",
            "error_message": ""}
    row = {**base, **kw}
    return {"ts_utc": row["ts"], "listed_action": f"{row['method']} {row['path']}", **row}


def _s07a(rows: list[dict], started_at=None, dedupe: int = 10, **cells) -> dict:
    params = _bound_steps()["s07a_derive"]["params"]
    limits = {**_tables()["log_trace_limits"][0], "dedupe_seconds": dedupe}
    frame = pd.DataFrame([{"actions": rows, "limits": [limits], "started_at": started_at,
                           **cells}])
    return _run(derive_column.execute(params, frame, CTX)).iloc[0].to_dict()


def _reply(got: dict, **over) -> str:
    params = _bound_steps()["s07_reply"]["params"]
    row = {"anchor": "00000TEST00000001", "conclusion": "x", "reason": "r", "log_rows": 1,
           "outbound_rows": 0, "other_rows": 0, "employee_rows": 1, "unidentified": 0, "errors": 0,
           "journal": got["journal"], "win_from": "a", "win_to": "b", "scope": "search",
           "saved_run_id": None, "saved_at": None, "filtered": got["filtered"],
           "duplicates": got["duplicates"], "view_rows": got["view_rows"], "system_rows": 0, "system_kinds": "",
           "unverifiable_expected": 0, "absent_expected": 0, "failed_views": "",
           "unreadable_ts_rows": got["unreadable_ts_rows"],
           "no_employee_sources": "", "view_breakdown": got["view_breakdown"],
           "incomplete_text": got["incomplete_text"], "unlisted_rows": got["unlisted_rows"],
           "truncated_sources": got["truncated_sources"],
           "unknown_total_sources": got["unknown_total_sources"], **over}
    return _run(derive_column.execute(params, pd.DataFrame([row]), CTX))["reply"].iloc[0]


def _conclude(**facts) -> list[str]:
    base = {"all_unavailable": 0, "scope": "search", "log_rows": 4, "user_rows": 3, "main_rows": 0, "view_rows": 0,
            "system_key_rows": 0, "expected_missing": 0, "contradicted_expected": 0,
            "unlike_type_expected": 0, "unverifiable_expected": 0,
            "incomplete_parts": 0, "window_exact": 1, "head_expired": 0, **facts}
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
    # wf 2.0.0: reads go slice by slice (R-14), so the unread part is not "the newest rows" any
    # more — the reply no longer claims where it is (the ranges of failed slices are named)
    assert "phần chưa đọc là các dòng mới nhất" not in reply


def test_a_fully_read_source_says_nothing():
    got = _s07a([_row(1, source_total="1")])
    assert (got["unread_rows"], got["truncated_sources"]) == (0, "")
    assert "Chưa đọc hết" not in _reply(got)


def _no_total(n: int) -> list[dict]:
    return [{k: v for k, v in _row(i).items() if k != "source_total"} for i in range(n)]


def test_a_table_saved_without_totals_says_it_cannot_tell():
    """A timeline saved by wf 1.7.x has no source_total: unknown is stated, never 'complete'."""
    got = _s07a(_no_total(1))
    assert (got["unread_rows"], got["unknown_total_sources"]) == (0, "rsa_order")
    assert got["incomplete_parts"] == 0
    assert "Không rõ tổng số dòng của nguồn rsa_order" in _reply(got)


def test_an_unknown_total_at_the_read_limit_is_not_complete():
    """Senior review !352: 100 rows with no total may be a cut source (the old page size)."""
    limit = _tables()["log_trace_limits"][0]["unknown_total_cut_rows"]
    got = _s07a(_no_total(limit))
    assert got["incomplete_parts"] == 1 and got["unknown_total_sources"] == ""
    assert f"nguồn rsa_order không rõ tổng số dòng, đã đọc {limit} dòng" in got["incomplete_text"]
    assert _s07a(_no_total(limit - 1))["incomplete_parts"] == 0


def test_a_source_with_a_total_and_no_rows_is_not_complete():
    """coverage_by only sees sources with rows: the per-source accounting of s02f_found (profile
    total vs read + grouped, wf 2.0.0) names the one with no row."""
    totals = [{"record": "rsa_ecom", "total": 7, "read": 0, "unread": 7},
              {"record": "rsa_order", "total": 1, "read": 1, "unread": 0},
              {"record": "einvoice", "total": 0, "read": 0, "unread": 0}]
    got = _s07a([_row(1)], totals=totals)
    assert got["unread_rows"] == 7
    assert got["truncated_sources"] == "nguồn rsa_ecom còn 7 dòng chưa đọc (đã đọc 0/7)"
    got = _s07a([], totals=[{"record": "rsa_ecom", "total": 7, "read": 0, "unread": 7}])
    assert got["incomplete_parts"] == 7


def _scope_row(**over) -> dict:
    from services.tests.test_ams_log_trace_pack import _scope

    return _scope("00000TEST00000001", over.pop("as_of"), over.pop("window_from"),
                  over.pop("window_to"), **over)


def test_a_source_past_retention_makes_the_window_incomplete():
    """Senior review !352: a source expired for all or part of the window, while another still
    answers, was concluded as absent: nothing read partly_expired. Fully read rows do not
    help the part the log no longer holds."""
    got = _s07a([_row(1)], expired_parts=1, expired_sources="rsa_order")
    assert got["incomplete_parts"] == 1
    assert "nguồn rsa_order đã hết hạn lưu ở một phần khoảng tra" in got["incomplete_text"]
    assert "đã hết hạn lưu ở một phần" in _reply(got)
    assert _s07a([_row(1)])["incomplete_parts"] == 0
    steps = _bound_steps()
    assert steps["s07a_derive"]["inputs"]["rows"][0]["expired_parts"] == \
        "${s01b_scope.decisions.0.expired_parts || 0}"


def test_the_scope_names_the_expired_sources_from_the_registry():
    """Production: rsa_order keeps 7 days, rsa_ecom 15. A window 8 days old has rsa_order gone
    while rsa_ecom still answers: searchable, but the absence would cover a missing source."""
    tiers = {r["service"]: r["retention_days"] for r in _tables()["log_index_registry"]
             if r["env"] == "production"}
    short, longest = tiers["rsa_order"], max(tiers.values())
    assert short < longest
    as_of = (datetime(2026, 11, 3) + timedelta(days=short + 1)).strftime("%Y-%m-%d")
    got = _scope_row(as_of=as_of, window_from="2026-11-03", window_to="2026-11-03", env="prod")
    assert got["searchable"] > 0 and got["expired_parts"] > 0
    assert "rsa_order" in got["expired_sources"]
    inside = _scope_row(as_of="2026-11-03", window_from="2026-11-03", window_to="2026-11-03",
                        env="prod")
    assert (inside["expired_parts"], inside["expired_sources"]) == (0, "")


def test_a_saved_table_is_not_incomplete_because_every_source_expired():
    gone = _scope_row(as_of="2026-12-30", window_from="2026-11-03", window_to="2026-11-03")
    assert gone["searchable"] == 0 and gone["expired_parts"] == 0


@pytest.mark.parametrize("facts", [
    {"main_rows": 0, "view_rows": 3},                       # was no_action_in_log (only views)
    {"main_rows": 0, "view_rows": 0},                       # was no_action_in_log (machine rows)
    {"main_rows": 0, "user_rows": 0},                       # was no_action_in_log (no user row)
    {"main_rows": 1, "expected_missing": 1},                # was expected_not_in_log
    {"main_rows": 1, "expected_missing": 1, "unverifiable_expected": 1},
    {"main_rows": 1, "expected_missing": 1, "contradicted_expected": 1},
])
def test_an_absence_is_never_concluded_while_rows_are_unread(facts):
    assert _conclude(incomplete_parts=5, **facts) == ["log_incomplete"]
    assert _conclude(incomplete_parts=0, **facts) != ["log_incomplete"]


def test_a_found_action_stays_found_while_rows_are_unread():
    """A positive finding does not depend on the unread rows; the reply states the cut."""
    assert _conclude(main_rows=2, incomplete_parts=5) == ["action_found"]


def test_every_fact_combination_yields_one_conclusion_with_unread_rows():
    for unread in (0, 5):
        for main in (0, 2):
            for missing in (0, 1):
                got = _conclude(incomplete_parts=unread, main_rows=main, expected_missing=missing)
                assert len(got) == 1, (unread, main, missing, got)


def test_the_totals_reach_the_timeline_and_the_saved_table_keeps_them():
    """wf 2.0.0: s02f_found accounts each source (profile total vs tier-A rows read + views
    grouped) and every row of that source carries source_total + source_unread through the
    unnest (s02g_lines carry) into the timeline, so a reused saved table still knows."""
    steps = _bound_steps()
    assert steps["s02g_lines"]["params"]["carry"] == ["source", "source_total", "source_unread"]
    assert steps["s07a_derive"]["inputs"]["rows"][0]["totals"] == (
        "${s02f_found.rows_derived.0.totals_out || null}")
    assert "replacements" not in steps["s04c_timeline"]["inputs"]
    for step in ("s03f_rows", "s03l_err_rows"):
        kept = {c["as"] for c in steps[step]["params"]["columns"]}
        assert {"source_total", "source_unread", "group_count"} <= kept, step
    for name in ("unread_rows", "truncated_sources", "incomplete_parts", "incomplete_text",
                 "unknown_total_sources", "view_breakdown", "journal", "unlisted_rows"):
        assert name in steps["s07a_shown"]["params"]["columns"]


def test_a_source_whose_total_is_missing_is_blank_on_the_timeline_not_a_failed_step():
    """A row whose source total is unknown (blank) travels as unknown through the timeline,
    never 0 or a crash."""
    steps = _bound_steps()
    rows = [{"ts": "2026-11-03T02:00:00.000Z", "log_source": "rsa_order", "source_total": "",
             "last_ts": ""},
            {"ts": "2026-11-03T02:00:00.000Z", "log_source": "rsa_ecom", "source_total": "261",
             "last_ts": ""}]
    out = _run(derive_column.execute(steps["s04c_timeline"]["params"], pd.DataFrame(rows), CTX))
    assert out["source_total"].tolist() == ["", "261"]


def test_the_saved_table_path_keeps_totals_through_s04s():
    """use_saved: s04s rebuilds the rows it was saved with; source_total survives and the
    count comes out the same as on the run that saved it."""
    saved = [{**_row(i, source_total="261"), "_saved_run_id": "run_x", "_saved_finished_at": "t"}
             for i in range(3)]
    out = _run(derive_column.execute(_bound_steps()["s04s_saved_timeline"]["params"],
                                     pd.DataFrame(saved), CTX))
    got = _s07a(out.to_dict("records"))
    assert got["unread_rows"] == 258
    assert got["truncated_sources"] == "nguồn rsa_order còn 258 dòng chưa đọc (đã đọc 3/261)"


def _role_tools() -> set[str]:
    """The ict-log-read tools the log-trace role definitions read (their allowed_targets) — a
    one-tool source of another use case (ams-inc-12-1-aegis searchPisPartnerCallLogs) is not one."""
    from services.runtime.workforce_seed import load_pack

    return {t["tool"] for e in load_pack("library-log-center")["skills"]
            for op in e["spec"]["operations"] for t in op["params"].get("allowed_targets") or []
            if t["server"] == "ict-log-read"}


def test_page_size_stays_inside_the_contract_and_the_expression_ceiling():
    """page_size is data, so its limits are pinned: the tool's maximum, and the ceiling of a
    single expression (s07a holds two loops over the rows at worst)."""
    page = _tables()["log_trace_limits"][0]["page_size"]
    fx = json.loads((ROOT / "tools/mcp_mock/fixtures/ict-log-read.json").read_text("utf-8"))
    for tool in fx["tools"]:
        if not tool["name"].startswith("search") or tool["name"] not in _role_tools():
            continue  # profile / views take no size (AD-12/14); a one-tool source is not log-trace's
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
    assert got["view_breakdown"] == "NV-ME: 3 (người đang tra), NV-OTHER: 1"
    assert got["view_employees"] == "NV-OTHER" and got["view_rows"] == 4
    assert [r["id"] for r in got["shown"]] == ["mock-log-5", "mock-log-4"]
    assert got["main_rows"] == 2
    reply = _reply(got)
    assert "lượt xem/tra cứu: 4, gồm NV-ME: 3 (người đang tra), NV-OTHER: 1;" in reply


def test_a_run_not_handed_off_marks_nobody():
    """No start time (a run started by hand reads no order) ⇒ nothing is told apart: '' would
    compare lower than every timestamp and mark everyone."""
    for started in (None, ""):
        got = _s07a(_noise(), started_at=started)
        assert got["investigators"] == [] and got["own_view_rows"] == 0
        assert got["view_employees"] == "NV-ME, NV-OTHER"
        assert "người đang tra" not in _reply(got)
        assert "lượt xem/tra cứu: 4, gồm NV-ME: 3, NV-OTHER: 1;" in _reply(got)


def test_only_a_view_identifies_the_investigator():
    """Someone who CHANGED the order after the start is not told apart as an investigator."""
    rows = [_row(1, employee_code="NV-X", ts="2026-11-03T03:30:00.000Z")]
    assert _s07a(rows, started_at=START)["investigators"] == []


def test_the_view_count_is_split_by_person_and_a_view_without_a_code_is_named():
    """Senior review !352: "3 của X" when X had 1 was wrong attribution."""
    view = {"importance": "view", "is_user_action": False}
    rows = [_row(1, employee_code="NV-A", **view), _row(2, employee_code="NV-A", **view),
            _row(3, employee_code="", **view)]
    assert _s07a(rows)["view_breakdown"] == "NV-A: 2, không có mã NV: 1"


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


def test_the_same_action_later_in_the_hour_is_not_a_duplicate():
    """ts_sec read 'mm' alone, which dt_text treats as the MONTH: it was right to the hour only,
    so the same action 30 minutes later was dropped as "trùng trong vài giây", in silence.
    Through the real s04c_timeline and s07a_derive."""
    rows = [{"ts": ts, "log_source": "rsa_order"} for ts in (
        "2026-11-03T02:00:00.000Z", "2026-11-03T02:00:04.000Z", "2026-11-03T02:30:00.000Z",
        "2026-11-03T02:30:59.000Z")]
    totals = [{"record": "rsa_order", "total_text": "4"}]
    ctx = OpContext(expr=ExprEngine(), extra={"_blackboard": {"replacements": totals}})
    timeline = _run(derive_column.execute(_bound_steps()["s04c_timeline"]["params"],
                                          pd.DataFrame(rows), ctx))
    secs = timeline["ts_sec"].tolist()
    assert (secs[1] - secs[0], secs[2] - secs[0], secs[3] - secs[0]) == (4, 1800, 1859)
    actions = [_row(i, ts=r["ts"], ts_sec=r["ts_sec"], path="/same", method="PUT")
               for i, r in enumerate(timeline.to_dict("records"))]
    assert [r["id"] for r in _s07a(actions)["shown"]] == ["mock-log-0", "mock-log-2",
                                                          "mock-log-3"]


def test_the_whole_budget_of_rows_goes_through_s07a():
    """inb used to fail at ~1666 rows; 4 sources × page_size is now the most a run can read."""
    page = _tables()["log_trace_limits"][0]["page_size"]
    rows = [_row(i, importance="view", ts_sec=1000 + i, source_total=str(page * SOURCES))
            for i in range(page * SOURCES)]
    got = _s07a(rows)
    assert (got["view_rows"], got["unread_rows"], got["truncated_sources"]) == (
        page * SOURCES, 0, "")


def test_every_expression_of_the_touched_steps_fits_the_engine():
    for sid in ("s01a_scope", "s02q_profiles", "s02x1_split", "s02f_found", "s04c_timeline",
                "s07a_derive", "s07_reply", "s01o_oms_lookup", "s01q_oms_facts", "s01s_oms_steps",
                "s07d_evidence_head"):
        for spec in _bound_steps()[sid]["params"]["derivations"]:
            assert len(spec.get("expr", "")) <= MAX_EXPRESSION_LENGTH, (sid, spec["as"])


def _distinct_main(n: int) -> list[dict]:
    return [_row(i, _join_status="left_only", importance="", path=f"/unknown/{i}",
                 ts=f"2026-11-03T{i // 3600:02d}:{i // 60 % 60:02d}:{i % 60:02d}.000Z",
                 ts_sec=1000 + i * 100) for i in range(n)]


def test_a_long_list_is_bounded_and_says_how_many_are_left():
    """Senior review !352: a reply over the string ceiling failed the run and lost the
    conclusion. Head + tail up to max_listed_actions (data), the rest counted."""
    limit = _tables()["log_trace_limits"][0]["max_listed_actions"]
    got = _s07a(_distinct_main(2000))
    assert len(got["shown"]) == 2000 and len(got["listed"]) == limit
    assert got["unlisted_rows"] == 2000 - limit
    assert got["listed"][0]["id"] == "mock-log-0" and got["listed"][-1]["id"] == "mock-log-1999"
    reply = _reply(got)
    assert f"còn {2000 - limit} thao tác chưa liệt kê" in reply
    assert reply.count("\n- ") == limit
    assert "mock-log-1999" in reply and "mock-log-1000" not in reply


def test_a_short_list_is_all_listed():
    got = _s07a(_distinct_main(10))
    assert got["unlisted_rows"] == 0
    assert [r["id"] for r in got["listed"]] == [r["id"] for r in got["shown"]]
    assert "chưa liệt kê" not in _reply(got)


def test_the_output_cells_hold_no_set():
    """A set cell renders hash-ordered text once it leaves the step."""
    got = _s07a([_row(1)])
    assert got["inb_sources"] == ["rsa_order"] and got["employee_sources"] == []


def test_the_write_guards_never_paste_the_reply():
    """Senior review !352: a guard pastes the repr of what it reads; a reply over ~3950
    characters exceeded the expression ceiling, the guard turned unevaluable and the barrier
    parked the run at the approval, in shadow mode too."""
    steps = _bound_steps()
    for sid in ("s08a_comment_approval", "s08b_jira_add_comment"):
        assert steps[sid]["guard"].endswith("s07_reply.rows_derived.0.conclusion"), sid
    from services.runtime.specs.guard import eval_guard_tristate

    long_row = {"s07_reply": {"rows_derived": [{"conclusion": "action_found",
                                                "reply": "x" * 6000}]}}
    guard = steps["s08a_comment_approval"]["guard"]
    assert eval_guard_tristate(guard, long_row) is False
    live = guard.replace("'shadow'", "'live'")
    assert eval_guard_tristate(live, long_row) is True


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
    es_history = next(r for r in rows if r["path_template"].endswith("es-history"))
    assert es_history["confidence"] == "medium"  # PaymentCoreService.cs:407 syncs a read model
