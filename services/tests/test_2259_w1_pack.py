"""#2259 T-3 + T-4 — W1 pack: one card per ticket + stage, writes as the Monitor the ticket has NOW
(spec ams-w1-02-single-card R-6, R-8, D-3 pack part, D-4; OQ-1, OQ-2).

Offline, no DB (the runtime rule of ``live_handoff`` is T-2, pinned on PG elsewhere). Here, from the
shipped pack file alone:

* W1-01 ``s07e`` / ``s07f`` ask for ONE card per ticket (``single_card`` + ``business_keys``, OQ-1:
  ``ticket_note`` is NOT a business key) and ``s07e`` hands ``assign_only`` when the ticket has a
  Monitor of the AMS team and no Assignee (``s07d_fields.assign_only``, R-8).
* W1-02 reads the ticket again after EVERY card (``s05x/y/z``, ``s05cx/y/z``, ``s05tx/y/z``,
  ``s05ax/y/z``; a rejection has its own chain because ``on_reject_steps`` skips every other step)
  and every write after a card runs as the actor row of that chain: the Monitor the approver chose
  on the card, else the Monitor now on the ticket (OQ-2). ``s04c_actor`` stays only as the
  fall-back that lets the card-time planned rows (the PAT warning frame) resolve.
* The ``assign_only_run`` branch: its own card (no ``editable_inputs``, ``auto_approve_allowed``),
  ONE write (Assignee as the Monitor); every other branch is guarded against it.

Red when reverted: the actor derivation (a stale hand-off Monitor wins), a write back on
``s04c_actor``, a branch without ``not assign_only_run``, ``s07e`` without the policy.
"""
from __future__ import annotations

import json

import pytest

from services.tests._pack_step_params import effective_steps
from services.tests.test_ams_w1_02_conclusion_approval import (
    CARD,
    CONFIRM_CARD,
    KEY,
    NEW_BRANCH,
    NEW_REJECT,
    OLD_BRANCH,
    OLD_CARD,
    OLD_REJECT,
    PACKS,
    _derive,
    _pack,
    _resolve,
    _run_vars,
    _steps,
    _tables,
    _validate_w1,
    _verdicts,
    _wf,
)

ASSIGN_CARD, ASSIGN_WRITE = "s05a_assign_approval", "s06aa_jira_update_issue"
CHAT_CARD = "s05h_chat_approval"  # #2380
CHAT_REJECT = ("s05hr_rejecter", "s05hr_jira_update_issue")
LIBRARY = PACKS / "library-workflow.json"
AUTHORING = PACKS / "authoring" / "ams-w1-ticket-coordination.json"
#: the OQ-1 keys each hand-off hands (``ticket_note`` is not one); ``assign_only`` /
#: ``transition_only`` (review P3) pick the lane, so an old card of the same data cannot absorb a
#: hand-off that asks for another one
BUSINESS_KEYS = ["monitor", "assignee", "pl", "epic", "confirmed", "monitor_only", "assign_only",
                 "monitor_confirm"]  # #3166 R-14
TRANSITION_KEYS = ["monitor", "confirmed", "monitor_only", "transition_only"]
KEYS_OF = {"s07e_fields_handoff": BUSINESS_KEYS, "s07f_transition_handoff": TRANSITION_KEYS}
#: review P1-1 / P1-4: what every W1-02 card declares for the decide-time PAT gate (the generic
#: ``actor_source`` contract: the API knows no Jira / AMS name, the pack does)
ACTOR_SOURCE = {"input": "monitor", "item_input": "issue_key", "read_tool": "jira_get_issue",
                "read_arg": "issue_key", "read_field": "monitor_name",
                "resolve_tool": "jira_get_user_access", "resolve_arg": "username",
                "resolve_field": "email"}
EMAIL_CARD, EMAIL_NOW = "chosen@example.com", "now@example.com"

