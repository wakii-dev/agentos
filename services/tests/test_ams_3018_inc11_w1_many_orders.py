"""#3018 (VADS-35361): an INC-11.1 ticket with SEVERAL order codes is checked, not asked «thiếu Mã đơn hàng» (W1-01 1.121.0, ams_required_fields 1.34.0).

Real ticket (run_a58c31a3b8dd4456, W1-01 1.115.1): three «SO: …» lines ⇒ ``matches`` had all three but ``values.order_code`` was '' ⇒ present 0 ⇒ the ask.
Root fix (design-3018.md §2), ONE place: the table says how many codes a row takes (`max_values`, '' = one, as before; INC-11.1 · order_code = 5) and
`ask_over` is the question over the cap; ``s03r_required_values`` builds the list once (``found`` → ``matches`` / ``order_lists``) and hands the FIRST
(ticket order) as the value and the whole list as ``order_codes``. Pinned here, each red when its part is reverted:

* the scrubbed real ticket: complete, value = first by ticket order (not by sort), whole list in ticket order, hand-off carries it;
* 2 / 5 codes pass, 6 ask `ask_over` (never «thiếu mã đơn»), duplicates are one code, comment codes follow the description's in ticket order;
* every OTHER use case × {0, 1, 2, 6 codes}: the OLD expressions (copied below from 1.115.1) and the new ones give the same values / present / missing;
* the one-order hand-off is the old one plus ``order_codes: None``; every allowed target of the exam hand-off declares the key.
Offline (the real expression engine on the shipped pack); no database."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.activities.handoff_compile import compile_handoff_step
from services.runtime.triggers.targets import check_declared_inputs
from services.runtime.triggers.workflows import handoff_payload
from services.runtime.workflow_resolve import _resolve
from services.tests._pack_step_params import resolved_spec
from services.tests.test_ams_2333_required_data import IMG, W2, _derive, _library, _load, _rows, _run, _steps
from services.tests.test_ams_2333_required_data import _routes, _w1_tables

FIX = json.loads((Path(__file__).parent / "fixtures" / "ams_3018" / "vads_35361_scrubbed.json").read_text("utf-8"))
UC = "INC-11.1"
A, B, C = FIX["ticket_order"]                      # ticket order: …903, …901, …902 (sorted order is 901, 902, 903)
OLD_MATCHES = "[sorted(set([regex_extract(m, p, 1) for m in ((regex_findall(fold_text(text_replace(col['ticket_raw'], ':\\n', ': ')), p) + regex_findall(fold_text(col['text'][:10000]), p)) if p[:10] == '(?P<value>' else (regex_findall(col['ticket_raw'], p) or regex_findall(col['text'][:10000], p)))])) if p else [] for p in col['patterns']]"
OLD_VALUES = "dict([[r['field'], (('' if col['order_mismatch'] == 1 else (col['sr221_order_code'] if col['sr221_order_code'] != '' else (((col['matches'][i] + [''])[0] if len(col['matches'][i]) <= 1 else '') if len(col['summary_order_codes']) == 0 and len(col['desc_order_codes']) == 0 and len(map_value('comments', col, []) or []) == 0 else ''))) if (cell_text(map_value('use_case', col, '')) == 'SR-22.1' and r['field'] == 'order_code') else (((col['matches'][i] + [''])[0] if col['patterns'][i][:10] == '(?P<value>' else (cell_text(map_value(r['field'], col['provided'], '')) or (col['matches'][i] + [''])[0])) if len(col['matches'][i]) <= 1 else ''))] for i, r in enumerate(col['rules']) if col['patterns'][i]] + [[r['field'], cell_text(map_value(r['field'], col['provided']))] for r in col['rules'] if cell_text(map_value('line_pattern', r))])"
VAC21 = "SR-02.1-VAC"                      # #3069: the second use case whose order_code row carries a cap (10)
NEW_ONLY = ("found", "caps", "list_lines", "first_codes", "list_codes", "list_same_len", "order_lists", "over_cap", "order_codes")  # + #3074 list continuation


@pytest.fixture(scope="module")
def lib():
    return _library()


def _row(state: dict) -> dict:
    return state["s03r_required_values"]["rows_derived"][0]


def _code(i: int) -> str:
    return f"9900000000000000000{i:04d}"


def _so(*codes: str) -> str:
    return "\n".join(f"SO: {c}" for c in codes)


def _ticket(lib, text: str, comments=None, summary: str | None = None) -> dict:
    return _run(lib, UC, project="VADS", text=text, comments=comments, attachments=IMG)


def _handoff(state: dict, uc: str = UC) -> dict:
    exam = _steps()["s07c_exam_action"]
    compiled = compile_handoff_step({**exam, "config": {"skill_spec": resolved_spec(exam)}})
    state["s03v_requester_version"] = {"rows_derived": [{"version": "requester-content"}]}
    state["s07b_route"]["rows_mapped"][0]["concludes"] = True
    return handoff_payload(compiled, _resolve(compiled["inputs"], state, fail_loud=True), run_id="offline")["inputs"]


def _target(wid: str) -> dict:
    return next(w for w in _load(W2)["workflows"] if w["id"] == wid)["definition"]


# ── the real ticket ───────────────────────────────────────────────────────────────────────────────────────


def test_the_real_ticket_with_three_so_lines_is_complete_and_hands_over_the_first_by_ticket_order(lib):
    """Was (1.115.1): values.order_code '' / present [0, 1, 1] / missing «mã đơn hàng» ⇒ «thiếu Mã đơn hàng» — red when max_values / the expression is reverted."""
    state = _run(lib, UC, project="VADS", text=FIX["description"], attachments=FIX["attachments"])
    row = _row(state)
    assert FIX["recorded_1_115_1"]["present"] == [0, 1, 1] and FIX["recorded_1_115_1"]["values"]["order_code"] == ""   # what the CI run did
    assert row["matches"][0] == sorted([A, B, C]) and sorted([A, B, C]) != [A, B, C]      # the sorted set loses the ticket order
    assert row["values"] == {"order_code": A, "ticket_code": ""} and row["order_codes"] == [A, B, C]
    assert row["present"] == [1, 1, 1] and row["missing_text"] == "" and state["s03_evaluator"]["verdict"]["blocked"] == 0
    assert row["over_cap"] == [0, 0, 0] and row["caps"] == [5, 0, 0]
    steps = _steps()
    assert _guard_ok(steps, state)
    inputs = _handoff(state)
    assert inputs == {"issue_key": "VADS-1", "project_key": "VADS", "issue_type": "Incident", "order_code": A, "order_codes": [A, B, C], "ticket_code": ""}
    check_declared_inputs(_target("wf_ams_inc_11_1"), inputs)


def _guard_ok(steps: dict, state: dict) -> bool:
    from services.tests.test_ams_2333_required_data import _guard

    return _guard("s07c_exam_action", state) is True and _guard("s05_jira_add_comment", state) is False


@pytest.mark.parametrize("n", [2, 3, 5])
def test_two_to_five_codes_pass_and_the_first_in_ticket_order_is_the_value(lib, n):
    codes = [_code(n - i) for i in range(n)]                 # descending ⇒ the ticket order is not the sorted order
    row = _row(_ticket(lib, _so(*codes)))
    assert row["values"]["order_code"] == codes[0] and row["order_codes"] == codes and row["present"] == [1, 1, 1]


def test_more_than_the_cap_is_not_chosen_and_asks_to_split_the_ticket_never_missing_code(lib):
    state = _ticket(lib, _so(*[_code(i) for i in range(6)]))
    row = _row(state)
    ask_over = next(r["ask_over"] for r in _rows() if (r["use_case"], r["field"]) == (UC, "order_code"))
    assert row["values"]["order_code"] == "" and row["present"] == [0, 1, 1] and row["over_cap"] == [1, 0, 0] and row["order_codes"] is None
    reasons = state["s03b_ask_reasons"]["rows_derived"][0]
    assert reasons["asks"] == [ask_over] == reasons["unique_asks"] and "thiếu" not in reasons["ask_body"].split("làm rõ:")[1]
    assert ask_over in reasons["ask_universe"] and "tối đa 5 mã đơn hàng" in reasons["ask_body"]
    assert state["s03_evaluator"]["verdict"]["blocked"] == 1
    # the question is no ticket text the next scan could read back as a code
    import re

    patterns = [r["pattern"] for r in _rows() if r["source"] == "text" and r["pattern"]]
    assert not [m.group() for p in patterns if (m := re.search(p, reasons["ask_body"])) and m.group()]
    assert _row(_ticket(lib, _so(*[_code(i) for i in range(5)])))["over_cap"] == [0, 0, 0]       # exactly the cap passes


def test_a_repeated_code_is_one_code_and_comment_codes_follow_the_description_in_ticket_order(lib):
    assert _row(_ticket(lib, _so(_code(2), _code(2))))["order_codes"] is None                       # one code ⇒ the old single-order path
    state = _ticket(lib, _so(_code(3), _code(1)), comments=[{"body": _so(_code(2), _code(3))}])
    row = _row(state)
    assert row["order_codes"] == [_code(3), _code(1), _code(2)] and row["values"]["order_code"] == _code(3)


def test_one_code_is_the_old_path_and_only_the_list_key_is_new_in_the_hand_off(lib):
    state = _ticket(lib, "Mã đơn hàng: VAc__One-01\nMã phiếu khám: KhAm_09")
    row = _row(state)
    assert row["values"] == {"order_code": "VAc__One-01", "ticket_code": "KhAm_09"} and row["order_codes"] is None
    assert _handoff(state) == {"issue_key": "VADS-1", "project_key": "VADS", "issue_type": "Incident", "order_code": "VAc__One-01",
                               "order_codes": None, "ticket_code": "KhAm_09"}


def test_every_target_of_the_exam_hand_off_declares_every_key_it_hands_on(lib):
    """`check_declared_inputs` refuses an undeclared key even when None: SR-02.1-VAC / SR-02.2-VAC must declare `order_codes` (handoff_only)."""
    exam = _steps()["s07c_exam_action"]
    inputs = _handoff(_ticket(lib, "Mã đơn hàng: VAc__One-01"))
    assert "order_codes" in exam["params"]["handoff_inputs"] and len(exam["params"]["allowed_targets"]) == 4  # + SR-02.3 VAC (#2088)
    for wid in exam["params"]["allowed_targets"]:
        definition = _target(wid)
        check_declared_inputs(definition, inputs)                                        # raises SpawnRefused on an undeclared key
        declared = next(i for i in definition["inputs"] if i["name"] == "order_codes")
        assert declared["type"] == "array" and declared["required"] is False
        assert bool(declared.get("handoff_only")) == (wid != "wf_ams_inc_11_1")


# ── the table is the data switch ──────────────────────────────────────────────────────────────────────────


def test_only_inc_11_1_and_sr_02_1_vac_order_code_have_a_cap_every_other_row_is_one_code_as_before():
    table = next(t for t in _load(__import__("services.tests.test_ams_2333_required_data", fromlist=["W1"]).W1)["tables"] if t["name"] == "ams_required_fields")
    assert table["version"] == "1.41.1" and [c["name"] for c in table["columns"]][-3:] == ["max_values", "ask_over", "tier"]  # tier stays last (#2086)
    capped = [(r["use_case"], r["field"], r["max_values"], r["ask_over"]) for r in table["rows"] if r["max_values"] or r["ask_over"]]
    assert [c[:3] for c in capped] == [(UC, "order_code", "5"), (VAC21, "order_code", "10")]  # #3069: SR-02.1 VAC up to 10 orders
    assert all("tách ticket" in c[3] and c[2] in c[3] for c in capped)
    assert all("max_values" in r and "ask_over" in r for r in table["rows"])
    # no `if use_case ==` for it in the step: the switch is the data
    exprs = " ".join(d["expr"] for d in _steps()["s03r_required_values"]["params"]["derivations"] if d["as"] in ("caps", "order_lists", "over_cap", "order_codes"))
    assert "INC-11.1" not in exprs and "use_case" not in exprs


def _old_step() -> dict:
    step = copy.deepcopy(_steps()["s03r_required_values"])
    step["params"]["derivations"] = [d for d in step["params"]["derivations"] if d["as"] not in NEW_ONLY or d["as"] == "caps"]  # `row_present` reads caps
    for d in step["params"]["derivations"]:
        d["expr"] = {"matches": OLD_MATCHES, "values": OLD_VALUES}.get(d["as"], d["expr"])
    return step


def _vars(use_case: str, text: str) -> dict:
    steps = _steps()
    vars_ = {"ticket": {"key": "VADS-1"}, "s03r_required_agent_comments": {"rows": []},
             "s01a_jira_get_issue": {"summary": "Ticket mẫu", "description": text, "comments": [], "attachments": IMG, "monitor_email": "m@example.com",
                                     "reporter_name": "nvmau02", "issuetype": "Incident"},
             "s02_detect": {"extraction": {"data": {}}},
             "s07a_project_key": {"rows_derived": [{"use_case": use_case, "route_note": "", "access_username": "", "project_key": "VADS"}]},
             "s07b_route": {"rows_mapped": [{"workflow_id": _routes().get(use_case, ""), "needs_confirmation": 0}]},
             "s08j_access_login_state": {"rows_derived": [{"any_ready": 1}]}}
    for sid in ("s03l_line_values", "s03g_order_guard", "s03r_required"):
        vars_[sid] = {"rows_derived": [_derive(steps[sid], vars_)]}
    return vars_


def _use_cases() -> list[str]:
    return sorted({r["use_case"] for r in _rows()})


@pytest.mark.parametrize("k", [0, 1, 2, 6])
@pytest.mark.parametrize("use_case", _use_cases())
def test_every_other_use_case_gives_what_the_old_expressions_gave(use_case, k):
    """The same row through the 1.115.1 `matches` / `values` and through the new step: values, present, missing_text, matches equal
    wherever the table carries no cap (every row but INC-11.1 · order_code) — SR-22.1 / SR-23.1 / VAC / SR-23.3 ask again as before."""
    vars_ = _vars(use_case, _so(*[_code(i + 1) for i in range(k)]))
    new = _derive(_steps()["s03r_required_values"], vars_)
    old = _derive(_old_step(), vars_)
    if use_case == UC:                      # the capped INC-11.1 row: 0 / 1 code and > cap are old behaviour too
        if 2 <= k <= 5:
            assert new["values"]["order_code"] == _code(1) and new["order_codes"] == [_code(i + 1) for i in range(k)]
            return
        assert new["order_codes"] is None
    if use_case == VAC21:                   # #3069: the SR-02.1 VAC grammar (58 + 21 digits) never matches these codes: as before
        assert new["order_codes"] is None
    for key in ("values", "present", "missing_text", "matches"):
        assert new[key] == old[key], (use_case, k, key)


def test_the_new_derivations_are_the_only_difference_of_the_step_to_1_115_1():
    new = {d["as"]: d["expr"] for d in _steps()["s03r_required_values"]["params"]["derivations"]}
    old = {d["as"]: d["expr"] for d in _old_step()["params"]["derivations"]}
    assert set(new) - set(old) == set(NEW_ONLY) - {"caps"} and set(old) <= set(new)
    assert sorted(k for k in old if old[k] != new[k]) == ["matches", "values"]
