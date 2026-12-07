"""What WF-W1-02 does with a use case's ``need_info`` hand-off (live 26/11, TADS-67664): the ticket
goes back to the Requester (Assignee = reporter), no status change, no PL from the use case.

Offline, no DB: the hand-off inputs a UC step resolves are fed to W1-02's own ``s00_run_inputs`` /
``s02h_ticket_state`` / ``s02e_transform`` expressions and its write / transition guards (the
helpers of ``test_ams_w1_02_conclusion_approval``). ``card`` replays the AMS edit on the regular
card (PL + Monitor chosen on the card, ``s00`` derived again — what ``run_d5ed9c9aff864bf2`` did).
"""
from __future__ import annotations

from services.tests.test_ams_w1_02_conclusion_approval import _resolve, _run_vars, _steps, _wf

#: W1-02 steps that move the ticket's status (each lane's transition write)
TRANSITIONS = ("s07c_jira_transition", "s07kc_jira_transition", "s07hc_jira_transition",
               "s07t3_jira_transition")
#: a Jira PL field offering PLs, so a PL that reached ``fields`` would show
_EDIT_FIELDS = [{"id": "customfield_10530", "allowed_values": [{"id": "1", "value": "PL2.2"},
                                                               {"id": "2", "value": "PL2.3"}]}]
_DATE_COLUMNS = {"sla_days", "base_date", "train_days", "due_date_rule", "due_date"}


def resolve_handoff(handoff_inputs: dict, blackboard: dict) -> dict:
    """The W1-02 run inputs a UC hand-off step resolves on ``blackboard`` (unset ``?`` refs ⇒ None)."""
    from services.runtime.executor import _resolve_value

    return {k: _resolve_value(v, blackboard) for k, v in handoff_inputs.items()}


def w102(inputs: dict, *, ticket_monitor: str = "", card: dict | None = None) -> dict:
    """``{"s00", "s02e", "transition"}`` of a W1-02 run handed ``inputs`` (``card``: AMS edits on the card)."""
    from services.runtime.specs.expr_engine import evaluate

    known = {i["name"] for i in _wf()["definition"]["inputs"]}
    run = {k: v for k, v in {**inputs, **(card or {})}.items() if k in known}
    run.setdefault("pl", None)
    run.setdefault("confirmed", None)
    run.setdefault("monitor", None)
    vars_ = _run_vars(ticket_monitor=ticket_monitor, **run)
    vars_.update({"s02a_jira_get_issue": {**vars_["s02a_jira_get_issue"],
                                          "created": "2026-11-26T09:00:00.000+0700", "priority": "High"},
                  "s02b_jira_get_edit_fields": {"items": _EDIT_FIELDS},
                  "s02c_team_pic": {"rows_mapped": [{"assignee": ""}]},
                  "s01_mapping": {"rows_mapped": [{"assignee": "DungDV18"}]}})
    step = _steps()["s02e_transform"]
    col = _resolve(step["inputs"]["rows"][0], vars_)
    col["due_date"] = "2026-12-03"
    for d in step["params"]["derivations"]:
        if d["as"] not in _DATE_COLUMNS:
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    vars_["s02e_transform"] = {"rows_derived": [col]}
    from services.runtime.specs.guard import eval_guard_tristate

    steps = _steps()
    return {"s00": vars_["s00_run_inputs"]["rows_derived"][0], "s02e": col,
            "transition": {sid: eval_guard_tristate(steps[sid]["guard"], vars_) for sid in TRANSITIONS}}


def assert_back_to_the_requester(inputs: dict, requester: str) -> None:
    """need_info: Assignee = ``requester``, never a status change, no PL from the UC — with or without an
    AMS Monitor on the ticket, and still no status change when AMS adds a PL / Monitor on the card."""
    assert inputs.get("pl") in (None, ""), inputs.get("pl")
    assert inputs.get("assignee") == requester and inputs.get("confirmed") is False, inputs
    for monitor, card in (("", None), ("39668", None), ("", {"pl": "PL2.2", "monitor": "106178"})):
        got = w102(inputs, ticket_monitor=monitor, card=card)
        assert got["s00"]["confirmed_run"] is False, (monitor, card)
        assert not any(got["transition"].values()), (monitor, card, got["transition"])
        assert got["s02e"]["fields"]["assignee"] == {"name": requester}, (monitor, card)
        if card is None:
            assert not got["s02e"]["fields"].get("customfield_10530"), got["s02e"]["fields"]
