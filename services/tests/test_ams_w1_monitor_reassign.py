"""#2160 — a Monitor from outside the AMS team on an Open ticket is re-assigned by AMS, and a PL
placeholder counts as no PL (spec ams-w1-monitor-reassign-pl-placeholder R-1..R-6).

* R-1/R-2: W1-01 ``s07d_fields`` treats a ticket of a configured use case (``applies == 1``,
  OQ-2) in the Open group whose Monitor is not in ``ams_monitors`` as "no Monitor": W1-02 gets
  the card with ``monitor = ''``, no ask-back comment, no use-case hand-off, its own reason. A
  ticket in another status keeps its Monitor; a ticket without Monitor goes to W1-02 as before.
* R-3: the old Assignee does not travel; W1-02 writes Assignee = the Monitor chosen on the card.
* R-4: ``ams_pl_placeholders`` (data, ``fold_text``) — W1-01 falls back to the use case's PL,
  W1-02 drops the placeholder before any lookup / Jira write and says so.
* R-5: Monitor + PL amended on ``s05_approval`` reach ``s06c_jira_update_issue`` and the writes
  are made as the new Monitor (``GoldenEngine._decide`` with ``amendments``).
* R-6: the Open group is ONE table (``ams_open_statuses``) read through a ``status_open`` column.

Offline, no DB: the pack's expressions through ``specs.expr_engine`` (as ``column_derive``),
step inputs through ``executor._resolve_value`` (``${table.X}`` from the pack's own rows), guards
through ``specs.guard``, skip reasons through ``specs.run_terminal``; R-5 on the shared fake
engine (``_golden_fake_engine``) with the real mock contract.

Red when reverted (the pack of ``origin/ci``): every test below.
"""
from __future__ import annotations

import copy
import functools
import json
from pathlib import Path

import pytest

from services.tests._pack_step_params import effective_steps

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
W1_01, W1_02 = "wf_ams_w1_01", "wf_ams_w1_02"
TENANT = "long_chau"
KEY = "TADS-9460"
OUTSIDER = "ngoaiams01"      # a Jira account that is not in ams_monitors (asserted below)
AMS = "70480"                # an ams_monitors username
NEW_MONITOR = "39668"        # the Monitor AMS picks on the W1-02 card
DEFAULT_PL = "PL8. Hệ thống khác"   # SR-10.1's PL in ams_use_case_fields
ASK_BACK = ("s04_approval", "s05_jira_add_comment")
TRANSITIONS = ("s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")
CONFIRM_BRANCH = ("s07t1_jira_get_transitions", "s07t2_transition", "s07t3_jira_transition")
NO_MONITOR = "Ticket chưa có Monitor — đã chuyển AMS gắn Monitor."
REASSIGN = ("Monitor {m} không thuộc đội AMS (ticket đang {s}) — đã chuyển AMS gắn lại "
            "Monitor.")
SOURCE = "Monitor {m} không thuộc đội AMS, ticket đang {s} — AMS gắn lại Monitor ở phiếu W1-02"
CARD_HEAD = "AMS xác nhận đề xuất phân loại (chế độ đề xuất)"
CARD_HINT = "\n\nDuyệt để ghi lên Jira; Từ chối nếu kết luận chưa đúng."  # #2361
CARD_NOTE = ("\n\nMonitor hiện tại trên ticket: {m} — không thuộc đội AMS, ticket đang {s}: "
             "AMS chọn Monitor mới.")
NOT_OPEN = "Ticket đang ở trạng thái {s} (không phải Open/Re-Open) — giữ nguyên trạng thái."


@functools.lru_cache(maxsize=1)
def _pack() -> dict:
    return json.loads(PACK.read_text("utf-8"))


def _wf(wf_id: str) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in effective_steps(_wf(wf_id)["definition"]["steps"])}


def _tables() -> dict[str, list]:
    """``${table.X}`` as the install binds it (``data_flow.bind_tables``): the pack's rows."""
    return copy.deepcopy({t["name"]: t["rows"] for t in _pack()["tables"]})


def _route(use_case: str) -> dict:
    return next(r for r in _tables()["ams_use_case_routes"] if r["use_case"] == use_case)


def _derive(step: dict, row: dict) -> dict:
    """The step's derivations in order on one row, like ``column_derive`` does."""
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _resolve(value, vars_: dict):
    from services.runtime.executor import _resolve_value

    return _resolve_value(value, vars_, fail_loud=True)