#: lane → (read, lookup, actor) of the chain after its card; the rejection chains
CHAINS = {
    "review": ("s05x_jira_get_issue", "s05y_monitor_email", "s05z_actor"),
    "conclusion": ("s05cx_jira_get_issue", "s05cy_monitor_email", "s05cz_actor"),
    "confirm": ("s05tx_jira_get_issue", "s05ty_monitor_email", "s05tz_actor"),
    "assign": ("s05ax_jira_get_issue", "s05ay_monitor_email", "s05az_actor"),
    "chat": ("s05hx_jira_get_issue", "s05hy_monitor_email", "s05hz_actor"),  # #2380
}
REJECT_CHAINS = {
    OLD_CARD: ("s05rx_jira_get_issue", "s05ry_monitor_email", "s05rz_actor"),
    CARD: ("s05krx_jira_get_issue", "s05kry_monitor_email", "s05krz_actor"),
    CHAT_CARD: ("s05hrx_jira_get_issue", "s05hry_monitor_email", "s05hrz_actor"),
}
CARD_OF = {"review": OLD_CARD, "conclusion": CARD, "confirm": CONFIRM_CARD, "assign": ASSIGN_CARD,
           "chat": CHAT_CARD}
#: the writes (and the evidence reader) each actor row feeds
WRITES_OF = {
    "s05z_actor": ("s06a_jira_add_attachment", "s06b_jira_add_comment", "s06c_jira_update_issue",
                   "s07c_jira_transition"),
    "s05rz_actor": ("s05r_jira_update_issue",),
    "s05cz_actor": ("s06ka_jira_add_attachment", "s06kb_jira_add_comment",
                    "s06kc_jira_update_issue", "s07kc_jira_transition"),
    "s05krz_actor": ("s05kr_jira_update_issue",),
    "s05hz_actor": ("s06ha_jira_add_attachment", "s06hb_jira_add_comment",
                    "s06hc_jira_update_issue", "s07hc_jira_transition"),
    "s05hrz_actor": ("s05hr_jira_update_issue",),
    "s05tz_actor": ("s07t3_jira_transition",),
    "s05az_actor": (ASSIGN_WRITE,),
}
ACTOR_STEPS = tuple(chain[2] for chain in (*CHAINS.values(), *REJECT_CHAINS.values()))

#: lane → run inputs (see ``_run_vars``: a hand-off run by default)
RUNS = {
    "review": {"handoff": False},
    "conclusion": {},
    "confirm": {"transition_only": True},
    "assign": {"assign_only": True, "fields_only": True},
    "chat": {"fields_only": True, "chat_decided": True},
}


