"""#2993 + #3166 — spec ams-use-case-contract R-13 / R-14: the Monitor / Assignee rule when
W1-01 takes a ticket (every use case, chat and scan alike).

R-14 (owner 2026-12-14):
(a) an AMS Monitor and an Assignee ≠ Monitor:
    * old case (Assignee empty + use case with ``assignee = monitor``) ⇒ ``assign_only`` ⇒
      the existing card ``s05a_assign_approval`` and its auto-approve policy, unchanged;
    * every other case ⇒ ``monitor_confirm`` ⇒ the new card ``s05m_monitor_confirm_approval``
      (editable Monitor, never auto-approved).
(b) a Monitor outside ``ams_monitors`` is re-assigned only on ``ams_open_statuses``
    (0. OPEN / 8. Re-Open) or a ``monitor_ams_required`` use case; ``1. Confirm`` keeps it.
Regressions: TADS-68802 (INC-06.1 monitor_only, Assignee empty, nothing handed on) and
FADS-53841 (SR-06.1 monitor_only: R-13 sent it to the auto-approved ``s05a`` card).

Red when reverted: each test below (skill ams_ticket_fields_plan 1.6.0, W1-02 1.76.0).
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_w1_monitor_reassign import (
    AMS,
    KEY,
    NEW_MONITOR,
    OUTSIDER,
    PACK,
    W1_02,
    _derive,
    _fields,
    _guard,
    _resolve,
    _s00,
    _steps,
    _ticket_state,
    _w1_01,
    _w1_01_guard,
    _wf,
)

MONITOR_ONLY_UC = "INC-06.1"   # monitor_only row, no assignee=monitor (TADS-68802 / FADS-53841)
ASSIGNEE_UC = "SR-10.1"        # assignee = monitor row (the old auto-approved case)
REQUIRED_UC = "INC-15.1"       # monitor_ams_required row (#2218)


def _plan(status: str, monitor: str, *, assignee: str = "", use_case: str = ASSIGNEE_UC):
    vars_ = _w1_01(status, monitor, assignee=assignee, use_case=use_case)
    return _fields(vars_), vars_


def _lanes(plan: dict) -> tuple[bool, bool]:
    return bool(plan["assign_only"]), bool(plan["monitor_confirm"])


# ── (a) which card ────────────────────────────────────────────────────────────


def test_a_monitor_only_ticket_with_an_ams_monitor_gets_the_confirm_card():
    """TADS-68802 / FADS-53841: AMS Monitor, Assignee empty, monitor_only use case."""
    got, vars_ = _plan("0. OPEN", AMS, use_case=MONITOR_ONLY_UC)
    assert got["assign_pending"] is True and got["assignee"] == AMS
    assert _lanes(got) == (False, True)
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True


def test_the_old_case_keeps_the_auto_approved_assign_card():
    got, _ = _plan("0. OPEN", AMS, use_case=ASSIGNEE_UC)
    assert _lanes(got) == (True, False)


@pytest.mark.parametrize("use_case", [ASSIGNEE_UC, MONITOR_ONLY_UC])
def test_an_assignee_who_is_someone_else_gets_the_confirm_card(use_case):
    got, _ = _plan("0. OPEN", AMS, assignee="nguoi.khac", use_case=use_case)
    assert got["assign_pending"] is True and _lanes(got) == (False, True)


def test_an_assignee_who_is_the_monitor_gets_no_card():
    got, vars_ = _plan("0. OPEN", AMS, assignee=AMS, use_case=MONITOR_ONLY_UC)
    assert got["assign_pending"] is False and _lanes(got) == (False, False)
    assert _w1_01_guard("s07e_fields_handoff", vars_) is False


def test_w1_01_hands_monitor_confirm_and_it_is_a_business_key():
    _, vars_ = _plan("0. OPEN", AMS, use_case=MONITOR_ONLY_UC)
    params = _steps_w1_01()["s07e_fields_handoff"]["params"]
    assert _resolve(params["handoff_inputs"]["monitor_confirm"], vars_) is True
    assert "monitor_confirm" in params["business_keys"]


def _steps_w1_01() -> dict:
    from services.tests.test_ams_w1_monitor_reassign import W1_01

    return _steps(W1_01)


# ── (b) re-assigning a Monitor outside the team ───────────────────────────────


@pytest.mark.parametrize("status", ["0. OPEN", "8. Re-Open"])
def test_an_outside_monitor_on_an_open_ticket_is_reassigned(status):
    got, _ = _plan(status, OUTSIDER)
    assert got["monitor_reassign"] is True and got["monitor"] == ""


@pytest.mark.parametrize("status", ["1. Confirm", "2. In Progress"])
def test_an_outside_monitor_on_a_ticket_not_open_is_kept(status):
    got, _ = _plan(status, OUTSIDER)
    assert got["monitor_reassign"] is False and got["monitor"] == OUTSIDER


def test_a_monitor_required_use_case_reassigns_at_confirm_too():
    got, _ = _plan("1. Confirm", OUTSIDER, use_case=REQUIRED_UC)
    assert got["monitor_ams_required"] is True and got["monitor_reassign"] is True


def test_the_to_do_table_is_gone():
    pack = json.loads(PACK.read_text("utf-8"))
    assert "ams_todo_statuses" not in {t["name"] for t in pack["tables"]}


@pytest.mark.parametrize(("status", "monitor"), [
    ("0. OPEN", OUTSIDER), ("8. Re-Open", OUTSIDER), ("1. Confirm", OUTSIDER),
    ("2. In Progress", OUTSIDER), ("0. OPEN", AMS), ("1. Confirm", AMS)])
def test_w1_01_and_w1_02_agree_on_an_outside_monitor(status, monitor):
    w1, _ = _plan(status, monitor)
    assert _ticket_state(status, monitor)["monitor_outside"] is w1["monitor_reassign"]


# ── W1-02: the new lane only, the others untouched ───────────────────────────


def _w1_02(**inputs) -> dict:
    run = {"monitor": AMS, "fields_only": True, "confirmed": True, **inputs}
    return {"s00_run_inputs": {"rows_derived": [_s00(**run)]},
            "s02a_jira_get_issue": {"status": "0. OPEN", "monitor_name": AMS},
            "s02h_ticket_state": {"rows_derived": [_ticket_state("0. OPEN", AMS)]},
            "s05_approval": {"status": "approved"},
            "monitor": AMS}


OTHER_LANES = ("s05_approval", "s05h_chat_approval", "s05a_assign_approval",
               "s06b_jira_add_comment", "s06c_jira_update_issue", "s07c_jira_transition")


def test_the_confirm_card_runs_only_on_monitor_confirm():
    steps = _steps(W1_02)
    on = _w1_02(monitor_confirm=True)
    assert _guard(steps["s05m_monitor_confirm_approval"]["guard"], on) is True
    for sid in OTHER_LANES:
        assert _guard(steps[sid]["guard"], on) is not True, sid
    old = _w1_02(assign_only=True)
    assert _guard(steps["s05m_monitor_confirm_approval"]["guard"], old) is False
    assert _guard(steps["s05a_assign_approval"]["guard"], old) is True


def test_a_chat_decided_run_with_monitor_confirm_stays_on_the_confirm_card():
    row = _s00(monitor=AMS, fields_only=True, monitor_confirm=True, chat_decided=True)
    assert row["monitor_confirm_run"] is True and row["chat_decided_run"] is False


def test_the_confirm_card_is_editable_and_never_auto_approved():
    card = _steps(W1_02)["s05m_monitor_confirm_approval"]
    assert card["type"] == "approval" and "auto_approve_allowed" not in card
    assert [f["name"] for f in card["editable_inputs"]] == ["monitor"]
    assert card["editable_inputs"][0]["x-agentos-options-from"]["table"] == "ams_monitors"
    assert "Bạn có đồng ý để người này làm Monitor và Assignee không?" in card["payload"]["summary"]


def _actor(chosen: str, *, with_field: bool = True) -> dict:
    step = _steps(W1_02)["s05mz_actor"]
    edit = [{"id": "customfield_11114"}] if with_field else []
    vars_ = {"issue_key": KEY, "monitor": chosen,
             "s05my_monitor_email": {"email": f"{chosen}@example.com"},
             "s02a_jira_get_issue": {"monitor_name": AMS},
             "s05mx_jira_get_issue": {"monitor_name": AMS, "monitor_email": f"{AMS}@example.com"},
             "s00_run_inputs": {"rows_derived": [{"assignee_in": ""}]},
             "s02b_jira_get_edit_fields": {"items": edit}}
    return _derive(step, _resolve(step["inputs"]["rows"][0], vars_))


def test_a_kept_monitor_writes_only_the_assignee():
    got = _actor(AMS)
    assert got["fields"] == {"assignee": {"name": AMS}}
    assert got["monitor_email"] == f"{AMS}@example.com"


def test_a_changed_monitor_writes_monitor_and_assignee_as_the_new_person():
    got = _actor(NEW_MONITOR)
    assert got["fields"] == {"assignee": {"name": NEW_MONITOR},
                             "customfield_11114": {"name": NEW_MONITOR}}
    assert got["monitor_email"] == f"{NEW_MONITOR}@example.com"
    assert _actor(NEW_MONITOR, with_field=False)["fields"] == {
        "assignee": {"name": NEW_MONITOR}}


# ── the auto-approve policies of the existing cards keep matching ────────────


#: step_fingerprint at origin/ci 0264aabe3 (W1-02 1.75.0) — the active auto / inherit_parent
#: policies of these cards are keyed on it; a change here would supersede them (step_changed).
CI_FINGERPRINT = {
    "s05a_assign_approval": "9269b2610e308f2f2113b9926ab966034c3248e0d6e9fe2fca4f3766d199a6c8",
    "s05h_chat_approval": "69f6a303e84b98daff4bacbfe07eb5ba2237deabb45d2368dc92cf1e8b27b239",
}


@pytest.mark.parametrize("step_id", ["s05a_assign_approval", "s05h_chat_approval"])
def test_the_existing_card_fingerprint_is_unchanged(step_id):
    from services.runtime.approval_step_policy import step_fingerprint

    assert step_fingerprint(_wf(W1_02)["definition"], step_id) == CI_FINGERPRINT[step_id]
