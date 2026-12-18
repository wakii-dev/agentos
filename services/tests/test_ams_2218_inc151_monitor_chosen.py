"""#2218 (spec ams-inc-15-1-aegis Draft 5, R-24 + OQ-7/OQ-8/OQ-9) — INC-15.1's Monitor is
CHOSEN by the person running it, never read from the ticket.

* R-24(a) — input ``monitor`` is required, an ``ams_monitors`` username: options from the W1
  table (``x-agentos-options-from {table, value, label}``, OQ-8: no copy in W2).
* R-24(b) — ``s00m_monitor_email`` reads the chosen Monitor's Jira email (as W1-02
  ``s04b_monitor_email``) and ``s00b_ticket_facts`` takes the lookups' actor from it; no step
  reads the ticket's Monitor any more.
* R-24(c) — ``s04e_handoff`` gives W1-02 the chosen username (pre-fills + writes it).
* R-24(d) + OQ-7 — W1-01 hands INC-15.1 the ticket Monitor's USERNAME, only when it is in
  ``ams_monitors`` (any status); outside ⇒ W1-02 picks first. Other routes are unchanged
  (SR-10.1 still gets the email its ``approver_from`` resolves, OQ-9).

Offline, no DB: pack data through ``specs.expr_engine`` / ``executor._resolve_value`` /
``specs.guard`` and the golden on the shared fake engine. Red when reverted: every test below
(``test_the_golden_is_red_when_the_ticket_monitor_signs_again`` mutates the pack back).
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from services.tests.test_ams_w1_inc031_monitor_first import _fields, _guard
from services.tests.test_ams_w1_inc031_monitor_first import _steps as _w1_steps

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2_FILE = "ams-w2-order-payment-investigation.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_inc_15_1.jsonl"
WF = "wf_ams_inc_15_1"
ROUTE_15_1 = "wf_ams_inc_15_1"
AMS_USER, OUTSIDER = "90005", "ngoaiams01"
TEAM = [{"username": AMS_USER, "label": f"{AMS_USER} - Mau05"}]


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _w2() -> dict:
    return _load(PACKS / W2_FILE)


def _wf(pack: dict, wf_id: str = WF) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_w2())["definition"]["steps"]}


def _resolve(value, vars_: dict):
    from services.runtime.executor import _resolve_value

    return _resolve_value(value, vars_, fail_loud=True)


# ── R-24(a): the input contract ─────────────────────────────────────────────

def test_monitor_is_a_required_choice_from_the_w1_ams_monitors_table():
    item = next(i for i in _wf(_w2())["definition"]["inputs"] if i["name"] == "monitor")
    assert item["required"] is True and item["type"] == "string"
    assert not item.get("handoff_only") and not item.get("advanced")
    assert item["x-agentos-options-from"] == {"table": "ams_monitors", "value": "username",
                                              "label": "label"}
    assert item["x-agentos-pattern-reason"] and "Monitor" in item["label"]
    # OQ-8: the table lives in the W1 pack only, and every username passes the input pattern
    assert all(t["name"] != "ams_monitors" for t in _w2().get("tables") or [])
    table = next(t for t in _load(W1)["tables"] if t["name"] == "ams_monitors")
    assert {c["name"] for c in table["columns"]} >= {"username", "label"}
    assert all(re.fullmatch(item["pattern"], r["username"]) for r in table["rows"])


# ── R-24(b): the chosen Monitor signs every lookup ──────────────────────────

def test_the_lookups_sign_as_the_chosen_monitor_never_the_ticket_monitor():
    steps = _steps()
    m = steps["s00m_monitor_email"]
    assert m["skill_ref"] == {"skill_id": "mcp_jira_jira_get_user_access", "version": "1.0.2"}
    assert m["params"] == {"username": "${monitor}"} and "guard" not in m
    jira = next(s for s in _w2()["mcp_servers"] if s["server_key"] == "jira")
    assert "jira_get_user_access" in jira["allow_tools"]
    facts = steps["s00b_ticket_facts"]
    assert facts["inputs"]["rows"][0]["monitor_email"] == "${s00m_monitor_email.email?}"
    # no step reads the ticket's Monitor any more (s00a still reads the requester's items)
    body = json.dumps(_wf(_w2())["definition"], ensure_ascii=False)
    assert not re.search(r"s00a_jira_get_issue\.monitor", body)
    # one row: the lookup actor = the chosen Monitor's email; no email ⇒ no lookup
    from services.runtime.specs.expr_engine import evaluate

    def derive(email):
        col = _resolve(facts["inputs"]["rows"][0], {
            "monitor": AMS_USER,
            "s00n_order_codes": {"rows_derived": [{"codes": ["99001"]}]},          # #2297
            "s00m_monitor_email": {"email": email} if email is not None else {}})
        for d in facts["params"]["derivations"]:
            col[d["as"]] = evaluate(d["expr"], {"col": col})
        return col

    got = derive("nv90005@example.com")
    assert (got["has_monitor"], got["lookup"]) == (
        1, [{"order_code": "99001", "monitor_email": "nv90005@example.com"}])
    for email in (None, ""):  # 404 (absent) / an account without email
        assert (derive(email)["has_monitor"], derive(email)["lookup"]) == (0, [])


def test_no_email_degrades_with_a_sentence_naming_the_chosen_monitor():
    s01b = _steps()["s01b_order_facts"]["degrade_when_skipped"]
    case = s01b["cases"][0]
    assert case["when"] == "s00b_ticket_facts.rows_derived.0.has_monitor != 1"
    assert _resolve(case["reason"], {
        "monitor": AMS_USER, "s00n_order_codes": {"rows_derived": [{"codes_text": "99001"}]}}).startswith(
        f"Monitor {AMS_USER} đã chọn không có email")
    # #2213's Bước-8 stop is kept
    assert s01b["unless"] == ("(s00b_ticket_facts.rows_derived.0.has_monitor == 1 and "
                              "s00c_requester_info.rows_derived.0.requester_ok == 0)")


# ── R-24(c): W1-02 gets the chosen username ─────────────────────────────────

def test_the_hand_off_gives_w1_02_the_chosen_username():
    handoff = _steps()["s04e_handoff"]["params"]["handoff_inputs"]
    vars_ = {"monitor": AMS_USER, "s00a_jira_get_issue": {"monitor_name": "monitor.mau15"}}
    assert _resolve(handoff["monitor"], vars_) == AMS_USER
    w1_02 = _wf(_load(W1), "wf_ams_w1_02")["definition"]
    pattern = next(d["expr"] for s in w1_02["steps"] if s["id"] == "s02e_transform"
                   for d in s["params"].get("derivations") or [] if d["as"] == "monitor_user")
    assert "'^[A-Za-z0-9._-]{2,64}$'" in pattern  # W1-02 takes a username, never an email


# ── R-24(d) + OQ-7: W1-01 routing and the value it hands over ───────────────

def _w1_01_vars(row: dict, *, ask_email: str = "") -> dict:
    return {"s07d_fields": {"rows_derived": [row]},
            "s07b_route": {"rows_mapped": [{"workflow_id": ROUTE_15_1}]},
            "s03_evaluator": {"verdict": {"blocked": 0}},
            "s05a_ask_text": {"rows_derived": [{"monitor_email": ask_email}]}}


@pytest.mark.parametrize("status", ["0. OPEN", "In Progress", "1. Confirm"])
def test_w1_01_hands_inc_15_1_the_ams_username_whatever_the_status(status):
    steps = _w1_steps()
    row = _fields(use_case="INC-15.1", route=ROUTE_15_1, ticket_monitor=AMS_USER,
                  ams_team=TEAM, status=status)
    assert (row["monitor_ams_required"], row["monitor"], row["handoff_monitor"]) == (
        True, AMS_USER, AMS_USER)
    vars_ = _w1_01_vars(row, ask_email="nv90005@example.com")
    assert _guard(steps["s07c_action"]["guard"], vars_) is True
    # #2993 R-13: AMS Monitor + empty Assignee ⇒ W1-02 sets Assignee = Monitor (s07e was False);
    # #3260 R-15: only while the ticket is Open / Re-Open — «In Progress» / «1. Confirm» are not
    # handed for Assignee (the #2218 Monitor hand-off above stays at any status)
    assert _guard(steps["s07e_fields_handoff"]["guard"], vars_) is (status == "0. OPEN")
    # the username wins over the email the ask-back step knows
    monitor = steps["s07c_action"]["params"]["handoff_inputs"]["monitor"]
    assert _resolve(monitor, vars_) == AMS_USER


@pytest.mark.parametrize("status", ["Open", "In Progress"])
def test_w1_01_sends_an_outside_monitor_to_w1_02_not_to_inc_15_1(status):
    steps = _w1_steps()
    row = _fields(use_case="INC-15.1", route=ROUTE_15_1, ticket_monitor=OUTSIDER,
                  ams_team=TEAM, status=status)
    assert (row["monitor"], row["monitor_reassign"], row["monitor_prev"]) == ("", True, OUTSIDER)
    vars_ = _w1_01_vars(row)
    # #2451: #2380 (9a4b335b) — s07e hands monitor via s07g_chat_decided (scan run: no card)
    from services.tests.test_ams_w1_monitor_reassign import _derive

    decided = steps["s07g_chat_decided"]
    vars_["s07g_chat_decided"] = {"rows_derived": [
        _derive(decided, _resolve(decided["inputs"]["rows"][0], {**vars_, "table": {
            "ams_monitors": TEAM}}))]}
    assert _guard(steps["s07e_fields_handoff"]["guard"], vars_) is True   # AMS picks first
    assert _guard(steps["s07c_action"]["guard"], vars_) is False
    assert _resolve(steps["s07e_fields_handoff"]["params"]["handoff_inputs"]["monitor"],
                    vars_) == ""


def test_other_routes_keep_the_old_rule_and_the_email():
    """OQ-9: SR-10.1 / INC-03.1 are untouched — an outside Monitor on a non-Open ticket is kept,
    and s07c still hands the email first (SR-10.1 approver_from, spec ams-w1-auto-access R-14)."""
    steps = _w1_steps()
    for use_case in ("INC-03.1", "SR-10.1"):
        row = _fields(use_case=use_case, route="wf_x", ticket_monitor=OUTSIDER, ams_team=TEAM,
                      status="In Progress")
        assert (row["monitor_ams_required"], row["monitor"], row["handoff_monitor"]) == (
            False, OUTSIDER, None), use_case  # None: the `||` chain falls through
        vars_ = _w1_01_vars(row, ask_email="ngoai@example.com")
        monitor = steps["s07c_action"]["params"]["handoff_inputs"]["monitor"]
        assert _resolve(monitor, vars_) == "ngoai@example.com", use_case


def test_w1_01_requires_an_ams_monitor_for_inc_15_1_on_any_project():
    """The rule belongs to INC-15.1's input contract, not to a project: a ticket of a project
    with no ``ams_use_case_fields`` row still never hands INC-15.1 an email or an outsider
    (that hand-off would be refused as HandoffInputInvalid) — senior review."""
    steps = _w1_steps()
    for monitor, handed in ((AMS_USER, True), (OUTSIDER, False)):
        row = _fields(project_key="ZZZ", use_case="INC-15.1", route=ROUTE_15_1,
                      ticket_monitor=monitor, ams_team=TEAM, status="In Progress")
        assert row["cfg"] is None and row["monitor_ams_required"] is True
        vars_ = _w1_01_vars(row, ask_email="nv@example.com")
        assert _guard(steps["s07c_action"]["guard"], vars_) is handed, monitor
        if handed:
            monitor_in = steps["s07c_action"]["params"]["handoff_inputs"]["monitor"]
            assert _resolve(monitor_in, vars_) == AMS_USER


# ── red on revert: the golden catches a lookup signed by the ticket's Monitor ─

def test_the_golden_is_red_when_the_ticket_monitor_signs_again(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

    from services.tests.test_ams_2275_intake_block import install_view, intake_model

    pack = install_view(copy.deepcopy(load_pack_file(W2_FILE)))  # #2275: W1 tables by name
    steps = {s["id"]: s for s in _wf(pack)["definition"]["steps"]}
    steps["s00b_ticket_facts"]["inputs"]["rows"][0]["monitor_email"] = \
        "${s00a_jira_get_issue.monitor_email?}"
    code, scores, _ = run_golden(GOLDEN, tmp_path, compile_workflows(pack, "long_chau"),
                                 tenant="long_chau", model=intake_model)
    assert code == 1
    red = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert {"q1_ticket_monitor_differs_chosen_signs", "h_monitor_without_jira_email",
            "h2_monitor_unknown_on_jira", "c_cancelled_refunded"} <= red
    assert not [c for c in scores["cases"] if c.get("error")]  # red on the facts, not a crash
