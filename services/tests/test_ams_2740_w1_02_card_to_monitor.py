"""#2740 (trace TADS-68219): every W1-02 card goes to the run's Monitor, not the shared inbox.

Red when ``approver_from`` is removed from any of the five cards: the card would land
with an empty ``assigned_sub`` and show for every ``ams.approver`` of the tenant.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime import approval_assignee as aa

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
CARDS = ("s05_approval", "s05c_conclusion_approval", "s05t_confirm_approval",
         "s05a_assign_approval", "s05h_chat_approval")


def _steps() -> dict[str, dict]:
    pack = json.loads(PACK.read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")
    return {s["id"]: s for s in wf["definition"]["steps"] if s.get("type") == "approval"}


def _resolve(expr, vars_):
    from services.runtime.workflow_resolve import _resolve as real

    return real(expr, vars_)


def test_w1_02_version():
    pack = json.loads(PACK.read_text("utf-8"))
    assert next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")["version"] == "1.58.0"


@pytest.mark.parametrize("card", CARDS)
def test_each_card_is_assigned_to_the_run_monitor(card):
    step = _steps()[card]
    assert step["approver_from"] == "${monitor?}"
    assert step["approver_role"] == "ams.approver"
    out = aa.with_assignee({}, step, {"monitor": "duytt37"}, _resolve)
    assert out[aa.ASSIGNEE_KEY] == {"expr": "${monitor?}", "value": "duytt37"}


@pytest.mark.parametrize("card", CARDS)
@pytest.mark.parametrize("vars_", [{}, {"monitor": ""}, {"monitor": None}])
def test_a_run_without_monitor_keeps_the_shared_inbox(card, vars_):
    """Ticket with no Monitor / Monitor outside AMS (W1-01 hands ``monitor = ''``)."""
    assert aa.with_assignee({"x": 1}, _steps()[card], vars_, _resolve) == {"x": 1}