def _w1_01_steps() -> dict[str, dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")
    return {s["id"]: s for s in effective_steps(wf["definition"]["steps"])}


def _vars(lane: str, **extra) -> dict:
    vars_ = _run_vars(**{**RUNS[lane], **extra})
    vars_["s05az_actor"] = {"rows_derived": [{"fields": {"assignee": {"name": "66096"}}}]}
    vars_[ASSIGN_CARD] = {"status": "approved"}
    return vars_


# ── T-3: W1-01 asks for one card per ticket and flags the assign-only case ───────────

@pytest.mark.parametrize("sid", ["s07e_fields_handoff", "s07f_transition_handoff"])
def test_w1_01_handoffs_to_w1_02_are_single_card(sid):
    step = _w1_01_steps()[sid]
    params = step["params"]
    # #2259: the OQ-1 keys the step really hands over (s07f, a transition-only run, hands no
    # assignee / pl / epic — a key never handed would compare "same" forever)
    want = KEYS_OF[sid]
    assert set(want) <= set(params["handoff_inputs"]), sid        # every key is really handed
    assert params["single_card"] is True and params["business_keys"] == want
    assert "ticket_note" not in params["business_keys"]          # OQ-1
    assert params["item_key"] == "${ticket.key}" and params["target_workflow"] == "wf_ams_w1_02"
    # same version expression as s07c_action: the hand-off layer reuses a finished card only when
    # the ticket has no update after the previous chain ended (Monitor removed after approval)
    assert params["item_version"] == "${s03v_requester_version.rows_derived.0.version || ticket.updated || s01a_jira_get_issue.updated || ''}"
    assert params["item_version"] == _w1_01_steps()["s07c_action"]["params"]["item_version"]
    assert step["skill_ref"]["skill_id"] == "workflow_handoff"


def test_the_pinned_handoff_skill_declares_the_policy_params():
    """The skill version the two steps pin must be one the library ships WITH both params
    (contract between T-2 and T-3: ``single_card`` boolean, ``business_keys`` list)."""
    steps = _w1_01_steps()
    versions = {steps[s]["skill_ref"]["version"]
                for s in ("s07e_fields_handoff", "s07f_transition_handoff")}
    assert len(versions) == 1
    version = versions.pop()
    skills = json.loads(LIBRARY.read_text("utf-8"))["skills"]
    entry = next(e for e in skills if e["skill_id"] == "workflow_handoff" and e["version"] == version)
    declared = {p["name"] for p in entry["parameters"]}
    assert {"single_card", "business_keys"} <= declared


def test_only_the_fields_handoff_carries_assign_only():
    steps = _w1_01_steps()
    early = steps["s07e_fields_handoff"]["params"]["handoff_inputs"]
    assert early["assign_only"] == "${s07d_fields.rows_derived.0.assign_only}"
    assert set(BUSINESS_KEYS) <= set(early)                      # every business key is handed
    assert "assign_only" not in steps["s07f_transition_handoff"]["params"]["handoff_inputs"]


def _s07d(**row) -> dict:
    base = {"key": KEY, "project_key": "TADS", "use_case": "SR-10.1", "route": "wf_ams_sr_10_1",
            "ticket_monitor": "70480", "fields_cfg": _tables()["ams_use_case_fields"],
            "ticket_pl": "", "ticket_assignee": "", "status": "0. OPEN",
            "ams_team": _tables()["ams_monitors"], "open_cfg": _tables()["ams_open_statuses"],  # #3166 R-14: no ams_todo_statuses
            "pl_hold_cfg": _tables()["ams_pl_placeholders"]}
    return _derive(_w1_01_steps()["s07d_fields"], {**base, **row})


@pytest.mark.parametrize(("case", "row", "pending", "only"), [
    ("monitor_in_ams_no_assignee", {}, True, True),
    # #2993 R-13: 1. Confirm is To Do ⇒ an outside Monitor is re-assigned (was kept + pending)
    ("monitor_outside_ams_reassigned_on_a_confirm_ticket", {"ticket_monitor": "nhanvienmau01",
                                                            "status": "1. Confirm"}, False, False),
    # #2993 R-13: Assignee ≠ Monitor ⇒ set to the Monitor (was: an Assignee is kept)
    ("assignee_already_set", {"ticket_assignee": "TrungTM7"}, True, False),  # #3166 R-14: monitor_confirm card, not assign_only
    ("assignee_is_the_monitor", {"ticket_assignee": "70480"}, False, False),
    ("no_monitor", {"ticket_monitor": ""}, False, False),
    # #2993 R-13: every use case (was: only use cases with an assignee=monitor row)
    ("use_case_without_assignee_rule", {"use_case": "INC-03.1", "route": "wf_ams_inc_03_1"},
     True, False),  # #3166 R-14: monitor_confirm card, not assign_only
], ids=lambda v: v if isinstance(v, str) else None)
def test_assign_only_is_a_pending_assignee_with_a_monitor_of_the_team(case, row, pending, only):
    got = _s07d(**row)
    assert (bool(got["assign_pending"]), got["assign_only"]) == (pending, only), case


# ── T-4: the assign-only branch ──────────────────────────────────────────────────────

def test_assign_only_input_is_declared_and_accepted_by_the_hand_off_check():
    from services.runtime.triggers.targets import check_declared_inputs

    definition = _wf()["definition"]
    item = next(i for i in definition["inputs"] if i["name"] == "assign_only")
    assert item["type"] == "boolean" and item["required"] is False
    assert item["handoff_only"] is True and item["advanced"] is True
    check_declared_inputs(definition, {"issue_key": KEY, "project_key": "TADS",
                                       "issue_type": "Incident", "monitor": "66096",
                                       "assignee": "66096", "fields_only": True,
                                       "assign_only": True})


def test_assign_card_is_auto_approvable_and_has_nothing_to_edit():
    from services.runtime import approval_auto_rules as rules

    definition = _wf()["definition"]
    card = _steps()[ASSIGN_CARD]
    assert card["type"] == "approval" and card[rules.ALLOW_FLAG] is True
    assert "editable_inputs" not in card and "on_reject_steps" not in card
    assert rules.step_refusal(definition, ASSIGN_CARD) is None
    review = _steps()[OLD_CARD]
    for key in ("approver_role", "visible_to_roles"):
        assert card[key] == review[key], key
    assert card["guard"] == "s00_run_inputs.rows_derived.0.assign_only_run"
    assert _wf()["definition"]["mcp_server_strategies"]["jira-write"] == "item_actor_pat"


@pytest.mark.parametrize(("case", "inputs", "run", "fields_only", "conclusion"), [
    ("w1_01_hand_off", {"assign_only": True, "fields_only": True}, True, True, False),
    ("by_hand_without_fields_only", {"assign_only": True, "handoff": False}, True, True, False),
    ("transition_only_wins", {"assign_only": True, "transition_only": True}, False, True, False),
    ("not_asked", {}, False, False, True),
])
def test_assign_only_run_flag(case, inputs, run, fields_only, conclusion):
    s00 = _run_vars(**inputs)["s00_run_inputs"]["rows_derived"][0]
    assert (s00["assign_only_run"], s00["fields_only_run"], s00["conclusion_run"]) == (
        run, fields_only, conclusion), case


@pytest.mark.parametrize("lane", sorted(RUNS))
def test_exactly_one_card_and_one_chain_per_run(lane):
    vars_ = _vars(lane)
    cards = _verdicts(vars_, (OLD_CARD, CARD, CONFIRM_CARD, ASSIGN_CARD, CHAT_CARD))
    assert {c for c, v in cards.items() if v is True} == {CARD_OF[lane]}, cards
    reads = {name: chain[0] for name, chain in CHAINS.items()}
    got = _verdicts(vars_, reads.values())
    assert {n for n, sid in reads.items() if got[sid] is True} == {lane}, got


def test_assign_run_runs_no_other_branch_and_is_not_a_degrade():
    from services.runtime.specs.run_terminal import degrade_causes

    vars_ = _vars("assign")
    others = (*OLD_BRANCH, *NEW_BRANCH, "s07t1_jira_get_transitions", "s07t2_transition",
              "s07t3_jira_transition", "s04_narrative")
    assert _verdicts(vars_, others) == dict.fromkeys(others, False)
    assert _verdicts(vars_, (ASSIGN_WRITE,)) == {ASSIGN_WRITE: True}
    steps = _steps()
    skipped = {sid: {"skipped": True} for sid in (
        "s06c_jira_update_issue", "s07c_jira_transition", "s06kc_jira_update_issue",
        "s07kc_jira_transition", "s07t3_jira_transition")}
    assert degrade_causes([steps[s] for s in skipped], skipped, vars_={**vars_, **skipped}) == []


def test_assign_write_is_skipped_loudly_when_no_one_can_be_assigned():
    from services.runtime.specs.run_terminal import degrade_causes

    vars_ = _vars("assign")
    vars_["s05az_actor"] = {"rows_derived": [{"fields": {}}]}
    step = _steps()[ASSIGN_WRITE]
    assert _verdicts(vars_, (ASSIGN_WRITE,)) == {ASSIGN_WRITE: False}
    skipped = {ASSIGN_WRITE: {"skipped": True}}
    assert [t for t, _ in degrade_causes([step], skipped, vars_={**vars_, **skipped})] == [
        "Không xác định được Monitor để gắn Assignee — AMS gắn trên Jira."]


@pytest.mark.parametrize("lane", ["review", "conclusion", "confirm"])
def test_assign_only_run_is_false_on_every_other_lane(lane):
    s00 = _vars(lane)["s00_run_inputs"]["rows_derived"][0]
    assert s00["assign_only_run"] is False


def test_the_assign_write_is_gated_by_its_own_card():
    from services.runtime.tools.mcp_gate import _gating_approvals, enforced_approval_upstream

    steps = list(_steps().values())
    write = _steps()[ASSIGN_WRITE]
    assert enforced_approval_upstream(steps, write)
    assert {a["id"] for a in _gating_approvals(steps, ASSIGN_WRITE)} == {ASSIGN_CARD}
    assert write["for_each"]["actor_from"] == "${item.monitor_email}"
    assert write["skill_ref"]["skill_id"] == "mcp_jira_write_jira_update_issue"
    assert write["params"]["fields"] == "${s05az_actor.rows_derived.0.fields}"  # Assignee ONLY


def test_the_w1_pack_with_the_new_branches_passes_the_loader_gate():
    _validate_w1()


def test_reject_steps_are_valid_and_list_the_reject_chain():
    from services.runtime.reject_steps import validate_reject_steps

    steps = _steps()
    assert validate_reject_steps(list(steps.values())) == []
    for card, chain in REJECT_CHAINS.items():
        listed = steps[card]["on_reject_steps"]
        assert list(chain) == listed[:3], card
        assert [s for s in listed if s.startswith(("s05r_", "s05kr_", "s05hr_"))] == list(
            {OLD_CARD: OLD_REJECT, CARD: NEW_REJECT, CHAT_CARD: CHAT_REJECT}[card])


# ── T-4 / R-6: every write after a card runs as the actor of ITS chain ───────────────

@pytest.mark.parametrize("actor", sorted(WRITES_OF))
def test_writes_run_as_the_actor_row_of_their_chain(actor):
    from services.runtime.step_for_each import child_step, config_problems
    from services.runtime.tools.mcp_policy import _ancestors

    steps = _steps()
    all_steps = list(steps.values())
    for sid in WRITES_OF[actor]:
        step = steps[sid]
        fe = step["for_each"]
        evidence = sid in ("s06a_jira_add_attachment", "s06ka_jira_add_attachment",
                           "s06ha_jira_add_attachment")
        # #2587: s06kc iterates s05cz_actor.rows_derived.0.update_items ([] skips PUT when
        # post-approval narrowing leaves no fields, keeping s06kc.guard & settled_false untouched)
        if evidence:
            want = (f"${{{actor}.rows_derived.0.evidence_items || "
                    "s04d_evidence_items.rows_derived.0.evidence_items}")
        elif sid == "s06kc_jira_update_issue":
            want = f"${{{actor}.rows_derived.0.update_items || s04c_actor.rows_derived}}"
        else:
            want = f"${{{actor}.rows_derived || s04c_actor.rows_derived}}"
        assert fe["over"] == want, sid
        assert fe["actor_from"] == "${item.monitor_email}" and fe["on_item_error"] == "fail"
        assert "actor_fallback" not in fe and config_problems(step) == [], sid
        assert actor in _ancestors(all_steps, sid), sid          # the row exists before the write
        child = child_step({**step, "inputs": {"step_id": sid}}, 0,
                           {"key": KEY, "monitor_email": EMAIL_NOW})
        assert child["inputs"]["_item_actor_sub"] == EMAIL_NOW


def test_no_write_after_a_card_is_left_on_the_card_time_actor():
    """``s04c_actor`` is only the second alternative of ``over`` (so the planned rows of the
    card resolve before the chain ran): never the only source of a write."""
    for sid, step in _steps().items():
        fe = step.get("for_each") or {}
        assert fe.get("over") != "${s04c_actor.rows_derived}", sid


@pytest.mark.parametrize(("lane", "card"), sorted(CARD_OF.items()))
def test_each_chain_reads_after_its_card_and_looks_the_monitor_up_first(lane, card):
    from services.runtime.tools.mcp_policy import _ancestors

    read, lookup, actor = CHAINS[lane]
    steps = _steps()
    all_steps = list(steps.values())
    # #3047: the conclusion chain also follows the manual card (only one of the two runs)
    assert steps[read]["depends_on"] == [card] + (
        ["s05cm_conclusion_manual_approval"] if lane == "conclusion" else [])
    assert steps[read]["skill_ref"]["skill_id"] == "mcp_jira_jira_get_issue"
    assert steps[read]["params"] == {"issue_key": "${issue_key}"}
    assert steps[lookup]["depends_on"] == [read]
    assert steps[lookup]["skill_ref"]["skill_id"] == "mcp_jira_jira_get_user_access"
    assert steps[lookup]["params"] == {"username": "${monitor}"}
    assert set(steps[actor]["depends_on"]) == {lookup, read}
    assert {card, read, lookup} <= _ancestors(all_steps, actor)


# ── R-6: the actor is the Monitor chosen on the card, else the one now on the ticket ──

def _actor(step_id: str, **row) -> dict:
    base = {"key": KEY, "chosen": "", "chosen_email": "", "card_monitor": "", "now_monitor": "",
            "now_email": "", "assignee_in": "", "due": None, "problem": None,
            # #2587: s05cz_actor post-approval narrowing inputs (defaults keep non-uc runs unchanged)
            "now_issue": {"key": KEY, "status": "0. OPEN", "summary": "s",
                          "created": "2026-11-30T10:00:00.000+0700", "issuetype": "Incident",
                          "monitor_name": row.get("now_monitor") or ""},
            "open_cfg": [{"status": "0. OPEN"}, {"status": "8. Re-Open"}],
            "from_uc_fallback": False, "planned_assignee": "", "planned_fields": {},
            "base_body": "", "no_conclusion": False}
    return _derive(_steps()[step_id], {**base, **row})


@pytest.mark.parametrize("sid", ACTOR_STEPS)
@pytest.mark.parametrize(("case", "row", "email", "chosen"), [
    # TADS-67138: the card was made with Monitor A, the ticket now has B, nothing chosen on the card
    ("ticket_monitor_changed_while_the_card_waited",
     {"chosen": "A", "chosen_email": EMAIL_CARD, "card_monitor": "A", "now_monitor": "B",
      "now_email": EMAIL_NOW}, EMAIL_NOW, False),
    ("monitor_chosen_on_the_card_wins_over_the_ticket",
     {"chosen": "C", "chosen_email": EMAIL_CARD, "card_monitor": "A", "now_monitor": "B",
      "now_email": EMAIL_NOW}, EMAIL_CARD, True),
    ("ticket_had_no_monitor_and_the_approver_chose_one",
     {"chosen": "C", "chosen_email": EMAIL_CARD, "card_monitor": "", "now_monitor": "",
      "now_email": ""}, EMAIL_CARD, True),
    ("nothing_chosen_ticket_got_a_monitor_meanwhile",
     {"chosen": "", "chosen_email": "", "card_monitor": "", "now_monitor": "B",
      "now_email": EMAIL_NOW}, EMAIL_NOW, False),
    ("monitor_removed_from_the_ticket_falls_back_to_the_handed_one",
     {"chosen": "A", "chosen_email": EMAIL_CARD, "card_monitor": "A", "now_monitor": "",
      "now_email": ""}, EMAIL_CARD, False),
    ("ticket_monitor_without_email_is_blank_not_the_stale_one",
     {"chosen": "A", "chosen_email": EMAIL_CARD, "card_monitor": "A", "now_monitor": "B",
      "now_email": ""}, "", False),
    ("nobody_named_anywhere", {}, "", False),
], ids=lambda v: v if isinstance(v, str) else None)
def test_actor_is_the_monitor_chosen_on_the_card_else_the_one_now_on_the_ticket(
        sid, case, row, email, chosen):
    got = _actor(sid, **row)
    assert got["monitor_email"] == email, (sid, case)
    assert got["chosen_on_card"] is chosen, (sid, case)
    assert got["key"] == KEY


def test_the_actor_derivations_are_one_rule_in_every_chain():
    steps = _steps()
    rule = {d["as"]: d["expr"] for d in steps["s05z_actor"]["params"]["derivations"]
            if d["as"] in ("chosen_on_card", "monitor_email")}
    assert set(rule) == {"chosen_on_card", "monitor_email"}
    for sid in ACTOR_STEPS:
        mine = {d["as"]: d["expr"] for d in steps[sid]["params"]["derivations"]
                if d["as"] in rule}
        assert mine == rule, sid


def test_the_actor_row_reads_the_ticket_after_the_card_not_the_one_before_it():
    """Wiring (``${…}`` → row): ``now_*`` come from the NEW read, ``card_monitor`` from the read
    made when the card was created (``s02a``), ``chosen`` from the run's own ``monitor`` (the
    value the approver may have changed), the lookup from its own step."""
    steps = _steps()
    vars_ = {"issue_key": KEY, "monitor": "A",
             "s02a_jira_get_issue": {"monitor_name": "A", "monitor_email": "old@example.com"},
             "s05x_jira_get_issue": {"monitor_name": "B", "monitor_email": EMAIL_NOW},
             "s05y_monitor_email": {"email": EMAIL_CARD},
             "s02d_evidence_check": {"skipped": True}}
    row = _resolve(steps["s05z_actor"]["inputs"]["rows"][0], vars_)
    assert row["chosen"] == "A" and row["card_monitor"] == "A"
    assert (row["now_monitor"], row["now_email"], row["chosen_email"]) == ("B", EMAIL_NOW,
                                                                         EMAIL_CARD)
    assert _derive(steps["s05z_actor"], row)["monitor_email"] == EMAIL_NOW
    # the lookup skipped (no Monitor on the run): blank, never a crash
    vars_["s05y_monitor_email"] = {"skipped": True}
    assert _resolve(steps["s05z_actor"]["inputs"]["rows"][0], vars_)["chosen_email"] == ""


@pytest.mark.parametrize("sid", ["s05z_actor", "s05cz_actor"])
def test_evidence_items_carry_the_actor_of_the_chain(sid):
    due = [{"ref": "minio://agentos-artifacts/tenants/long_chau/runs/r/a.png", "filename": "a.png"}]
    got = _actor(sid, chosen="A", chosen_email=EMAIL_CARD, card_monitor="A", now_monitor="B",
                 now_email=EMAIL_NOW, due=due, problem="")
    assert got["evidence_items"] == [{"key": KEY, "monitor_email": EMAIL_NOW, "ref": due[0]["ref"],
                                      "filename": "a.png"}]
    refused = _actor(sid, due=due, problem="thiếu tên tệp")
    assert refused["evidence_items"] == "Không đính kèm ảnh bằng chứng: thiếu tên tệp"
    assert _actor(sid)["evidence_items"] == []                   # no evidence asked: nothing due


def test_assign_actor_names_the_current_monitor_as_the_assignee():
    unchanged = _actor("s05az_actor", chosen="A", chosen_email=EMAIL_CARD, card_monitor="A",
                       now_monitor="B", now_email=EMAIL_NOW, assignee_in="A")
    assert (unchanged["monitor"], unchanged["assignee_name"]) == ("B", "B")
    assert unchanged["fields"] == {"assignee": {"name": "B"}}
    assert _actor("s05az_actor", assignee_in="A")["fields"] == {"assignee": {"name": "A"}}
    assert _actor("s05az_actor")["fields"] == {}


# ── review P1-1 / P1-4: every card says who the writes after it run as ───────────────

def _cards() -> dict[str, dict]:
    return {sid: s for sid, s in _steps().items() if s.get("type") == "approval"}


def test_every_w1_02_card_with_item_actor_writes_declares_the_actor_source():
    """The writes after a card run as the actor row of its chain (``item_actor_pat``), so the
    decide-time PAT gate must check the SAME person: the card declares where to read them
    (generic data, ``api/_approval_actor_ready``). A card without it falls back to the stored
    ``actor_ref`` (the Monitor at card time) — the wrong person once the ticket changed."""
    assert _wf()["definition"]["mcp_server_strategies"]["jira-write"] == "item_actor_pat"
    cards = _cards()
    # a new card must be added to the chains too; #3047 s05cm shares the conclusion chain
    assert set(cards) == set(CARD_OF.values()) | {"s05cm_conclusion_manual_approval",
                                                  "s05m_monitor_confirm_approval"}  # #3166 R-14
    for sid, card in cards.items():
        assert card.get("actor_source") == ACTOR_SOURCE, sid


def test_actor_source_is_a_closed_shape_of_non_empty_names():
    for sid, card in _cards().items():
        src = card["actor_source"]
        assert set(src) == set(ACTOR_SOURCE), sid
        assert all(isinstance(v, str) and v.strip() == v and v for v in src.values()), sid
    declared = {i["name"] for i in _wf()["definition"]["inputs"]}
    assert {ACTOR_SOURCE["input"], ACTOR_SOURCE["item_input"]} <= declared


def _chains_of(card: str) -> list[tuple[str, str, str]]:
    """The re-read chains that follow ``card``: after the decision, and after a rejection."""
    chains = [chain for lane, chain in CHAINS.items() if CARD_OF[lane] == card]
    return [*chains, *([REJECT_CHAINS[card]] if card in REJECT_CHAINS else [])]


@pytest.mark.parametrize("card", sorted(CARD_OF.values()))
def test_actor_source_describes_the_chain_the_pack_runs_after_the_card(card):
    """One rule, two readers: the declaration and the pack's own chain name the same tools,
    arguments and fields (read the ticket → username → resolve the e-mail)."""
    src = _steps()[card]["actor_source"]
    steps = _steps()
    for read, lookup, actor in _chains_of(card):
        assert steps[read]["skill_ref"]["skill_id"] == f"mcp_jira_{src['read_tool']}", read
        assert steps[read]["params"] == {src["read_arg"]: "${" + src["item_input"] + "}"}, read
        assert steps[lookup]["skill_ref"]["skill_id"] == f"mcp_jira_{src['resolve_tool']}", lookup
        assert steps[lookup]["params"] == {src["resolve_arg"]: "${" + src["input"] + "}"}, lookup
        row = steps[actor]["inputs"]["rows"][0]
        assert row["key"] == "${" + src["item_input"] + "}", actor
        assert row["chosen"] == "${" + src["input"] + " || ''}", actor
        assert row["now_monitor"] == "${" + f"{read}.{src['read_field']}" + " || ''}", actor
        assert row["chosen_email"] == "${" + f"{lookup}.{src['resolve_field']}" + " || ''}", actor


def test_the_card_input_the_approver_may_change_is_the_declared_actor_input():
    """Rule 1 (amendment wins) is only reachable when the card lets the approver change the
    input the actor source names; the cards that edit nothing never amend it."""
    cards = _cards()
    editable = {sid: [e["name"] if isinstance(e, dict) else e
                      for e in card.get("editable_inputs") or []]
                for sid, card in cards.items()}
    assert {sid for sid, names in editable.items() if ACTOR_SOURCE["input"] in names} == {
        OLD_CARD, "s05m_monitor_confirm_approval"}  # #3166 R-14: AMS may change the Monitor


# ── guards: every branch of the other cards leaves the assign-only run alone ─────────

def test_every_write_branch_guard_excludes_the_assign_only_run():
    steps = _steps()
    needle = "not s00_run_inputs.rows_derived.0.assign_only_run"
    for sid in ("s05_approval", "s05rx_jira_get_issue", "s05ry_monitor_email", "s05rz_actor",
                "s05r_rejecter", "s05r_jira_update_issue",
                "s05x_jira_get_issue", "s05y_monitor_email", "s05z_actor",
                "s06a_jira_add_attachment", "s06b_jira_add_comment", "s06c_jira_update_issue",
                "s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition"):
        assert needle in steps[sid]["guard"], sid
    for sid in ("s06c_jira_update_issue", "s07c_jira_transition"):
        assert "assign_only_run" in steps[sid]["degrade_when_skipped"]["unless"], sid


def test_versions_and_overlay_follow():
    wf01 = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")
    assert (wf01["version"], _wf()["version"]) == ("1.172.1", "2.6.0")  # #3378: W1-02 2.6.0  #2934: W1-02 1.65.0 (câu mẫu AMS; + earlier bumps #2955); #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2535: W1-02 1.51.0 (issue_type_to); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2454: W1-02 1.43.2 (reply_greeting); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2443: W1-02 Start Date; #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420: W1-01 1.60.0 (s08d image shrink); #2413 R-11: W1-01 1.59.0; #2411-#2413: W1-01 1.58.0, W1-02 1.42.0; #2367 (code in name); #2414: W1-01 1.57.2 (INC-06.1 fields row); #2375: W1-01 1.57.1; #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2394: W1-01 1.56.0 (INC-21.1 shop + print_type rows); #2321: W1-01 1.55.2 (FADS · INC-02.1 fields row); #2302: W1-01 1.55.1 (INC-12.3 route / keywords, INC-12.x fields; ci sync); #2371: W1-01 1.53.1 (thiếu dữ liệu giữ trạng thái); #2366: W1-02 1.35.0 (lane by ticket Monitor); #2361 follow-up: W1-02 1.34.0 (từ chối không comment); #2345: W1-01 1.53.0 (s03v_requester_version); #2361 lát 1: W1-02 1.33.0 (thẻ duyệt gọn); #2357: W1-01 1.52.0 (fields_plan@1.2.0); #2360; #2201 K5: W1-01 1.50.0 (s06_chat_confirm); #2335: W1-02 1.32.0 (K6 comment + card); #2334: W1-02 1.30.0 (reply → W1-04); #2025 W1-01 1.47.1 (+ INC-06.1 target), then #2332: W1-01 1.48.0 (fields_plan@1.1.0, Monitor gate by route), then #2333: W1-01 1.49.0 (s03r_required); #2317: W1-02 1.29.1; #2205: W1-01 1.47.0 (+ wf_ams_sr_24_1 target, above ci 1.46.1); #2293: W1-01 1.46.1 (route INC-13.1); #2284: W1-02 1.29.0 (Due date → Thursday after the Wednesday train); #2275: W1-01 1.46.0 (library-ams-intake); #2219: W1-01 1.45.5 (fields 1.19.0); #2310: W1-02 1.39.0
    overlay = json.loads(AUTHORING.read_text("utf-8"))["workflows"]["wf_ams_w1_02"]
    assert overlay["version"] == _wf()["version"]


def test_no_use_case_code_in_the_new_steps():
    import re

    steps = _steps()
    new = {s for chain in (*CHAINS.values(), *REJECT_CHAINS.values()) for s in chain}
    new |= {ASSIGN_CARD, ASSIGN_WRITE}
    assert len(new) == 26
    for sid in new:
        assert not re.search(r"\b(INC|SR)-\d", json.dumps(steps[sid], ensure_ascii=False)), sid
