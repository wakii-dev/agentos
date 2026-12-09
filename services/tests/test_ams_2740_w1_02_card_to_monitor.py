"""#2740 / #2743 (trace TADS-68219, TADS-68246): every W1-02 card goes to the Monitor, not the shared inbox.

The card reads the Monitor's EMAIL (s04b_monitor_email → s04c_actor), never ``monitor``: that is
the Jira employee code (105548) AgentOS cannot resolve (#2743: ApproverMissing on every run).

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


EXPR = "${s04c_actor.rows_derived.0.monitor_email?}"


def _vars(email):
    return {"s04c_actor": {"rows_derived": [{"key": "TADS-1", "monitor_email": email}]}}


def _steps() -> dict[str, dict]:
    pack = json.loads(PACK.read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")
    return {s["id"]: s for s in wf["definition"]["steps"] if s.get("type") == "approval"}


def _resolve(expr, vars_):
    from services.runtime.workflow_resolve import _resolve as real

    return real(expr, vars_)


def test_w1_02_version():
    pack = json.loads(PACK.read_text("utf-8"))
    assert next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")["version"] == "1.65.0"  # #2934: W1-02 1.65.0


@pytest.mark.parametrize("card", CARDS)
def test_each_card_is_assigned_to_the_run_monitor(card):
    step = _steps()[card]
    assert step["approver_from"] == EXPR
    assert step["approver_role"] == "ams.approver"
    assert "s04c_actor" in step["depends_on"]  # the email is known before the card
    out = aa.with_assignee({}, step, _vars("duytt37@fpt.com"), _resolve)
    assert out[aa.ASSIGNEE_KEY] == {"expr": EXPR, "value": "duytt37@fpt.com"}


@pytest.mark.parametrize("card", CARDS)
def test_the_jira_employee_code_is_never_the_approver(card):
    """#2743 root: ``monitor`` = 105548 reached the directory and failed the run."""
    out = aa.with_assignee({}, _steps()[card], {"monitor": "105548", **_vars("minhnlv2@fpt.com")},
                           _resolve)
    assert out[aa.ASSIGNEE_KEY]["value"] == "minhnlv2@fpt.com"


@pytest.mark.parametrize("card", CARDS)
@pytest.mark.parametrize("vars_", [{}, _vars(""), _vars(None), {"monitor": "105548", **_vars("")}])
def test_a_run_without_monitor_keeps_the_shared_inbox(card, vars_):
    """No Monitor email (no Monitor, or the Jira lookup found none) ⇒ shared inbox as before."""
    assert aa.with_assignee({"x": 1}, _steps()[card], vars_, _resolve) == {"x": 1}