def _guard(expr: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


def _skip_reasons(step: dict, vars_: dict) -> list[str]:
    from services.runtime.specs.run_terminal import degrade_causes

    return [text for text, _ in degrade_causes(
        [step], {step["id"]: {"skipped": True, "guard": step["guard"]}}, vars_=vars_)]


# ── W1-01 blackboard: s07d_fields + s08k_confirm_gate from their own inputs ──

def _w1_01(status: str, monitor: str, *, use_case: str = "SR-10.1", ticket_pl=None,
           assignee: str = "", blocked: int = 0, tables: dict | None = None) -> dict:
    vars_ = {"ticket": {"key": KEY}, "table": tables or _tables(),
             "s01a_jira_get_issue": {"status": status, "monitor_name": monitor,
                                     "pl": ticket_pl, "assignee_name": assignee,
                                     "issuetype": "Incident"},
             "s07a_project_key": {"rows_derived": [{"project_key": "TADS", "use_case": use_case,
                                                    "route_reason": ""}]},
             "s07b_route": {"rows_mapped": [_route(use_case)]},
             "s08c_confirm_facts": {"skipped": True, "guard": "x"},
             "s03_evaluator": {"verdict": {"blocked": blocked, "reasons_text": ""}},
             "s05a_ask_text": {"rows_derived": [{"posted_before": 0, "monitor_email": ""}]}}
    # #2451: s07e reads s08m_confirm_data (#2371) and s07g_chat_decided (#2380, 9a4b335b)
    for sid in ("s07d_fields", "s08k_confirm_gate", "s08m_confirm_data",
                "s07g_chat_decided"):
        step = _steps(W1_01)[sid]
        vars_[sid] = {"rows_derived": [_derive(step, _resolve(step["inputs"]["rows"][0],
                                                               vars_))]}
    return vars_


def _fields(vars_: dict) -> dict:
    return _row(vars_, "s07d_fields")


def _w1_01_guard(sid: str, vars_: dict) -> bool | None:
    return _guard(_steps(W1_01)[sid]["guard"], vars_)


def _confirmed_later(vars_: dict) -> dict:
    """The same ticket on a poll where the confirmation has arrived (s07f's own trigger)."""
    gate = {**_row(vars_, "s08k_confirm_gate"), "transition_due": True,
            "confirmed": True}
    return {**vars_, "s08k_confirm_gate": {"rows_derived": [gate]}}


def _handed(vars_: dict) -> dict:
    """What ``s07e_fields_handoff`` hands W1-02 — checked against W1-02's declared inputs."""
    from services.runtime.triggers.targets import check_declared_inputs

    handed = _resolve(_steps(W1_01)["s07e_fields_handoff"]["params"]["handoff_inputs"], vars_)
    check_declared_inputs(_wf(W1_02)["definition"], handed)
    return handed


# ── W1-02 pieces ─────────────────────────────────────────────────────────────

def _s00(tables: dict | None = None, **inputs) -> dict:
    """``s00_run_inputs`` on the run inputs ``inputs`` (its own bindings, table bound)."""
    step = _steps(W1_02)["s00_run_inputs"]
    vars_ = {"table": tables or _tables(), "issue_key": KEY, **inputs}
    return _derive(step, _resolve(step["inputs"]["rows"][0], vars_))


def _ticket_state(status: str, monitor: str, tables: dict | None = None) -> dict:
    step = _steps(W1_02)["s02h_ticket_state"]
    vars_ = {"table": tables or _tables(),
             "s02a_jira_get_issue": {"status": status, "monitor_name": monitor}}
    return _derive(step, _resolve(step["inputs"]["rows"][0], vars_))


def _w1_02_vars(status: str, tables: dict | None = None, **inputs) -> dict:
    run = {"monitor": AMS, "fields_only": True, "confirmed": True, **inputs}
    return {"s00_run_inputs": {"rows_derived": [_s00(tables, **run)]},
            "s02a_jira_get_issue": {"status": status},
            "s02h_ticket_state": {"rows_derived": [_ticket_state(status, AMS, tables)]},
            "s07b_transition": {"matched": [{"id": "161"}]},
            "s07t2_transition": {"matched": [{"id": "161"}]}}


def _w1_02_verdicts(vars_: dict, sids) -> dict[str, bool | None]:
    steps = _steps(W1_02)
    return {sid: _guard(steps[sid]["guard"], vars_) for sid in sids}


def _card(vars_: dict) -> dict:
    """``s05_approval.payload`` resolved as the approval resolver does."""
    from services.runtime.executor import _resolve_value
    from services.runtime.specs.text_render import resolve_display

    return resolve_display(_steps(W1_02)["s05_approval"]["payload"], vars_, _resolve_value)


# ── the configuration: two tables, no hardcoded list, no per-string `if` ──────

def test_the_open_group_and_the_pl_placeholders_are_pack_tables():
    from services.runtime.workforce_seed.pack_tables import table_problems

    assert table_problems(_pack()) == []
    tables = {t["name"]: t for t in _pack()["tables"]}
    assert tables["ams_open_statuses"]["columns"] == [{"name": "status", "type": "string"}]
    assert [r["status"] for r in tables["ams_open_statuses"]["rows"]] == ["0. OPEN",
                                                                         "8. Re-Open"]
    assert tables["ams_pl_placeholders"]["columns"] == [{"name": "value", "type": "string"}]
    assert [r["value"] for r in tables["ams_pl_placeholders"]["rows"]] == [
        "Yet to assigned", "Yet to assign", "None", "Yet to be assigned"]
    team = {r["username"] for r in tables["ams_monitors"]["rows"]}
    assert OUTSIDER not in team and {AMS, NEW_MONITOR} <= team
    # R-6: no hardcoded Open list left; R-4: no `if` per placeholder string in an expression
    assert "['0. OPEN', '8. Re-Open']" not in PACK.read_text("utf-8")
    text = json.dumps([_wf(W1_01), _wf(W1_02)], ensure_ascii=False)
    for literal in ("'0. OPEN'", "'8. Re-Open'", "Yet to", "'None'"):
        assert literal not in text, literal


def test_every_open_guard_reads_the_derived_status_open_column():
    w1, w2 = _steps(W1_01), _steps(W1_02)
    assert w1["s07d_fields"]["inputs"]["rows"][0]["open_cfg"] == "${table.ams_open_statuses}"
    assert w1["s08k_confirm_gate"]["inputs"]["rows"][0]["open_cfg"] == \
        "${table.ams_open_statuses}"
    assert w2["s02h_ticket_state"]["inputs"]["rows"][0]["open_cfg"] == \
        "${table.ams_open_statuses}"
    assert w2["s02h_ticket_state"]["depends_on"] == ["s02a_jira_get_issue"]
    for sid in TRANSITIONS + CONFIRM_BRANCH:
        assert w2[sid]["guard"].startswith("s02h_ticket_state.rows_derived.0.status_open "), sid
        assert "s02a_jira_get_issue.status" not in w2[sid]["guard"], sid
    for sid in ("s07c_jira_transition", "s07t3_jira_transition"):
        for case in w2[sid]["degrade_when_skipped"]["cases"]:
            assert "s02a_jira_get_issue.status in" not in case["when"], sid
    for card in ("s05_approval", "s05t_confirm_approval"):  # the guards behind them read it
        assert "s02h_ticket_state" in w2[card]["depends_on"], card


# ── R-1: Open / Re-Open + a Monitor outside AMS ⇒ AMS re-assigns on the card ──

@pytest.mark.parametrize("status", ["0. OPEN", "8. Re-Open"])
def test_an_outside_monitor_on_an_open_ticket_goes_to_the_w1_02_card(status):
    vars_ = _w1_01(status, OUTSIDER)
    got = _fields(vars_)
    assert got["applies"] == 1 and got["status_open"] is True
    assert got["monitor_in_ams"] is False and got["monitor_reassign"] is True
    assert (got["monitor"], got["monitor_prev"]) == ("", OUTSIDER)
    assert got["monitor_source"] == SOURCE.format(m=OUTSIDER, s=status)
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True
    assert _w1_01_guard("s07c_action", vars_) is False            # no use-case hand-off
    assert _w1_01_guard("s07f_transition_handoff", _confirmed_later(vars_)) is False
    assert _skip_reasons(_steps(W1_01)["s07c_action"], vars_) == [
        REASSIGN.format(m=OUTSIDER, s=status)]
    handed = _handed(vars_)
    assert (handed["monitor"], handed["assignee"]) == ("", "")
    assert handed["pl"] == DEFAULT_PL and handed["fields_only"] is True


@pytest.mark.parametrize("status", ["0. OPEN", "8. Re-Open"])
def test_an_outside_monitor_is_not_asked_back_and_an_ams_one_still_is(status):
    """Missing info: the outside Monitor gets no comment in its name (no card, no comment);
    the same ticket with an AMS Monitor is asked back as before (control)."""
    outside = _w1_01(status, OUTSIDER, blocked=1)
    inside = _w1_01(status, AMS, assignee=AMS, blocked=1)
    for sid in ASK_BACK:
        assert _w1_01_guard(sid, outside) is False, sid
        assert _w1_01_guard(sid, inside) is True, sid
    assert _skip_reasons(_steps(W1_01)["s07c_action"], outside) == [
        REASSIGN.format(m=OUTSIDER, s=status)]


def test_a_reopened_monitor_only_ticket_is_reassigned_without_pl_or_assignee():
    """INC-03.1 (``monitor_only``): re-assigned like any configured use case; W1-02 still gets
    no PL and no Assignee (#2054)."""
    vars_ = _w1_01("8. Re-Open", OUTSIDER, use_case="INC-03.1", ticket_pl=["PL1.2"])
    got = _fields(vars_)
    assert got["monitor_only"] is True and got["monitor_reassign"] is True
    assert (got["monitor"], got["monitor_prev"], got["pl"], got["assignee"]) == (
        "", OUTSIDER, "", "")
    assert got["assignee_from_monitor"] is False
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True
    assert _w1_01_guard("s07c_action", vars_) is False
    handed = _handed(vars_)
    assert handed["monitor_only"] is True and handed["monitor"] == "" and handed["pl"] == ""
    s00 = _s00(**{k: handed[k] for k in ("pl", "assignee", "monitor_only",
                                         "assignee_from_monitor")}, monitor=NEW_MONITOR)
    assert s00["assignee_in"] is None and s00["pl_list"] == []


# ── R-2: other statuses keep the Monitor; no Monitor ⇒ as before ──────────────

# #2993 R-13: the Monitor rule follows ams_todo_statuses; 1. Confirm is To Do ⇒ re-assigned
# (test_ams_2993_monitor_assignee_rule), only statuses outside To Do keep it
@pytest.mark.parametrize("status", ["2. In Progress"])
def test_an_outside_monitor_on_a_ticket_not_open_is_kept(status):
    vars_ = _w1_01(status, OUTSIDER, assignee=OUTSIDER)
    got = _fields(vars_)
    assert got["status_open"] is False and got["monitor_reassign"] is False
    assert (got["monitor"], got["monitor_prev"]) == (OUTSIDER, "")
    assert got["monitor_source"] == "giữ Monitor đang có trên ticket"
    assert _w1_01_guard("s07e_fields_handoff", vars_) is False
    assert _w1_01_guard("s07c_action", vars_) is True
    blocked = _w1_01(status, OUTSIDER, assignee=OUTSIDER, blocked=1)
    assert [_w1_01_guard(sid, blocked) for sid in ASK_BACK] == [True, True]


def test_an_ams_monitor_on_an_open_ticket_is_kept():
    vars_ = _w1_01("0. OPEN", AMS, assignee=AMS)
    got = _fields(vars_)
    assert got["monitor_in_ams"] is True and got["monitor_reassign"] is False
    assert (got["monitor"], got["monitor_prev"]) == (AMS, "")
    assert _w1_01_guard("s07e_fields_handoff", vars_) is False
    assert _w1_01_guard("s07c_action", vars_) is True
    assert _w1_01_guard("s07f_transition_handoff", _confirmed_later(vars_)) is True


@pytest.mark.parametrize("status", ["0. OPEN", "1. Confirm"])
def test_a_ticket_without_monitor_goes_to_w1_02_in_every_status(status):
    vars_ = _w1_01(status, "")
    got = _fields(vars_)
    assert (got["monitor"], got["monitor_prev"], got["monitor_reassign"]) == ("", "", False)
    assert got["monitor_source"] == "ticket chưa có Monitor — AMS gắn Monitor ở phiếu W1-02"
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True
    assert _w1_01_guard("s07c_action", vars_) is False
    assert _skip_reasons(_steps(W1_01)["s07c_action"], vars_) == [NO_MONITOR]


def test_a_use_case_without_a_fields_row_gets_the_monitor_gate_too():
    """OQ-2 (B 2026-11-17): R-1 only where W1-01 looks after the Monitor (``applies == 1``).
    #2332 (spec ams-use-case-contract R-1, B 2026-11-19): W1-01 looks after the Monitor for EVERY
    routed use case (``applies`` = has a route), not only one with an ``ams_use_case_fields`` row
    — so an outside Monitor on an Open ticket of such a use case is re-assigned at W1-02 first
    (was: straight to the use case, ask-back as the outsider)."""
    tables = _tables()
    configured = {r["use_case"] for r in tables["ams_use_case_fields"]}
    use_case = next(r["use_case"] for r in tables["ams_use_case_routes"]
                    if r["workflow_id"] and r["use_case"] not in configured)
    vars_ = _w1_01("0. OPEN", OUTSIDER, use_case=use_case)
    got = _fields(vars_)
    assert got["applies"] == 1 and got["monitor_reassign"] is True
    assert (got["monitor"], got["monitor_prev"]) == ("", OUTSIDER)
    assert got["monitor_source"].startswith(f"Monitor {OUTSIDER} không thuộc đội AMS")
    assert (got["pl"], got["epic"], got["assignee"]) == ("", "", "")   # no fields row
    assert got["fields_note"].startswith("chưa có cấu hình PL/Epic")
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True      # W1-02 re-assigns first
    assert _w1_01_guard("s07c_action", vars_) is False
    blocked = _w1_01("0. OPEN", OUTSIDER, use_case=use_case, blocked=1)
    assert [_w1_01_guard(sid, blocked) for sid in ASK_BACK] == [False, False]
    # an AMS Monitor ⇒ straight to the use case, as before
    ams = _w1_01("0. OPEN", AMS, use_case=use_case)
    # #2993 R-13: empty Assignee ⇒ W1-02 also sets Assignee = Monitor (s07e was False)
    assert _w1_01_guard("s07e_fields_handoff", ams) is True
    assert _w1_01_guard("s07c_action", ams) is True


# ── R-3: the Assignee follows the new Monitor, not the old one ────────────────

@pytest.mark.parametrize("ticket_assignee", [OUTSIDER, ""])
def test_the_old_assignee_does_not_travel_when_the_monitor_is_reassigned(ticket_assignee):
    vars_ = _w1_01("0. OPEN", OUTSIDER, assignee=ticket_assignee)
    got = _fields(vars_)
    assert got["assignee"] == "" and got["assignee_from_monitor"] is True
    assert got["assign_pending"] is False
    handed = _handed(vars_)
    assert handed["assignee"] == "" and handed["assignee_from_monitor"] is True
    # W1-02: the card's Monitor becomes the Assignee (s00 runs again on the amendment)
    assert _s00(monitor=NEW_MONITOR, assignee=handed["assignee"],
                assignee_from_monitor=handed["assignee_from_monitor"])["assignee_in"] == \
        NEW_MONITOR


# ── R-4: a PL placeholder counts as no PL ─────────────────────────────────────

@pytest.mark.parametrize("ticket_pl", [
    "Yet to assigned", "yet to ASSIGN", "None", ["Yet to assigned"], ["None", "Yet to assign"],
    "Yet to be assigned", ["Yet to be assigned"],  # #2192: the value Jira really returns
])
def test_w1_01_a_placeholder_pl_takes_the_use_case_default(ticket_pl):
    got = _fields(_w1_01("1. Confirm", AMS, assignee=AMS, ticket_pl=ticket_pl))
    assert got["ticket_pl_real"] == []
    assert (got["pl"], got["pl_source"]) == (DEFAULT_PL, "PL mặc định của use case")


def test_w1_01_a_real_pl_next_to_a_placeholder_is_kept_alone():
    got = _fields(_w1_01("1. Confirm", AMS, assignee=AMS,
                         ticket_pl=["PL3. Bán hàng", "Yet to assigned"]))
    assert got["ticket_pl_real"] == ["PL3. Bán hàng"]
    assert (got["pl"], got["pl_source"]) == ("PL3. Bán hàng", "giữ PL đang có trên ticket")


@pytest.mark.parametrize("pl,kept,dropped", [
    ("Yet to assigned", [], ["Yet to assigned"]),
    ("Yet to be assigned", [], ["Yet to be assigned"]),  # #2192
    ("Yet to assigned\nPL8. Hệ thống khác", ["PL8. Hệ thống khác"], ["Yet to assigned"]),
    ("none\nPL3. Bán hàng", ["PL3. Bán hàng"], ["none"]),
    ("PL3. Bán hàng", ["PL3. Bán hàng"], []),
])
def test_w1_02_drops_a_placeholder_before_any_lookup(pl, kept, dropped):
    got = _s00(monitor=AMS, pl=pl)
    assert got["pl_list"] == kept and got["pl_dropped"] == dropped
    assert got["pl_first"] == (kept or [""])[0] and got["pl_all"] == "\n".join(kept)
    steps = _steps(W1_02)
    assert steps["s02e_transform"]["inputs"]["rows"][0]["pl_dropped"] == \
        "${s00_run_inputs.rows_derived.0.pl_dropped?}"
    # #2335 (R-5 / R-6): the PL is printed on the card (s02e.card_plan_note), not the comment —
    # from the filtered list, never the raw input
    assert steps["s02e_transform"]["inputs"]["rows"][0]["pl_all"] == \
        "${s00_run_inputs.rows_derived.0.pl_all || ''}"
    plan = next(d for d in steps["s02e_transform"]["params"]["derivations"]
                if d["as"] == "card_plan_note")["expr"]
    assert "cell_text(col['pl_all'])" in plan
    body = steps["s06b_jira_add_comment"]["params"]["comment_body"]
    assert "${pl ||" not in body and "pl_all" not in body


def test_a_placeholder_added_to_the_table_is_dropped_without_an_expression_change():
    more = _tables()
    more["ams_pl_placeholders"].append({"value": "N/A"})
    assert _fields(_w1_01("1. Confirm", AMS, assignee=AMS, ticket_pl=["n/a"],
                          tables=more))["pl"] == DEFAULT_PL
    assert _fields(_w1_01("1. Confirm", AMS, assignee=AMS, ticket_pl=["n/a"]))["pl"] == "n/a"
    got = _s00(more, monitor=AMS, pl="N/A\nPL3. Bán hàng")
    assert (got["pl_list"], got["pl_dropped"]) == (["PL3. Bán hàng"], ["N/A"])
    assert _s00(monitor=AMS, pl="N/A\nPL3. Bán hàng")["pl_list"] == ["N/A", "PL3. Bán hàng"]


# ── R-6: one Open group, read everywhere through status_open ──────────────────

@pytest.mark.parametrize("status,is_open", [
    ("0. OPEN", True), ("8. Re-Open", True), ("1. Confirm", False), ("", False)])
def test_the_open_group_gives_the_same_answer_as_before(status, is_open):
    # #2494: owner 2026-11-26 keeps fields-only Open; preserve coverage on the non-fields lane.
    gate = _w1_01(status, AMS, assignee=AMS)["s08k_confirm_gate"]["rows_derived"][0]
    assert gate["status_open"] is is_open
    assert _ticket_state(status, AMS)["status_open"] is is_open
    assert _w1_02_verdicts(_w1_02_vars(status, fields_only=False), TRANSITIONS) == dict.fromkeys(TRANSITIONS,
                                                                               is_open)
    only = _w1_02_vars(status, transition_only=True)
    assert _w1_02_verdicts(only, CONFIRM_BRANCH) == dict.fromkeys(CONFIRM_BRANCH, is_open)


def test_a_status_added_to_the_open_table_moves_every_open_rule():
    more = _tables()
    more["ams_open_statuses"].append({"status": "9. Pending"})
    # #2993 R-13: the re-assign rule reads ams_todo_statuses (was ams_open_statuses)
    more["ams_todo_statuses"].append({"status": "9. Pending"})
    status = "9. Pending"
    # W1-01: the re-assign rule and the confirm gate
    assert _fields(_w1_01(status, OUTSIDER, tables=more))["monitor_reassign"] is True
    assert _fields(_w1_01(status, OUTSIDER))["monitor_reassign"] is False
    assert _w1_01(status, AMS, tables=more)["s08k_confirm_gate"]["rows_derived"][0][
        "status_open"] is True
    assert _w1_01(status, AMS)["s08k_confirm_gate"]["rows_derived"][0]["status_open"] is False
    # #2494: owner 2026-11-26 keeps fields-only Open; check the non-fields Confirm rule here.
    assert _w1_02_verdicts(_w1_02_vars(status, more, fields_only=False), TRANSITIONS) == \
        dict.fromkeys(TRANSITIONS, True)
    held = _w1_02_vars(status, fields_only=False)
    assert _w1_02_verdicts(held, TRANSITIONS) == dict.fromkeys(TRANSITIONS, False)
    assert _skip_reasons(_steps(W1_02)["s07c_jira_transition"], held) == [
        NOT_OPEN.format(s=status)]


# ── R-1 on the W1-02 card: the old Monitor and why ────────────────────────────

def _card_vars(status: str, monitor: str) -> dict:
    return {"issue_key": KEY,
            "s02a_jira_get_issue": {"summary": "Ticket mẫu", "status": status,
                                    "monitor_name": monitor or None},
            "s02h_ticket_state": {"rows_derived": [_ticket_state(status, monitor)]},
            "s02e_transform": {"rows_derived": [{"ticket_note_block": ""}]},
            "s00_run_inputs": {"rows_derived": [{"card_title_run": "[AUTO ASSIGN] Gắn trường monitor"}]}}


@pytest.mark.parametrize("status", ["0. OPEN", "8. Re-Open"])
def test_the_w1_02_card_names_the_outside_monitor_and_why(status):
    state = _ticket_state(status, OUTSIDER)
    assert state["monitor_outside"] is True
    card = _card(_card_vars(status, OUTSIDER))
    assert card["summary"] == CARD_HEAD + CARD_NOTE.format(m=OUTSIDER, s=status) + CARD_HINT
    assert card["ticket_view"]["monitor"] == OUTSIDER


# #2993 R-13: 1. Confirm is To Do ⇒ an outsider gets the note; 2. In Progress does not
@pytest.mark.parametrize("status,monitor", [
    ("0. OPEN", AMS), ("2. In Progress", OUTSIDER), ("0. OPEN", "")])
def test_the_w1_02_card_has_no_note_otherwise(status, monitor):
    assert _ticket_state(status, monitor)["monitor_outside"] is False
    assert _card(_card_vars(status, monitor))["summary"] == CARD_HEAD + CARD_HINT


# ── R-3 / R-4 / R-5 through the card: GoldenEngine._decide with amendments ────

EDIT_ITEMS = [
    {"id": "duedate", "name": "Due Date", "schema_type": "date", "allowed_values": []},
    {"id": "labels", "name": "Labels", "schema_type": "array", "allowed_values": []},
    {"id": "assignee", "name": "Assignee", "schema_type": "user", "allowed_values": []},
    # a placeholder IS an allowed option on Jira (OQ-1): only the pack's filter keeps it out
    {"id": "customfield_10530", "name": "PL", "schema_type": "array", "allowed_values": [
        {"id": "31030", "value": "PL3. Bán hàng"}, {"id": "31031", "value": DEFAULT_PL},
        {"id": "31032", "value": "Yet to assigned"}]},
    {"id": "customfield_11114", "name": "Monitor", "schema_type": "user",
     "allowed_values": []}]


def _jira_issue(status: str, monitor: str) -> dict:
    return {"key": KEY, "summary": f"Ticket mẫu {KEY}", "issuetype": "Incident",
            "status": status, "priority": "High", "assignee": None, "reporter": "nv.mau02",
            "monitor_name": monitor or None, "created": "2026-10-20T09:15:00.000+0700",
            "updated": "2026-10-20T09:15:00.000+0700", "duedate": None, "labels": [],
            "description": "Nhờ AMS cấp quyền (mẫu).", "comments": [], "attachments": [],
            "links": []}


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(json.loads(PACK.read_text("utf-8")), TENANT)


def _row(view: dict, step: str) -> dict:
    """``<step>.rows_derived.0`` through the golden scorer's own path reader."""
    from services.runtime.ai.eval.workflow_golden_data import resolve_path

    found, row = resolve_path(view, f"{step}.rows_derived.0")
    assert found, f"{step}.rows_derived.0 missing"
    return row


def _recording_mocks():
    from services.tests._golden_fake_engine import GoldenMocks

    class Recording(GoldenMocks):
        def __init__(self) -> None:
            super().__init__({})
            self.calls: list[tuple[str, str, dict]] = []

        def run(self, server, tool, arguments, **kw):
            self.calls.append((server, tool, dict(arguments)))
            return super().run(server, tool, arguments, **kw)

    return Recording()


def _card_run(definitions, handed: dict, *, status: str, ticket_monitor: str,
              amend: dict) -> tuple[dict, object, dict]:
    """W1-02 run on ``handed`` (W1-01's own hand-off), approved on the card with ``amend``:
    ``(run, mocks, blackboard at the card)``."""
    from tools.mcp_mock.reflects import forget_servers

    from services.tests._golden_fake_engine import GoldenEngine

    forget_servers({"jira-write"})  # a fresh engine numbers its runs from run_001 again
    mocks = _recording_mocks()
    mocks.state("jira").seed_records([{"key": KEY, "outputs": {
        "jira_get_issue": _jira_issue(status, ticket_monitor),
        "jira_get_edit_fields": {"items": EDIT_ITEMS}}}])
    engine = GoldenEngine(definitions, mocks, tenant=TENANT)
    wid = next(k for k, c in definitions.items() if c.canonical == W1_02)
    started = engine._start({"workflow_id": wid, "inputs": handed}, "finance.lead").json()
    run = engine.runs[started["run_id"]]
    assert run["status"] == "awaiting_approval", run["error"]
    assert [a["step_id"] for a in run["approvals"]] == ["s05_approval"]
    at_card = dict(engine._state[run["run_id"]]["vars"])
    decided = engine._decide(run["approvals"][0]["approval_id"],
                             {"status": "approved", "amendments": amend}, "ams.approver")
    assert decided.status_code == 200, decided.json()
    assert run["status"] == "succeeded", run["error"]
    return run, mocks, at_card


def _updates(mocks) -> list[dict]:
    return [w["arguments"] for w in mocks.state("jira-write").stats()["writes"]
            if w["tool"] == "jira-write.jira_update_issue"]


def _sr10_hand_off(**override) -> dict:
    """W1-01's hand-off for an SR-10.1 ticket at «0. OPEN» with a Monitor outside AMS; the
    confirmation already given (so the run goes to its end)."""
    return {**_handed(_w1_01("0. OPEN", OUTSIDER, assignee=OUTSIDER)), "confirmed": True,
            **override}


def test_r5_monitor_and_pl_amended_on_the_card_reach_the_jira_write(definitions):
    from services.runtime.step_for_each import child_step

    handed = _sr10_hand_off()
    assert (handed["monitor"], handed["assignee"], handed["pl"]) == ("", "", DEFAULT_PL)
    run, mocks, at_card = _card_run(
        definitions, handed, status="0. OPEN", ticket_monitor=OUTSIDER,
        amend={"monitor": NEW_MONITOR, "pl": f"PL3. Bán hàng\n{DEFAULT_PL}"})
    # R-1 on the real path: the card was opened with the old Monitor and the reason
    assert _row(at_card, "s02h_ticket_state")["monitor_outside"] is True
    assert _card(at_card)["summary"].startswith(
        CARD_HEAD + CARD_NOTE.format(m=OUTSIDER, s="0. OPEN"))
    # R-5: one update, Monitor + PL from the card; R-3: Assignee = the new Monitor
    updates = _updates(mocks)
    assert len(updates) == 1 and updates[0]["issue_key"] == KEY
    fields = updates[0]["fields"]
    assert fields["customfield_11114"] == {"name": NEW_MONITOR}
    assert fields["assignee"] == {"name": NEW_MONITOR}
    assert sorted(o["id"] for o in fields["customfield_10530"]) == ["31030", "31031"]
    # the writes stand in the new Monitor's name. #2259 (spec ams-w1-02-single-card D-3): after
    # the card W1-02 reads the ticket again and looks the card's Monitor up once more
    # (s05y_monitor_email), so the lookup runs at the card (s04b) AND after it.
    looked_up = [a["username"] for _s, tool, a in mocks.calls if tool == "jira_get_user_access"]
    assert looked_up == [NEW_MONITOR, NEW_MONITOR]
    email = run["outputs"]["s04b_monitor_email"]["email"]
    actor = _row(run["outputs"], "s04c_actor")
    assert email and actor == {"key": KEY, "monitor_email": email}
    # the Monitor chosen on the card wins over the one on the ticket (OQ-2): same email
    assert _row(run["outputs"], "s05z_actor")["monitor_email"] == email
    write = _steps(W1_02)["s06c_jira_update_issue"]
    stamped = child_step({**write, "inputs": {"step_id": write["id"]}}, 0, actor)
    assert stamped["inputs"]["_item_actor_sub"] == email


def test_r3_a_monitor_only_row_writes_the_new_monitor_as_assignee(definitions):
    """#2157: a monitor_only run writes Assignee = Monitor (never PL); after a re-assign the
    Monitor is the one chosen on the card, so the Assignee follows it."""
    handed = _handed(_w1_01("8. Re-Open", OUTSIDER, use_case="INC-03.1"))
    assert handed["monitor_only"] is True and handed["assignee_from_monitor"] is False
    run, mocks, _ = _card_run(definitions, handed, status="8. Re-Open",
                              ticket_monitor=OUTSIDER, amend={"monitor": NEW_MONITOR})
    fields = _updates(mocks)[0]["fields"]
    assert fields["customfield_11114"] == {"name": NEW_MONITOR}
    assert fields["assignee"] == {"name": NEW_MONITOR}
    assert "customfield_10530" not in fields
    writes = [w["tool"] for w in mocks.state("jira-write").stats()["writes"]]
    assert "jira-write.jira_transition" not in writes        # monitor_only keeps the status


@pytest.mark.parametrize("amend_pl,written", [(None, None), (f"Yet to assigned\n{DEFAULT_PL}",
                                                            ["31031"])])
def test_r4_a_placeholder_pl_is_never_written(definitions, amend_pl, written):
    amend = {"monitor": NEW_MONITOR, **({"pl": amend_pl} if amend_pl else {})}
    run, mocks, _ = _card_run(definitions, _sr10_hand_off(pl="Yet to assigned"),
                              status="0. OPEN", ticket_monitor=OUTSIDER, amend=amend)
    s00 = _row(run["outputs"], "s00_run_inputs")
    assert s00["pl_dropped"] == ["Yet to assigned"]
    fields = _updates(mocks)[0]["fields"]
    assert [o["id"] for o in fields.get("customfield_10530") or []] == (written or [])
    note = _row(run["outputs"], "s02e_transform")["note_pl"]
    assert note.startswith("PL giữ chỗ Yet to assigned coi như chưa có PL — không ghi")
    if written is None:
        assert s00["pl_first"] == "" and s00["pl_list"] == []


def test_the_workflow_versions_moved():
    def ver(text: str) -> tuple[int, ...]:
        return tuple(int(x) for x in text.split("."))

    assert ver(_wf(W1_01)["version"]) >= (1, 42, 0)
    assert ver(_wf(W1_02)["version"]) >= (1, 20, 0)
