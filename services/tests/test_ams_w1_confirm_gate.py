"""#2062 — W1-02 moves a ticket to «1. Confirm» only when its use case NEEDS a confirmation
and the ticket HAS one; a use case that needs none keeps the old behaviour.

The flag is DATA on the route row (``ams_use_case_routes.needs_confirmation``, B 2026-11-13:
SR-10.1 only, another use case opts in on its own row) — no use-case code in the new guards.

Offline, no DB: the pack's expressions run through ``specs.expr_engine`` (as ``column_derive``
does), step inputs through ``executor._resolve_value``, guards through ``specs.guard`` and the
skip reason through ``specs.run_terminal`` — the same functions the engines call.

Red when reverted: each test below.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
W1_01, W1_02 = "wf_ams_w1_01", "wf_ams_w1_02"
TRANSITION_STEPS = ("s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")
NOT_CONFIRMED = ("Ticket chưa được xác nhận đồng ý cấp quyền — giữ nguyên trạng thái, "
                 "chưa chuyển 1. Confirm.")
REPORTER = "nv.mau02"
CONFIRMER = "Trưởng nhóm Mẫu"
COMMENTS = [{"author": REPORTER, "created": None, "body": "Nhờ AMS cấp quyền."},
            {"author": CONFIRMER, "created": None, "body": "OK, tôi đồng ý cấp quyền."}]


def _pack() -> dict:
    return json.loads(PACK.read_text("utf-8"))


def _wf(wf_id: str) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


def _table(name: str) -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == name)


def _tables() -> dict[str, list]:
    return {t["name"]: t["rows"] for t in _pack()["tables"]}


def _route_row(use_case: str) -> dict:
    return next(r for r in _table("ams_use_case_routes")["rows"] if r["use_case"] == use_case)


def _derive(step: dict, row: dict) -> dict:
    """The step's derivations in order on one row, like ``column_derive`` does."""
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _guard(expr: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


def _resolve(value, vars_: dict):
    from services.runtime.executor import _resolve_value

    return _resolve_value(value, vars_, fail_loud=True)


# ── W1-01 ─────────────────────────────────────────────────────────────────────

def _confirm_facts(quote: str, confirmer: str) -> dict:
    """``s08c_confirm_facts`` on the extraction ``(quote, confirmer)`` — its own derivations."""
    row = {"reporter": REPORTER, "reporter_name": "", "comments": COMMENTS,
           "confirmer": confirmer, "quote": quote, "evidence_image": "", "images": None,
           "use_case": "SR-10.1", "confirmers": []}  # #2465 inputs of s08c
    return {"rows_derived": [_derive(_steps(W1_01)["s08c_confirm_facts"], row)]}


VALID = ("OK, tôi đồng ý cấp quyền.", CONFIRMER)
SELF = ("Nhờ AMS cấp quyền.", REPORTER)            # the reporter's own comment
MISSING = ("", "")


def _gate_vars(use_case: str, facts: tuple[str, str] | None, status: str = "0. OPEN",
               monitor: str = "", blocked: int = 0) -> dict:
    """W1-01 blackboard after ``s08k_confirm_gate``; ``facts=None`` ⇒ the s08 steps skipped.
    ``table`` = the pack's rows, as the install binds ``${table.X}`` (#2160: the Open group)."""
    vars_ = {"ticket": {"key": "TADS-1"}, "table": _tables(),
             "s03_evaluator": {"verdict": {"blocked": blocked}},      # #2371
             "s01a_jira_get_issue": {"status": status, "issuetype": "Incident"},
             "s07a_project_key": {"rows_derived": [{"project_key": "TADS"}]},
             "s07b_route": {"rows_mapped": [_route_row(use_case)]},
             "s07d_fields": {"rows_derived": [{"applies": 1, "monitor": monitor,
                                               "monitor_only": False, "pl": "", "epic": "",
                                               "assignee": monitor,
                                               "assignee_from_monitor": True,
                                               # #2259: s07d derives assign_only (R-8) and
                                               # s07e hands it; no Monitor ⇒ False
                                               "assign_only": False}]},
             "s08c_confirm_facts": ({"skipped": True, "guard": "x"} if facts is None
                                    else _confirm_facts(*facts))}
    step = _steps(W1_01)["s08k_confirm_gate"]
    row = _resolve(step["inputs"]["rows"][0], vars_)
    vars_["s08k_confirm_gate"] = {"rows_derived": [_derive(step, row)]}
    final = _steps(W1_01)["s08m_confirm_data"]                      # #2371
    vars_["s08m_confirm_data"] = {"rows_derived": [
        _derive(final, _resolve(final["inputs"]["rows"][0], vars_))]}
    decided = _steps(W1_01)["s07g_chat_decided"]                    # #2380
    vars_["s07g_chat_decided"] = {"rows_derived": [
        _derive(decided, _resolve(decided["inputs"]["rows"][0], vars_))]}
    return vars_


def _gate(vars_: dict) -> dict:
    return vars_["s08k_confirm_gate"]["rows_derived"][0]


def test_only_sr_10_1_and_sr_04_2_need_a_confirmation_in_the_route_table():
    from services.runtime.workforce_seed.pack_tables import table_problems

    assert table_problems(_pack()) == []
    table = _table("ams_use_case_routes")
    assert {"name": "needs_confirmation", "type": "integer"} in table["columns"]
    assert all(r["needs_confirmation"] in (0, 1) for r in table["rows"])
    assert sorted(r["workflow_id"] for r in table["rows"] if r["needs_confirmation"] == 1) == [
        "wf_ams_sr_04_2", "wf_ams_sr_10_1", "wf_ams_sr_20_1"]  # #2465: SR-04.2 opts in on its own row; #2756: SR-20.1 (AD-4)
    assert tuple(int(x) for x in table["version"].split(".")) >= (1, 2, 0)


def test_the_new_gates_read_the_route_flag_not_a_use_case_code():
    w1 = _steps(W1_01)
    for sid in ("s08k_confirm_gate", "s07f_transition_handoff"):
        text = json.dumps(w1[sid], ensure_ascii=False)
        assert "needs_confirmation" in text and "sr_10_1" not in text and "SR-10.1" not in text
    assert w1["s08k_confirm_gate"]["inputs"]["rows"][0]["needs_confirmation"] == \
        "${s07b_route.rows_mapped.0.needs_confirmation || 0}"
    assert "s07b_route.rows_mapped.0.needs_confirmation" in w1["s07f_transition_handoff"]["guard"]
    assert "guard" not in w1["s08k_confirm_gate"]               # decides for every ticket
    w2 = _steps(W1_02)
    for sid in ("s00_run_inputs", *TRANSITION_STEPS):
        assert "sr_10_1" not in json.dumps(w2[sid], ensure_ascii=False), sid


def test_the_fields_hand_off_waits_for_the_gate_and_passes_confirmed():
    w1 = _steps(W1_01)
    early = w1["s07e_fields_handoff"]
    assert "s08k_confirm_gate" in early["depends_on"]
    assert early["params"]["handoff_inputs"]["confirmed"] == \
        "${s08m_confirm_data.rows_derived.0.confirmed}"
    assert set(w1["s08k_confirm_gate"]["depends_on"]) >= {"s08c_confirm_facts"}
    order = list(w1)
    assert order.index("s08c_confirm_facts") < order.index("s08k_confirm_gate") \
        < order.index("s03_evaluator") < order.index("s07e_fields_handoff")  # #2141


@pytest.mark.parametrize("facts,want", [(VALID, True), (SELF, False), (MISSING, False)])
def test_sr_10_1_is_confirmed_only_by_a_valid_confirmation(facts, want):
    gate = _gate(_gate_vars("SR-10.1", facts))
    assert gate["needs"] == 1 and gate["confirmed"] is want


def test_a_use_case_without_the_flag_is_always_confirmed():
    gate = _gate(_gate_vars("INC-21.1", None))      # s08 steps skipped for this route
    assert gate["needs"] == 0 and gate["confirmed"] is True
    assert not gate["transition_due"]


def test_no_monitor_hands_w1_02_the_confirmation_state():
    from services.runtime.triggers.targets import check_declared_inputs

    w1 = _steps(W1_01)
    for facts, want in ((MISSING, False), (VALID, True)):
        vars_ = _gate_vars("SR-10.1", facts, monitor="")
        assert _guard(w1["s07e_fields_handoff"]["guard"], vars_) is True
        assert _guard(w1["s07f_transition_handoff"]["guard"], vars_) is False
        handed = _resolve(w1["s07e_fields_handoff"]["params"]["handoff_inputs"], vars_)
        assert handed["confirmed"] is want
        check_declared_inputs(_wf(W1_02)["definition"], handed)


# ── W1-02 ─────────────────────────────────────────────────────────────────────

def _w1_02_inputs(**kw) -> dict:
    row = {"issue_key": "TADS-1", "monitor": "66096", "assignee": "", "duedate": "",
           "labels": None, "fields_only": True, "handoff_parent": "run_p",
           "assignee_from_monitor": "True", "pl": "PL8. Hệ thống khác", "monitor_only": ""}
    row.update(kw)
    return _derive(_steps(W1_02)["s00_run_inputs"], row)


def _ticket_state(status: str) -> dict:
    """``s02h_ticket_state`` (#2160) on the ticket read: the Open group from its table."""
    step = _steps(W1_02)["s02h_ticket_state"]
    vars_ = {"table": _tables(),
             "s02a_jira_get_issue": {"status": status, "monitor_name": "66096"}}
    return {"rows_derived": [_derive(step, _resolve(step["inputs"]["rows"][0], vars_))]}


def _w1_02_vars(status: str = "0. OPEN", **kw) -> dict:
    return {"s02a_jira_get_issue": {"status": status},
            "s02h_ticket_state": _ticket_state(status),
            "s00_run_inputs": {"rows_derived": [_w1_02_inputs(**kw)]},
            "s07b_transition": {"matched": [{"id": "161"}]},
            "s02e_transform": {"rows_derived": [{"fields": {
                "customfield_11114": {"name": "66096"}, "assignee": {"name": "66096"}}}]}}


def _transitions(vars_: dict) -> dict[str, bool | None]:
    steps = _steps(W1_02)
    return {sid: _guard(steps[sid]["guard"], vars_) for sid in TRANSITION_STEPS}


def _skip_reasons(vars_: dict) -> list[str]:
    from services.runtime.specs.run_terminal import degrade_causes

    step = _steps(W1_02)["s07c_jira_transition"]
    return [text for text, _ in degrade_causes(
        [step], {step["id"]: {"skipped": True, "guard": step["guard"]}}, vars_=vars_)]


def test_a_unconfirmed_sr_10_1_ticket_keeps_its_status_and_still_gets_its_monitor():
    """(a) W1-02 does not run s07c_jira_transition, Monitor / Assignee / PL / Epic still go."""
    steps = _steps(W1_02)
    vars_ = _w1_02_vars(confirmed=False)
    assert vars_["s00_run_inputs"]["rows_derived"][0]["confirmed_run"] is False
    assert _transitions(vars_) == {sid: False for sid in TRANSITION_STEPS}
    assert _guard(steps["s06c_jira_update_issue"]["guard"], vars_) is True
    assert _skip_reasons(vars_) == [NOT_CONFIRMED]


def test_a_confirmed_sr_10_1_ticket_moves_to_confirm():
    """(b)"""
    vars_ = _w1_02_vars(confirmed=True)
    assert _transitions(vars_) == {sid: True for sid in TRANSITION_STEPS}


@pytest.mark.parametrize("extra", [{}, {"confirmed": None}, {"confirmed": True}])
def test_a_run_without_the_flag_transitions_as_before(extra):
    """(c) a use case that needs no confirmation, an older hand-off or a manual run."""
    vars_ = _w1_02_vars(**extra)
    assert _transitions(vars_) == {sid: True for sid in TRANSITION_STEPS}
    # not open: same reason as before, the confirmation one is not added
    closed = _w1_02_vars(status="1. Confirm", **extra)
    assert _transitions(closed)["s07c_jira_transition"] is False
    assert NOT_CONFIRMED not in _skip_reasons(closed)


def test_w1_02_declares_confirmed_with_a_default_of_true():
    item = next(i for i in _wf(W1_02)["definition"]["inputs"] if i["name"] == "confirmed")
    assert (item["type"], item["required"], item["default"]) == ("boolean", False, True)


# ── a later poll: the Monitor is on the ticket, the confirmation arrived ─────

def test_a_ticket_with_a_monitor_confirmed_later_gets_a_transition_only_hand_off():
    from services.runtime.triggers.targets import check_declared_inputs

    w1 = _steps(W1_01)
    step = w1["s07f_transition_handoff"]
    vars_ = _gate_vars("SR-10.1", VALID, monitor="66096")
    assert _gate(vars_)["transition_due"] is True
    assert _guard(step["guard"], vars_) is True
    assert _guard(w1["s07e_fields_handoff"]["guard"], vars_) is False
    assert step["params"]["target_workflow"] == "wf_ams_w1_02"
    # same item key as the fields hand-off: a W1-02 still open or that already moved the
    # ticket dedupes it; an unconfirmed fields run ended degraded, so this one may follow
    assert step["params"]["item_key"] == w1["s07e_fields_handoff"]["params"]["item_key"]
    handed = _resolve(step["params"]["handoff_inputs"], vars_)
    assert handed["transition_only"] is True and handed["confirmed"] is True
    assert handed["monitor"] == "66096"
    check_declared_inputs(_wf(W1_02)["definition"], handed)


@pytest.mark.parametrize("use_case,facts,status,monitor", [
    ("SR-10.1", VALID, "1. Confirm", "66096"),      # already moved: no loop
    ("SR-10.1", VALID, "2. In Progress", "66096"),
    ("SR-10.1", MISSING, "0. OPEN", "66096"),       # still not confirmed
    ("SR-10.1", VALID, "0. OPEN", ""),              # no Monitor yet: s07e's job
    ("INC-21.1", None, "0. OPEN", "66096"),         # use case needs no confirmation
])
def test_no_transition_hand_off_otherwise(use_case, facts, status, monitor):
    step = _steps(W1_01)["s07f_transition_handoff"]
    assert _guard(step["guard"], _gate_vars(use_case, facts, status, monitor)) is False


def test_a_transition_only_run_writes_no_field_and_no_comment():
    steps = _steps(W1_02)
    vars_ = _w1_02_vars(transition_only=True, confirmed=True, fields_only=None)
    derived = vars_["s00_run_inputs"]["rows_derived"][0]
    assert derived["transition_only_run"] is True and derived["fields_only_run"] is True
    assert _guard(steps["s06c_jira_update_issue"]["guard"], vars_) is False
    assert _guard(steps["s06c_jira_update_issue"]["degrade_when_skipped"]["unless"],
                  vars_) is True                      # expected skip, not a degraded run
    for sid in ("s04_narrative", "s06b_jira_add_comment"):
        assert _guard(steps[sid]["guard"], vars_) is False, sid
    # #2135: transition_only runs the own branch behind s05t, never s07a/b/c behind s05
    assert _transitions(vars_) == {sid: False for sid in TRANSITION_STEPS}
    assert _skip_reasons(vars_) == []                 # expected skip, not a degraded run
    # a normal run still writes its fields
    assert _guard(steps["s06c_jira_update_issue"]["guard"], _w1_02_vars()) is True


def test_the_versions_moved():
    def ver(text: str) -> tuple[int, ...]:
        return tuple(int(x) for x in text.split("."))

    assert ver(_wf(W1_01)["version"]) >= (1, 42, 0)   # #2160: Open group from ams_open_statuses
    assert ver(_wf(W1_02)["version"]) >= (1, 20, 0)


@pytest.mark.parametrize("use_case,facts", [("SR-10.1", VALID), ("INC-21.1", None)])
def test_missing_data_hands_w1_02_confirmed_false_whatever_the_gate_says(use_case, facts):
    """#2371: confirmed = confirm gate AND data complete (blocked == 0) — ONE expression for
    every use case; data missing ⇒ W1-02 still sets the Monitor but keeps the status."""
    w1 = _steps(W1_01)
    expr = "${s08m_confirm_data.rows_derived.0.confirmed}"
    for sid in ("s07e_fields_handoff", "s07f_transition_handoff"):
        assert "s08m_confirm_data" in w1[sid]["depends_on"], sid
        assert w1[sid]["params"]["handoff_inputs"]["confirmed"] == expr
    inputs = w1["s07e_fields_handoff"]["params"]["handoff_inputs"]
    complete = _gate_vars(use_case, facts, monitor="", blocked=0)
    blocked = _gate_vars(use_case, facts, monitor="", blocked=1)
    assert _gate(blocked)["confirmed"] is True        # the gate alone cannot see the data
    assert set(w1["s08m_confirm_data"]["depends_on"]) == {"s08k_confirm_gate", "s03_evaluator"}
    assert _resolve(inputs, complete)["confirmed"] is True
    assert _resolve(inputs, blocked)["confirmed"] is False
    step = w1["s07f_transition_handoff"]
    with_monitor = _gate_vars("SR-10.1", VALID, monitor="66096", blocked=1)
    assert _guard(step["guard"], with_monitor) is True
    assert _resolve(step["params"]["handoff_inputs"], with_monitor)["confirmed"] is False


def test_w1_02_handed_confirmed_false_makes_no_transition():
    """#2371 end of the chain: the W1-02 run that W1-01 hands confirmed=false moves nothing."""
    assert set(_transitions(_w1_02_vars(confirmed=False)).values()) == {False}
