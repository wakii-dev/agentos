"""#2102 after the real acceptance run (run_45d2c4d5e9354730, ci-agentos, wf 2.2.2, 2026-11-15).

Reproduced on CI: order 314381061191793593393161 created 2026-11-02, looked up 2026-11-15, log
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
"""
from __future__ import annotations

import json
import re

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


def test_what_the_caller_gave_outranks_the_time_the_oms_read_gave():
    """order_created_at (hand-off) → an explicit window → the earliest expected event → the OMS
    hour → the estimate: the OMS only fills the hole that used to be an estimate."""
    oms = "2026-11-03T02:15:04Z"
    assert _scope_row("2026-11-04", oms_created_at=oms, order_created_at="2026-11-03T05:00:00Z")[
        "window_mode"] == "order"
    given = _scope_row("2026-11-04", oms_created_at=oms, window_from="2026-11-03", window_to="2026-11-03")
    assert (given["window_mode"], given["win_from_text"]) == ("input", "2026-11-03")
    events = {"records": [{"ts_secs": 3000}]}
    assert _scope_row("2026-11-04", oms_created_at=oms, events=events)["window_mode"] == "events"
    assert _scope_row("2026-11-04", oms_created_at=oms)["window_mode"] == "oms"
    assert _scope_row("2026-11-04")["window_mode"] == "estimate"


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
