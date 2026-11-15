"""#2102 after the real acceptance run (run_45d2c4d5e9354730, ci-agentos, wf 2.2.2, 2026-11-15).

Reproduced on CI: order …3161 (24 digits) created 2026-11-02, looked up 2026-11-15, log
retention 4 days. ``s01a_scope`` / ``s01b_scope`` ran BEFORE ``s01p_order_snapshot`` read the order,
so ``order_created_at`` was empty ⇒ window_mode ``estimate`` (the last 4 days) ⇒ ``search`` ⇒ 0 log
lines ⇒ «Không có thao tác … (log còn hạn lưu)» — wrong, the order is older than the log.

Pinned here (each test is red when its fix is reverted, see the MR):
  * ONE source for the order's creation time: the input ``order_created_at``, else the ``createdDate``
    the OMS read gave (``s01q.created_at``); ``s01a_scope`` waits for it, so the window, the
    retention check and the conclusion all use the same hour;
  * the read gate (anchor / chain / environment valid) is ONE step, ``s01n_gate``, read by the
    read, the scope and the evidence head — nothing is derived twice;
  * a window that is only an estimate, or that starts before the retention floor, never ends in
    «log còn hạn lưu» when no line was found: old order ⇒ ``log_expired``; estimate / cut window ⇒
    ``log_incomplete``; only an exact window may say «không có thao tác (log còn hạn lưu)»;
  * the titles a user sees carry neither an internal issue code nor a column name.

Delta after the independent review (review-528.md, F-1 / F-3 / F-5), wf 2.3.2:
  * the hour the order was created, when known (the input ``order_created_at``, else the OMS
    ``createdDate`` of a read that returned this order — ``known_created``, derived ONCE in
    ``s01a_scope``), outranks the window the caller gave for the CONCLUSION: an order older than
    the log retention is never «log còn hạn lưu», and a window that starts after the order was
    created does not cover the order (``window_exact`` = 0). The window that is READ is unchanged;
  * a «0 line» card with an inexact window is labelled as «not enough to conclude», not as «log
    not fully read»; the ``log_expired`` reason does not say «từ giờ tạo đơn»;
  * an OMS ``createdDate`` that is not ISO-8601 reads as «unknown» (``s01q.created_at`` = '') and
    can no longer kill the scope step.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations._detect_partition import partition
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests.test_ams_log_trace_oms_steps import GOLDEN, _records
from services.tests.test_ams_log_trace_pack import (
    CTX, TENANT, WF, _bound_steps, _gate as _gate_row, _pack, _run, _scope, _tables,
)

OLD_ORDER = "00000TEST00000003"  # OMS createdDate 2026-11-03T02:15:04Z; the log has no hit
CLAIM = "log còn hạn lưu"


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


# ── the real flow: the order's own creation time reaches the scope ──────────────────────


def _case(case_id: str, **inputs) -> dict:
    base = {"ticket_key": "FADS-9001", "order_code": OLD_ORDER}
    return {"id": case_id, "kind": "no_action_in_log", "as_user": "requester", "approvals": [],
            "mock": {"fixtures": {}}, "trigger": {"type": "run", "inputs": {**base, **inputs}},
            "expect": {"decisions": {"writes": 0}, "evidence": [
                {"conclusion": "outputs.s06_conclusion.decisions", "no_tools": True}]}}


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> dict[str, dict]:
    """The golden config + three cases that give NO window and NO order time: only the OMS read
    can tell when the order was created (the acceptance run's shape)."""
    lines = GOLDEN.read_text("utf-8").splitlines()
    cases = [
        _case("old_order_no_window", as_of="2026-11-20"),   # 17 days old, retention 4
        _case("recent_order_no_window", as_of="2026-11-04"),  # created the day before
        _case("explicit_order_time", as_of="2026-11-20",
              order_created_at="2026-11-19T08:00:00+07:00"),  # the input wins over the OMS
        # review-528 F-1: the caller's window is READ as given, but the OMS says the order is 17
        # days old (retention 4): the window can not vouch for the order
        _case("old_order_given_window", as_of="2026-11-20",
              window_from="2026-11-18", window_to="2026-11-20"),
        _case("old_order_given_events", as_of="2026-11-20", expected_events=[
            {"employee_code": "NV000123", "process_step": 1, "ts": "2026-11-19T10:00:00+07:00"}]),
        _case("recent_order_given_window", as_of="2026-11-04",
              window_from="2026-11-03", window_to="2026-11-04"),  # window covers the order
    ]
    golden = tmp_path_factory.mktemp("w") / "window.jsonl"
    golden.write_text("\n".join([lines[0]] + [json.dumps(c, ensure_ascii=False) for c in cases])
                      + "\n", "utf-8")
    workflows = compile_workflows(_pack(), TENANT, deploy_env="ci")
    _, _, engine = run_golden(golden, golden.parent / "out", workflows, tenant=TENANT)
    # the engine keeps the runs in the order of the cases of the file
    return dict(zip([c["id"] for c in cases], engine.runs.values()))


def _scope_of(run: dict) -> dict:
    return _records(run["outputs"]["s01b_scope"]["decisions"])[0]


def _conclusion(run: dict) -> dict:
    return _records(run["outputs"]["s06_conclusion"]["decisions"])[0]


def _reply(run: dict) -> str:
    return _records(run["outputs"]["s07_reply"]["rows_derived"])[0]["reply"]


def test_the_scope_uses_the_creation_time_the_oms_read_gave(runs):
    scope = _scope_of(runs["old_order_no_window"])
    assert scope["window_mode"] == "oms", scope["window_note"]
    assert scope["oms_created_at"].startswith("2026-11-03T02:15:04"), scope["oms_created_at"]
    assert scope["window_note"] == ""  # not «khoảng tra ước lượng»
    assert runs["old_order_no_window"]["outputs"]["s01p_order_snapshot"]["count"] == 1


def test_an_order_older_than_the_log_retention_concludes_log_expired_not_still_in_retention(runs):
    run = runs["old_order_no_window"]
    assert _conclusion(run)["check_id"] == "log_expired"
    assert CLAIM not in _reply(run)
    assert "đã hết hạn lưu" in _reply(run)


def test_an_expired_log_still_shows_the_order_table_and_the_image(runs):
    run = runs["old_order_no_window"]
    status = {s["step_id"]: s["status"] for s in run["steps"]}
    assert status["s07e_evidence"] == "succeeded"  # H-2: the order is drawn whatever the log gave
    oms = _records(run["outputs"]["s01t_oms_table"]["rows_templated"])
    assert [r["employee_code"] for r in oms[:2]] == ["NV000123", "NV000124"]


def test_a_recent_order_with_no_log_line_still_says_the_log_is_in_retention(runs):
    """The exact window (from the order's creation, inside the retention) is the ONLY case that
    may claim «không có thao tác (log còn hạn lưu)»."""
    run = runs["recent_order_no_window"]
    assert _scope_of(run)["window_mode"] == "oms" and _scope_of(run)["clipped"] == 0
    assert _conclusion(run)["check_id"] == "no_action_in_log"
    assert CLAIM in _reply(run)


def test_an_order_time_given_as_input_wins_over_the_oms_one(runs):
    scope = _scope_of(runs["explicit_order_time"])
    assert scope["window_mode"] == "order"
    assert scope["order_created_at"].startswith("2026-11-19T01:00:00") or (
        scope["order_created_at"].startswith("2026-11-19T08:00:00")), scope["order_created_at"]


@pytest.mark.parametrize("case", ["old_order_given_window", "old_order_given_events"])
def test_a_window_the_caller_gave_cannot_hide_an_order_older_than_the_log(runs, case):
    """review-528 F-1 (the review's own case): order …0003 created 2026-11-03, as_of 2026-11-20,
    window 18→20/11 (or an event of 19/11) ⇒ the log was read as given and is empty, but the
    order is older than the retention ⇒ never «log còn hạn lưu»."""
    run = runs[case]
    scope = _scope_of(run)
    assert scope["window_mode"] in ("input", "events"), scope["window_note"]  # read as given
    assert (scope["window_exact"], scope["head_expired"]) == (0, 1), scope
    assert _conclusion(run)["check_id"] == "log_expired"
    assert CLAIM not in _reply(run)


def test_a_window_that_covers_a_recent_order_still_says_the_log_is_in_retention(runs):
    run = runs["recent_order_given_window"]
    scope = _scope_of(run)
    assert (scope["window_mode"], scope["window_exact"], scope["head_expired"]) == ("input", 1, 0)
    assert _conclusion(run)["check_id"] == "no_action_in_log"
    assert CLAIM in _reply(run)


# ── one gate, one creation time: the wiring ─────────────────────────────────────────────

GATE_COLUMNS = {"log_chain", "anchor_ok", "chain_ok", "env_rows", "env_ok", "chain_rows", "stop"}


def _derivations(step_id: str) -> set[str]:
    return {d["as"] for d in _bound_steps()[step_id]["params"]["derivations"]}


def test_the_read_gate_is_one_step_and_nothing_derives_it_twice():
    assert GATE_COLUMNS <= _derivations("s01n_gate")
    for sid in ("s01a_scope", "s01o_oms_lookup"):
        assert not GATE_COLUMNS & _derivations(sid), sid
    steps = _steps()
    for sid in ("s01a_scope", "s01o_oms_lookup", "s07d_evidence_head"):
        assert "s01n_gate" in steps[sid]["depends_on"], sid
        text = json.dumps(steps[sid]["inputs"], ensure_ascii=False)
        assert "s01a_scope.rows_derived.0.log_chain" not in text, sid
        assert "s01a_scope.rows_derived.0.chain_rows" not in text, sid


def test_the_order_time_has_one_source_and_the_scope_waits_for_the_read():
    steps = _steps()
    assert "s01q_oms_facts" in steps["s01a_scope"]["depends_on"]
    row = steps["s01a_scope"]["inputs"]["rows"][0]
    assert row["order_created_at"] == "${order_created_at || ''}"  # the caller's hour, unchanged
    assert row["oms_created_at"] == "${s01q_oms_facts.rows_derived.0.created_at || ''}"
    # the read decides from the gate alone: it must not wait for the scope that needs its answer
    assert set(steps["s01o_oms_lookup"]["depends_on"]) == {"s01n_gate"}
    assert "created_at" in _derivations("s01q_oms_facts")


def _gate(anchor: str = "ORD00001", **row) -> dict:
    return _gate_row(anchor, _bound_steps(), **row)


@pytest.mark.parametrize(("row", "want"), [
    ({}, ""),
    ({"anchor": ""}, "missing_anchor"),
    ({"anchor": "a OR b"}, "missing_anchor"),
    ({"chain": "vaccine"}, "chain_off"),
])
def test_the_gate_names_the_stop_with_the_scope_verdict_ids(row, want):
    assert _gate(**row)["stop"] == want


def test_the_gate_stop_is_the_scope_verdict_for_every_stop():
    """s01b's three stop rules read the gate's ``stop`` — the verdict and the read can never
    disagree on which input was bad."""
    rules = _bound_steps()["s01b_scope"]["params"]["rules"]
    stops = {r["id"]: r for r in rules if r["id"] in ("missing_anchor", "env_unknown", "chain_off")}
    assert set(stops) == {"missing_anchor", "env_unknown", "chain_off"}
    for sid, rule in stops.items():
        assert [(c["column"], c["value"]) for c in rule["conditions"]] == [("stop", sid)], sid


# ── the conclusion never claims «log còn hạn lưu» for a window it cannot vouch for ──────


def _conclude(**facts) -> list[tuple[str, str]]:
    base = {"all_unavailable": 0, "scope": "search", "log_rows": 0, "user_rows": 0, "main_rows": 0,
            "view_rows": 0, "system_key_rows": 0, "expected_missing": 0,
            "contradicted_expected": 0, "unlike_type_expected": 0, "unverifiable_expected": 0,
            "incomplete_parts": 0, "window_exact": 1, "head_expired": 0, **facts}
    rules = _bound_steps()["s06_conclusion"]["params"]["rules"]
    out = partition(pd.DataFrame([base]), rules, "exceptions", CTX.expr, check_form="conditions")
    return list(zip(out["check_id"], out["reason"]))


def test_no_line_in_an_exact_window_is_the_only_case_that_says_still_in_retention():
    [(check, reason)] = _conclude()
    assert check == "no_action_in_log" and CLAIM in reason


def test_no_line_when_the_window_starts_before_the_retention_floor_is_log_expired():
    [(check, reason)] = _conclude(window_exact=0, head_expired=1)
    assert check == "log_expired" and CLAIM not in reason


def test_no_line_in_an_estimated_or_cut_window_is_not_enough_to_conclude():
    [(check, reason)] = _conclude(window_exact=0, head_expired=0)
    assert check == "log_incomplete" and CLAIM not in reason
    assert "ước lượng" in reason


@pytest.mark.parametrize("facts", [{"user_rows": 3, "main_rows": 0, "view_rows": 3},
                                   {"user_rows": 3, "main_rows": 2}])
def test_a_window_that_found_lines_keeps_its_conclusion(facts):
    """Only the empty-handed conclusion depends on the window: lines that were found stand."""
    [(plain, _)] = _conclude(**facts)
    [(cut, _)] = _conclude(window_exact=0, head_expired=1, **facts)
    assert plain == cut


@pytest.mark.parametrize("scope", ["search", "use_saved"])
def test_every_empty_handed_combination_has_exactly_one_conclusion(scope):
    for exact in (0, 1):
        for expired in (0, 1):
            if exact and expired:
                continue  # an exact window starts inside the retention
            assert len(_conclude(scope=scope, window_exact=exact, head_expired=expired)) == 1


def _scope_row(as_of: str, window_from: str = "", window_to: str = "", **over) -> dict:
    return _scope("00000TEST00000001", as_of, window_from, window_to, **over)


def test_the_scope_says_when_a_window_cannot_vouch_for_the_whole_log():
    exact = _scope_row("2026-11-04", oms_created_at="2026-11-03T02:15:04Z")
    assert (exact["window_mode"], exact["window_exact"], exact["head_expired"]) == ("oms", 1, 0)
    old = _scope_row("2026-11-20", oms_created_at="2026-11-03T02:15:04Z")
    assert (old["window_mode"], old["window_exact"], old["head_expired"], old["clipped"]) == (
        "oms", 0, 1, 1)
    estimate = _scope_row("2026-11-20")
    assert (estimate["window_mode"], estimate["window_exact"], estimate["head_expired"]) == (
        "estimate", 0, 0)
    too_long = _scope_row("2026-11-04", window_from="2026-10-20", window_to="2026-11-03")
    assert (too_long["window_exact"], too_long["head_expired"]) == (0, 1)


def test_what_the_caller_gave_outranks_the_oms_hour_for_the_window_that_is_read():
    """CHANGED by review-528 F-1 (was «…outranks the time the OMS read gave», which also let the
    caller's window decide the conclusion). order_created_at (hand-off) → an explicit window → the
    earliest expected event → the OMS hour → the estimate decide the window that is READ — unchanged.
    What that window may CONCLUDE is decided by the known creation hour: see the tests below."""
    oms = "2026-11-03T02:15:04Z"
    assert _scope_row("2026-11-04", oms_created_at=oms, order_created_at="2026-11-03T05:00:00Z")[
        "window_mode"] == "order"
    given = _scope_row("2026-11-04", oms_created_at=oms, window_from="2026-11-03", window_to="2026-11-03")
    assert (given["window_mode"], given["win_from_text"]) == ("input", "2026-11-03")
    events = {"records": [{"ts_secs": 3000}]}
    assert _scope_row("2026-11-04", oms_created_at=oms, events=events)["window_mode"] == "events"
    assert _scope_row("2026-11-04", oms_created_at=oms)["window_mode"] == "oms"
    assert _scope_row("2026-11-04")["window_mode"] == "estimate"


OLD_OMS = "2026-11-03T02:15:04Z"  # 17 days before 2026-11-20, the retention is 4 days


def _secs(iso: str) -> int:
    """ts_secs as s01e_events gives it: seconds since 2000-01-01 (UTC)."""
    return int((datetime.fromisoformat(iso.replace("Z", "+00:00"))
                - datetime(2000, 1, 1, tzinfo=timezone.utc)).total_seconds())


@pytest.mark.parametrize("given", [
    {"window_from": "2026-11-18", "window_to": "2026-11-20"},
    {"window_from": "2026-11-18"},
    {"events": {"records": [{"ts_secs": _secs("2026-11-19T03:00:00Z")}]}},
], ids=["window", "window_from_only", "events"])
def test_a_known_old_order_is_never_vouched_for_by_a_window_the_caller_gave(given):
    """F-1 invariant: known creation hour earlier than the retention floor ⇒ head_expired = 1 and
    window_exact = 0, whatever window is read ⇒ s06 can only say log_expired for 0 lines."""
    scope = _scope_row("2026-11-20", oms_created_at=OLD_OMS, **given)
    assert scope["window_mode"] in ("input", "events")  # the window that is read is the caller's
    assert (scope["window_exact"], scope["head_expired"]) == (0, 1), scope
    [(check, reason)] = _conclude(window_exact=scope["window_exact"], head_expired=scope["head_expired"])
    assert check == "log_expired" and CLAIM not in reason


def test_the_known_creation_hour_has_one_source_input_first_then_the_oms():
    both = _scope_row("2026-11-20", order_created_at="2026-11-19T01:00:00Z", oms_created_at=OLD_OMS)
    assert "2026-11-19" in str(both["known_created"]) and "01:00:00" in str(both["known_created"])
    assert (both["window_mode"], both["window_exact"], both["head_expired"]) == ("order", 1, 0)
    oms_only = _scope_row("2026-11-20", oms_created_at=OLD_OMS, window_from="2026-11-18")
    assert "2026-11-03" in str(oms_only["known_created"])
    nothing = _scope_row("2026-11-20", window_from="2026-11-18")
    assert str(nothing["known_created"]) in ("", "None", "NaT", "nan")  # nothing known
    # unknown creation hour: the caller's window is all there is (an exact window, as before)
    assert (nothing["window_exact"], nothing["head_expired"]) == (1, 0)


def test_a_window_that_starts_after_the_known_creation_does_not_cover_the_order():
    """Inside the retention, but the order was created before the window starts ⇒ not exact (never
    «log còn hạn lưu»), not expired ⇒ «not enough to conclude»."""
    inside = "2026-11-17T02:00:00Z"  # as_of 2026-11-20, retention 4 days ⇒ floor 2026-11-16
    scope = _scope_row("2026-11-20", oms_created_at=inside, window_from="2026-11-18", window_to="2026-11-20")
    assert (scope["window_exact"], scope["head_expired"]) == (0, 0)
    [(check, reason)] = _conclude(window_exact=0, head_expired=0)
    assert check == "log_incomplete" and CLAIM not in reason
    covered = _scope_row("2026-11-20", oms_created_at=inside, window_from="2026-11-17", window_to="2026-11-20")
    assert (covered["window_exact"], covered["head_expired"]) == (1, 0)


@pytest.mark.parametrize("row", [
    {"window_from": "2026-11-03", "window_to": "2026-11-03"},  # the whole window is before the floor
    {"window_from": "2026-10-25", "window_to": "2026-11-03"},
    {"window_from": "2026-11-18"},
    {"oms_created_at": OLD_OMS},
    {"oms_created_at": OLD_OMS, "window_from": "2026-11-18"},
    {"order_created_at": "2026-11-03T05:00:00Z", "window_from": "2026-11-18"},
    {"window_from": "2026-11-18", "events": {"records": [{"ts_secs": _secs("2026-11-19T03:00:00Z")}]}},
    {},
])
def test_an_exact_window_never_starts_before_the_retention_floor(row):
    """The one invariant s06 relies on: window_exact = 1 ⇒ head_expired = 0 (also for a window that
    lies wholly before the floor, where the read window is not clipped but still expired)."""
    scope = _scope_row("2026-11-20", **row)
    assert not (scope["window_exact"] == 1 and scope["head_expired"] == 1), scope


def test_a_recent_order_with_a_window_that_covers_it_stays_exact():
    scope = _scope_row("2026-11-04", oms_created_at=OLD_OMS, window_from="2026-11-03", window_to="2026-11-04")
    assert (scope["window_exact"], scope["head_expired"]) == (1, 0)


def test_the_scope_facts_reach_the_conclusion():
    facts = _steps()["s06_conclusion"]["inputs"]["facts"][0]
    assert facts["window_exact"] == "${s01b_scope.decisions.0.window_exact}"
    assert facts["head_expired"] == "${s01b_scope.decisions.0.head_expired}"


# ── the titles a user sees: a business sentence, no issue code, no column name ──────────

MAX_TITLE = 120


def _visible_titles() -> dict[str, str]:
    steps = _steps()
    return {r["step"]: steps[r["step"]]["title"] for r in _wf()["definition"]["result_steps"]}


def test_a_table_title_the_user_sees_carries_no_internal_issue_code():
    for sid, title in {**_visible_titles(), **{s: v["title"] for s, v in _steps().items()}}.items():
        assert not re.search(r"#\d+", title), (sid, title)


def test_a_table_title_the_user_sees_is_a_short_sentence_without_column_names():
    for sid, title in _visible_titles().items():
        assert len(title) <= MAX_TITLE, (sid, len(title), title)
        assert not re.search(r"\b[a-z]+_[a-z_]+\b", title), (sid, title)  # ts_utc, listed_action…
        assert "ISO-8601" not in title, (sid, title)


def test_the_technical_note_of_a_shortened_title_moved_to_the_internal_comment():
    notes = " ".join(_pack()["_comment"])
    for sid in ("s04c_timeline", "s04s_saved_timeline", "s07a_derive", "s07a_shown"):
        assert sid in notes, sid


def test_every_step_comes_after_the_steps_it_depends_on():
    """The window now waits for the OMS read, so the scope steps sit after it in the file too
    (the offline engine walks the list; the real one walks depends_on — both must agree)."""
    order = [s["id"] for s in _wf()["definition"]["steps"]]
    position = {sid: i for i, sid in enumerate(order)}
    late = [(s["id"], dep) for s in _wf()["definition"]["steps"]
            for dep in s.get("depends_on", []) if position[dep] >= position[s["id"]]]
    assert late == []


# ── review-528 F-3: the words of the two inexact-window conclusions ──────────────────────


def _check_id_labels() -> dict[str, str]:
    """The labels of the conclusion card (the first result step)."""
    return _wf()["definition"]["result_steps"][0]["value_labels"]["check_id"]


def test_a_zero_line_card_is_not_labelled_as_a_log_that_was_not_fully_read():
    """F-3: log_incomplete is also the verdict of «0 line, inexact window» — no line is unread
    there, so the label says «not enough to conclude» (ONE label, no extra check_id)."""
    labels = _check_id_labels()
    assert labels["log_incomplete"] == "Chưa đủ căn cứ kết luận"
    assert "Chưa đọc hết log" not in labels.values()


def test_the_log_expired_reason_speaks_about_the_window_head_not_the_order_creation():
    [(_, reason)] = _conclude(window_exact=0, head_expired=1)
    assert "đầu khoảng tra nằm trước hạn lưu log" in reason
    assert "từ giờ tạo đơn" not in reason


# ── review-528 F-5: a createdDate the OMS gave that is not ISO-8601 ──────────────────────


def _oms_created_at(created: str, **over) -> str:
    params = _bound_steps()["s01q_oms_facts"]["params"]
    frame = pd.DataFrame([{"anchor": OLD_ORDER, "lookup": [OLD_ORDER], "skip_reason": "",
                           "found": OLD_ORDER, "employees": [], "error": None, "tool_error": None,
                           "reasons": [r for r in _tables()["order_read_reasons"]
                                       if r["chain"] == "fptshop"],
                           "steps": _tables()["order_employee_steps"],
                           "order_created": created, **over}])
    return _run(derive_column.execute(params, frame, CTX)).iloc[0]["created_at"]


@pytest.mark.parametrize("created", ["2026-11-03T02:15:04Z", "2026-11-02T04:23:13.1612345+00:00",
                                     "2026-11-03T09:15:04+07:00", "2026-11-03T02:15:04"])
def test_an_iso_created_date_the_oms_gave_is_kept(created):
    assert _oms_created_at(created) == created


@pytest.mark.parametrize("created", ["not-a-date", "03/11/2026", "2026-13-45T25:61:61Z", "2026-11-03"])
def test_a_created_date_that_is_not_iso_8601_reads_as_unknown_and_never_kills_the_scope(created):
    got = _oms_created_at(created)
    assert got == ""
    scope = _scope_row("2026-11-20", oms_created_at=got)  # does not raise
    assert (scope["window_mode"], scope["window_exact"]) == ("estimate", 0)
    [(check, _)] = _conclude(window_exact=scope["window_exact"], head_expired=scope["head_expired"])
    assert check == "log_incomplete"


def test_a_created_date_is_never_read_from_an_order_the_read_did_not_return():
    assert _oms_created_at("2026-11-03T02:15:04Z", found="OTHER-ORDER") == ""
