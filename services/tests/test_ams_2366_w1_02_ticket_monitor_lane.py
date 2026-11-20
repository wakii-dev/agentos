"""#2366 — W1-02: the conclusion lane reads the Monitor ON THE TICKET, not the run's Monitor
(spec ams-w1-02-aegis R-22 / AD-W2-29 / T-21; B approve 2026-11-20).

Root (FADS-52363, run_2bc45d9458ef4b81): INC-02.3 hands a ticket over WITHOUT ``monitor`` (by
design), the ticket has AMS Monitor 39668 ⇒ ``s02h_ticket_state.conclusion_lane`` was False (it
read the run's ``${monitor?}``) ⇒ the editable card ``s05_approval``. AMS then fixed the Monitor on
that card ⇒ ``approval_amendments.dependent_steps`` re-ran ``s02h`` (it read ``monitor``) ⇒ the
lane turned True ⇒ ``s05_approval``'s own guard («not conclusion_lane») went False ⇒
``recheck_problem`` re-opened the card, again and again.

Fix at the generic tier (one derivation, no use-case code): ``conclusion_lane = conclusion_run and
ticket_monitor is a well-formed username and monitor_in_ams``; ``s02h`` no longer reads ``monitor``.

Offline, no DB: the pack's own expressions through ``specs.expr_engine`` (as ``column_derive``),
refs through ``executor._resolve_value``, guards through ``specs.guard`` — the helpers of the
#2226 test module. Each test below is red when the pack change is reverted.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_w1_02_conclusion_approval import (
    CARD, MONITOR, OLD_CARD, _derive, _guard, _resolve, _run_vars, _steps, _tables,
)

S02H = "s02h_ticket_state"
TEAM_ROW = {"conclusion_run": True, "ticket_monitor": MONITOR, "status": "0. OPEN"}


def _row(**over) -> dict:
    """An ``s02h`` input row as ``_resolve`` would build it, but WITHOUT any run ``monitor``."""
    tables = _tables()
    return {**TEAM_ROW, "open_cfg": tables["ams_open_statuses"],
            "ams_team": tables["ams_monitors"], **over}


def _lane(**over) -> bool:
    return _derive(_steps()[S02H], _row(**over))["conclusion_lane"]


def test_the_ticket_monitor_in_ams_opens_the_lane_without_a_run_monitor():
    """Red when reverted: with ``run_monitor`` back, a hand-off carrying no ``monitor`` (INC-02.3)
    gives ``conclusion_lane`` False although the ticket has an AMS Monitor (FADS-52363)."""
    assert MONITOR in {r["username"] for r in _tables()["ams_monitors"]}
    assert _lane() is True
    # the same, resolved from the step's own bindings with NO ``monitor`` on the blackboard
    step = _steps()[S02H]
    vars_ = {"table": _tables(), "s00_run_inputs": {"rows_derived": [{"conclusion_run": True}]},
             "s02a_jira_get_issue": {"status": "0. OPEN", "monitor_name": MONITOR}}
    assert "monitor" not in vars_
    row = _derive(step, _resolve(step["inputs"]["rows"][0], vars_))
    assert row["conclusion_lane"] is True and row["monitor_in_ams"] is True


@pytest.mark.parametrize("ticket_monitor", ["", "   ", None],
                         ids=["empty", "blank", "missing"])
def test_no_monitor_on_the_ticket_keeps_the_editable_card(ticket_monitor):
    """Red when reverted: the lane would then follow the run's ``monitor`` input and open for a
    run that names a Monitor the ticket does not have (AD-W2-29: the card pre-fills it instead)."""
    assert _lane(ticket_monitor=ticket_monitor) is False


@pytest.mark.parametrize("ticket_monitor", ["nhanvienmau01", "a b"],
                         ids=["outside_ams", "malformed"])
def test_a_ticket_monitor_outside_ams_or_malformed_keeps_the_editable_card(ticket_monitor):
    """Red when reverted: ``monitor_in_ams`` is the membership test the lane must apply to the
    TICKET's Monitor (the old ``not monitor_outside`` was blind to a closed ticket's Monitor)."""
    assert _lane(ticket_monitor=ticket_monitor) is False


def test_the_lane_also_needs_a_conclusion_run():
    """Red when reverted to ``True and …``: a run without a conclusion never gets the lane."""
    assert _lane(conclusion_run=False) is False
    assert _lane(conclusion_run=None) is False


def test_a_closed_ticket_with_an_ams_monitor_still_gets_the_lane():
    """Pinned behaviour of R-22 («conclusion_run and ticket_monitor hợp lệ and monitor_in_ams»):
    the lane does not look at the status (the transition steps do, via ``status_open``)."""
    assert _lane(status="3. Done") is True


# ── R-22 (2): AMS fixing the Monitor on the card no longer moves the lane ────

def test_s02h_does_not_read_the_run_monitor():
    """Red when reverted: ``run_monitor: ${monitor?}`` puts ``monitor`` into ``step_reads`` and
    drops the ``run_monitor`` column back into the row."""
    from services.runtime import approval_amendments as amendments

    step = _steps()[S02H]
    assert "monitor" not in amendments.step_reads(step)
    assert "run_monitor" not in step["inputs"]["rows"][0]
    assert "run_monitor" not in step["params"]["derivations"][-1]["expr"]


def test_amending_the_monitor_reaches_s02h_only_through_s00_which_cannot_move_the_lane():
    """Red when reverted: ``s02h`` would read ``monitor`` itself. ``s00_run_inputs`` still reads
    ``monitor`` (assignee_in / monitor_in), so ``dependent_steps`` may still list ``s02h`` through
    it, but ``conclusion_run`` does not depend on ``monitor`` (checked below), so the re-run
    gives the same lane."""
    from services.runtime import approval_amendments as amendments

    steps = list(_steps().values())
    dirty = {s["id"] for s in amendments.dependent_steps(steps, OLD_CARD, {"monitor"})}
    direct = amendments.step_reads(_steps()[S02H]) & ({"monitor"} | (dirty - {S02H}))
    assert direct <= {"s00_run_inputs"}, direct


@pytest.mark.parametrize("amended", ["", "nhanvienmau01", MONITOR, "a b"],
                         ids=["emptied", "outside_ams", "ams_user", "malformed"])
def test_the_amended_run_monitor_changes_neither_lane_nor_card_guards(amended):
    """The loop of FADS-52363: the card is opened with no run Monitor, AMS amends ``monitor``,
    ``s02h`` re-runs. Red when reverted: the lane (and with it ``s05_approval``'s own guard)
    flips with the amended value, so ``recheck_problem`` re-opens the card."""
    steps = _steps()
    before = _run_vars(ticket_monitor=MONITOR, monitor="")
    after = _run_vars(ticket_monitor=MONITOR, monitor=amended)
    lane = "s02h_ticket_state"
    assert (before[lane]["rows_derived"][0]["conclusion_lane"]
            == after[lane]["rows_derived"][0]["conclusion_lane"] is True)
    for card in (OLD_CARD, CARD):
        assert _guard(steps[card]["guard"], before) is _guard(steps[card]["guard"], after), card
    assert _guard(steps[CARD]["guard"], after) is True
    assert _guard(steps[OLD_CARD]["guard"], after) is False


def test_the_conclusion_run_flag_does_not_depend_on_the_run_monitor():
    """Red if ``conclusion_run`` ever reads ``monitor``: it is the only input of ``s02h`` that
    comes from ``s00_run_inputs``, the one step an amended ``monitor`` still re-runs."""
    runs = [_run_vars(monitor=m)["s00_run_inputs"]["rows_derived"][0]["conclusion_run"]
            for m in ("", MONITOR, "nhanvienmau01", "a b")]
    assert runs == [True] * 4


def test_the_hand_off_without_a_monitor_reaches_the_conclusion_card():
    """FADS-52363 end to end on the guards: a hand-off with no ``monitor`` and an AMS Monitor on
    the ticket runs ONLY the conclusion card, never ``s05_approval``."""
    vars_ = _run_vars(monitor="", ticket_monitor=MONITOR)
    steps = _steps()
    assert _guard(steps[CARD]["guard"], vars_) is True
    assert _guard(steps[OLD_CARD]["guard"], vars_) is False
