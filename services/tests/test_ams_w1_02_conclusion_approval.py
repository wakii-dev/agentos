"""#2226 — W1-02: a run WITH a conclusion has its own auto-approvable card (spec ams-w1-02-aegis
R-16…R-21, D-7; B approve 2026-11-17).

A W1-02 run handed off by a use case after its conclusion (PL / team decided by data —
``ams_w2_conclusions``, ``ams_assignee_by_pl``, ``ams_team_pic``) stopped on ``s05_approval``,
which can never be auto-approved (R-A7: it has ``editable_inputs``). Now:

* ``s00_run_inputs.conclusion_run`` — handed off (``_handoff.parent_run_id``), a real PL (after
  the placeholder filter) or an ``assignee_team``, not ``monitor_only`` / ``fields_only`` /
  ``transition_only``. Only hand-off inputs that already exist; no use-case code.
* ``s02h_ticket_state.conclusion_lane`` — plus a well-formed Monitor ON THE TICKET that is in
  the AMS team (#2366, spec ams-w1-02-aegis R-22: it no longer reads the run's ``monitor``;
  a Monitor outside AMS or none on the ticket needs the editable card: degrade-to-resolvable).
* the lane gets ``s05c_conclusion_approval`` (no ``editable_inputs``, ``auto_approve_allowed``,
  no ``auto_approve_from_parent``), its own writes ``s06ka/kb/kc`` + ``s07ka/kb/kc`` and reject
  steps ``s05kr_*``; ``s05_approval`` and its branch carry ``not conclusion_lane``. Each write
  is gated by its OWN card (``mcp_gate._enforces``), the two branches never both run, and the
  new branch is a copy of the old one (same params, same ``for_each`` as the Monitor).

Offline, no DB: the pack's expressions through ``specs.expr_engine`` (as ``column_derive``),
refs through ``executor._resolve_value``, guards through ``specs.guard``, the gate through the
loader's ``_validate_workflow``. Red when reverted: each test below.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W1_02 = "wf_ams_w1_02"
KEY = "TADS-9271"
MONITOR = "39668"
MONITOR_EMAIL = "giamsatmau@example.com"
CARD, OLD_CARD, CONFIRM_CARD = ("s05c_conclusion_approval", "s05_approval",
                                "s05t_confirm_approval")

OLD_BRANCH = ("s06a_jira_add_attachment", "s06b_jira_add_comment", "s06c_jira_update_issue",
              "s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")
NEW_BRANCH = ("s06ka_jira_add_attachment", "s06kb_jira_add_comment", "s06kc_jira_update_issue",
              "s07ka_jira_get_transitions", "s07kb_transition", "s07kc_jira_transition")
OLD_REJECT = ("s05r_rejecter", "s05r_jira_update_issue")
NEW_REJECT = ("s05kr_rejecter", "s05kr_jira_update_issue")
#: #2704: only when the use case sets reject_asks_reporter (INC-19.1 payment proof): ask the Reporter again
NEW_REJECT_ASK = ("s05ks_reject_ask", "s05kt_jira_add_comment")
OLD_WRITES = ("s06a_jira_add_attachment", "s06b_jira_add_comment", "s06c_jira_update_issue",
              "s07c_jira_transition", "s05r_jira_update_issue")
NEW_WRITES = ("s06ka_jira_add_attachment", "s06kb_jira_add_comment", "s06kc_jira_update_issue",
              "s07kc_jira_transition", "s05kr_jira_update_issue")
#: old step id → new step id, for the references the copied branch makes
RENAME = {"s07a_jira_get_transitions": "s07ka_jira_get_transitions",
          "s07b_transition": "s07kb_transition", "s05r_rejecter": "s05kr_rejecter",
          "s05_approval": CARD,
          # #2259 (spec ams-w1-02-single-card D-3): each card has its own re-read + actor chain
          "s05z_actor": "s05cz_actor", "s05rz_actor": "s05krz_actor"}
#: #2259: the re-read chain each card's ``on_reject_steps`` lists before its reject steps
OLD_REJECT_READ = ("s05rx_jira_get_issue", "s05ry_monitor_email", "s05rz_actor")
NEW_REJECT_READ = ("s05krx_jira_get_issue", "s05kry_monitor_email", "s05krz_actor")


def _pack() -> dict:
    return json.loads(W1.read_text("utf-8"))


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == W1_02)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _tables() -> dict:
    return {t["name"]: t["rows"] for t in _pack()["tables"]}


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


def _run_vars(*, handoff: bool = True, status: str = "0. OPEN", ticket_monitor: str = MONITOR,
              rejected: str | None = None, **inputs) -> dict:
    """The W1-02 blackboard up to the cards for a run with ``inputs`` — ``s00_run_inputs`` and
    ``s02h_ticket_state`` built from the pack's own bindings (tables bound), the rest preset.
    #2366: ``ticket_monitor`` (the Monitor ON THE TICKET, an AMS user by default) decides the
    conclusion lane; the run's own ``monitor`` input no longer does."""
    run = {"monitor": MONITOR, "pl": "PL1.2", "confirmed": True, **inputs}
    base = {"issue_key": KEY, "table": _tables(), **run}
    if handoff:
        base["_handoff"] = {"parent_run_id": "run_p"}
    steps = _steps()
    s00 = _derive(steps["s00_run_inputs"],
                  _resolve(steps["s00_run_inputs"]["inputs"]["rows"][0], base))
    vars_ = {**base, "s00_run_inputs": {"rows_derived": [s00]},
             "s02a_jira_get_issue": {"status": status, "monitor_name": ticket_monitor}}
    s02h = _derive(steps["s02h_ticket_state"],
                   _resolve(steps["s02h_ticket_state"]["inputs"]["rows"][0], vars_))
    matched = {"matched": [{"id": "161"}]}
    vars_.update({
        "evidence_ref": "minio://agentos-artifacts/tenants/long_chau/runs/r/x.png",
        "evidence_files": None,
        "s02h_ticket_state": {"rows_derived": [s02h]},
        "s02e_transform": {"rows_derived": [{"fields": {"duedate": "2026-10-28"}}]},
        "s04c_actor": {"rows_derived": [{"key": KEY, "monitor_email": MONITOR_EMAIL}]},
        "s05r_rejecter": {"rows_derived": [{"fields": {"assignee": {"name": "x"}}}]},
        "s05kr_rejecter": {"rows_derived": [{"fields": {"assignee": {"name": "x"}}}]},
        "s07b_transition": matched, "s07kb_transition": matched, "s07t2_transition": matched,
        OLD_CARD: {"status": "rejected" if rejected == OLD_CARD else "approved"},
        CARD: {"status": "rejected" if rejected == CARD else "approved"}})
    return vars_


def _flags(vars_: dict) -> tuple[bool, bool]:
    return (vars_["s00_run_inputs"]["rows_derived"][0]["conclusion_run"],
            vars_["s02h_ticket_state"]["rows_derived"][0]["conclusion_lane"])


def _verdicts(vars_: dict, sids) -> dict[str, bool | None]:
    steps = _steps()
    return {sid: _guard(steps[sid]["guard"], vars_) for sid in sids}


# ── R-16: the conclusion run is read from hand-off inputs only ───────────────

LANES = [
    ("handed_off_with_pl", {}, (True, True)),
    ("handed_off_with_team_only", {"pl": "", "assignee_team": "ict"}, (True, True)),
    ("run_by_hand", {"handoff": False}, (False, False)),
    ("monitor_only_scan", {"monitor_only": True, "fields_only": True}, (False, False)),
    ("fields_only", {"fields_only": True}, (False, False)),
    ("transition_only", {"transition_only": True}, (False, False)),
    # #2477 (owner 2026-11-25): a conclusion that names nobody is not a conclusion_run but takes
    # the lane when the ticket's Monitor is in AMS (it kept the editable card before)
    ("placeholder_pl_only", {"pl": "Yet to assign"}, (False, True)),
    ("no_pl_no_team", {"pl": ""}, (False, True)),
    ("no_pl_no_team_monitor_outside_ams", {"pl": "", "ticket_monitor": "nhanvienmau01"},
     (False, False)),
    # #2366: the lane reads the Monitor on the TICKET — the run's own monitor input is irrelevant
    ("no_run_monitor", {"monitor": ""}, (True, True)),
    ("malformed_run_monitor", {"monitor": "a b"}, (True, True)),
    ("no_ticket_monitor", {"ticket_monitor": ""}, (True, False)),
    ("malformed_ticket_monitor", {"ticket_monitor": "a b"}, (True, False)),
    ("monitor_outside_ams", {"ticket_monitor": "nhanvienmau01"}, (True, False)),
]


@pytest.mark.parametrize(("case", "inputs", "expected"), LANES, ids=[c[0] for c in LANES])
def test_conclusion_run_reads_only_handoff_inputs(case, inputs, expected):
    assert _flags(_run_vars(**inputs)) == expected, case


def test_monitor_outside_ams_is_flagged_by_the_existing_column():
    """The «Monitor outside AMS» row (#2160) is the s02h column the lane reads, not a copy."""
    row = _run_vars(ticket_monitor="nhanvienmau01")["s02h_ticket_state"]["rows_derived"][0]
    assert row["monitor_outside"] is True and row["conclusion_lane"] is False


# ── R-17: the new card is auto-approvable, the old one is not ────────────────

def test_conclusion_approval_is_auto_approvable_and_old_one_is_not():
    from services.runtime import approval_auto_rules as rules

    definition = _wf()["definition"]
    steps = _steps()
    card = steps[CARD]
    assert card["type"] == "approval" and card[rules.ALLOW_FLAG] is True
    assert "editable_inputs" not in card and "auto_approve_from_parent" not in card
    assert rules.step_refusal(definition, CARD) is None
    assert rules.step_refusal(definition, OLD_CARD) == rules.EDITABLE_INPUTS
    assert rules.step_refusal(definition, CONFIRM_CARD) is None  # #2135 untouched
    old = steps[OLD_CARD]
    for key in ("approver_role", "visible_to_roles", "depends_on"):
        assert card[key] == old[key], key
    assert card["payload"]["ticket_view"] == old["payload"]["ticket_view"]
    assert card["payload"]["title"] == "${s00_run_inputs.rows_derived.0.card_title_run}"
    assert card["guard"] == ("s02h_ticket_state.rows_derived.0.conclusion_lane"
                             " and not s00_run_inputs.rows_derived.0.final_assign_manual")  # #3047
    # the writes keep the Monitor's own PAT (R-20)
    assert definition["mcp_server_strategies"] == {"jira-write": "item_actor_pat",
                                                   "jira-files-write": "item_actor_pat"}


def test_conclusion_card_title():
    assert _wf()["version"] == "2.7.0"  # #3378  # #2934: W1-02 1.65.0; #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting); #2443: W1-02 1.43.1 (Start Date + nhãn thẻ, kiểu date); #2411: W1-02 1.42.0; #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2366: W1-02 1.35.0 (lane by ticket Monitor); #2361 follow-up: W1-02 1.34.0 (từ chối không comment); #2361 lát 1: W1-02 1.33.0 (thẻ duyệt gọn); #2360; #2335: W1-02 1.31.0 (K6 comment + card); #2334: reply → W1-04 (s08_reply_handoff / s08k_reply_handoff); #2317: narrative refs optional; #2284: Due date → Thursday after the Wednesday train; #2259: ticket re-read after each card + assign_only_run; #2241; #2310: W1-02 1.39.0
    s00 = _run_vars()["s00_run_inputs"]["rows_derived"][0]
    assert s00["card_title_run"] == KEY + " · Gắn PL và chuyển team dự án"  # #2361
    for inputs in ({"handoff": False}, {"monitor_only": True, "fields_only": True}):
        s00 = _run_vars(**inputs)["s00_run_inputs"]["rows_derived"][0]
        assert s00["card_title_run"] == s00["card_title"]  # scan / manual title unchanged
        assert "Gắn Monitor" in s00["card_title_run"]
    assert KEY in s00["card_title_run"]  # #2310 owner decision b: the key stays, the summary goes
    assert "s02g_card_title" not in _steps()  # #2310: step removed, the card reads s00 directly


# ── R-18: exactly one card per run ───────────────────────────────────────────

@pytest.mark.parametrize(("case", "inputs", "expected"), LANES, ids=[c[0] for c in LANES])
def test_exactly_one_approval_per_run(case, inputs, expected):
    got = _verdicts(_run_vars(**inputs), (OLD_CARD, CARD, CONFIRM_CARD))
    assert sum(1 for v in got.values() if v is True) == 1, (case, got)
    assert got[CARD] is expected[1], case
    if inputs.get("transition_only"):
        assert got[CONFIRM_CARD] is True


# ── R-19: each write is gated by its own card; the branches never both run ───

def test_each_write_is_gated_by_its_own_approval():
    from services.runtime.tools.mcp_gate import _gating_approvals, enforced_approval_upstream

    steps = list(_steps().values())
    by_id = {s["id"]: s for s in steps}
    for sid in OLD_WRITES + NEW_WRITES:
        assert enforced_approval_upstream(steps, by_id[sid]), sid
    for sid in NEW_WRITES:  # #3047: the shared re-read s05cx also waits for the manual card
        assert CARD in {a["id"] for a in _gating_approvals(steps, sid)}, sid
        assert {a["id"] for a in _gating_approvals(steps, sid)} <= {
            CARD, "s05cm_conclusion_manual_approval"}, sid
    for sid in OLD_WRITES:
        assert {a["id"] for a in _gating_approvals(steps, sid)} == {OLD_CARD}, sid


def test_the_two_branches_never_both_run():
    lane = _run_vars()
    assert _verdicts(lane, NEW_BRANCH) == dict.fromkeys(NEW_BRANCH, True)
    assert _verdicts(lane, OLD_BRANCH) == dict.fromkeys(OLD_BRANCH, False)
    for inputs in ({"handoff": False}, {"ticket_monitor": ""}, {"ticket_monitor": "nhanvienmau01"}):
        other = _run_vars(**inputs)
        assert _verdicts(other, OLD_BRANCH) == dict.fromkeys(OLD_BRANCH, True), inputs
        assert _verdicts(other, NEW_BRANCH) == dict.fromkeys(NEW_BRANCH, False), inputs
    # a conclusion run on an unconfirmed ticket: neither branch moves the status
    held = _run_vars(confirmed=False)
    moves = ("s07a_jira_get_transitions", "s07c_jira_transition",
             "s07ka_jira_get_transitions", "s07kc_jira_transition")
    assert _verdicts(held, moves) == dict.fromkeys(moves, False)


def _validate_w1(mutate=None) -> None:
    from services.tests.test_ams_sr10_status_flow import _validate_w1 as validate

    validate(mutate)


def test_the_w1_pack_with_the_conclusion_branch_passes_the_loader_gate():
    _validate_w1()


@pytest.mark.parametrize("sid", ["s06kc_jira_update_issue", "s07kc_jira_transition",
                                 "s06c_jira_update_issue", "s07c_jira_transition"])
def test_the_gate_refuses_a_write_not_behind_its_own_card(sid):
    """Red-check of the test above: without its lane conjunct a write no longer implies its
    card's guard and the loader refuses the pack."""
    from services.runtime.workforce_seed.loader import PackValidationError

    lane = "s02h_ticket_state.rows_derived.0.conclusion_lane"

    def loosen(wf: dict) -> None:
        for step in wf["definition"]["steps"]:
            if step["id"] == sid:
                step["guard"] = step["guard"].replace(" and not " + lane, "").replace(
                    " and " + lane, "")

    with pytest.raises(PackValidationError, match=sid):
        _validate_w1(loosen)


def _renamed(value):
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    for old, new in RENAME.items():
        text = text.replace(old, new)
    return json.loads(text)


def test_conclusion_lane_writes_mirror_the_review_lane():
    steps = _steps()
    for old, new in zip(OLD_BRANCH + OLD_REJECT, NEW_BRANCH + NEW_REJECT):
        a, b = steps[old], steps[new]
        assert a["skill_ref"] == b["skill_ref"], new
        # #2587: s06kb/s06kc carry narrow post-approval override_* || / update_items || on the
        # conclusion lane only (s06kb/s06kc fall back to s04e/s02e/s04c when drop_assignee is False)
        want_params = _renamed(a.get("params"))
        if new == "s06kb_jira_add_comment":
            want_params["comment_body"] = (
                "${s05cz_actor.rows_derived.0.override_comment || "
                "s04e_comment_text.rows_derived.0.comment_body}")
        elif new == "s06kc_jira_update_issue":
            want_params["fields"] = (
                "${s05cz_actor.rows_derived.0.override_fields || "
                "s02e_transform.rows_derived.0.fields}")
        assert want_params == b.get("params"), new
        assert _renamed(a.get("inputs")) == b.get("inputs"), new
        # #2259 + #2587: same for_each up to the actor chain (s05z → s05cz) and s06kc update_items
        want_fe = _renamed(a.get("for_each"))
        if new == "s06kc_jira_update_issue":
            want_fe["over"] = "${s05cz_actor.rows_derived.0.update_items || s04c_actor.rows_derived}"
        assert want_fe == b.get("for_each"), new
    assert steps["s07kb_transition"]["inputs"]["name"] == "1. Confirm"
    for old, new in (("s06c_jira_update_issue", "s06kc_jira_update_issue"),
                     ("s07c_jira_transition", "s07kc_jira_transition")):
        a, b = steps[old]["degrade_when_skipped"], steps[new]["degrade_when_skipped"]
        assert a["reason"] == b["reason"], new
        # #2477 + #2587: on the lane the unassigned conclusion splits into two mutually exclusive
        # cases: assigning Monitor (empty Assignee) vs keeping the current Assignee
        mirrored = []
        for c in _renamed(a.get("cases")) or []:
            if c["reason"] == "Kết luận này chưa giao PL/đội nên giữ nguyên trạng thái ticket.":
                mirrored.append({
                    "reason": "Kết luận không cần chuyển đội dự án: giao AMS (Monitor) theo dõi, giữ nguyên trạng thái ticket.",
                    "when": (c["when"] + " and s02e_transform.rows_derived.0.assignee_from_uc_fallback "
                             "and not s05cz_actor.rows_derived.0.drop_assignee"),
                })
                mirrored.append({
                    "reason": "Kết luận không cần chuyển đội dự án: giữ nguyên Assignee hiện tại và trạng thái ticket.",
                    "when": (c["when"] + " and (not s02e_transform.rows_derived.0.assignee_from_uc_fallback "
                             "or s05cz_actor.rows_derived.0.drop_assignee)"),
                })
            else:
                mirrored.append(c)
        # #3099: a no-conclusion run is told first, in plain words (the lane-only addition)
        nc = [{"when": "s00_run_inputs.rows_derived.0.no_conclusion_run",
               "reason": ("Chưa kiểm được tự động: ${no_conclusion_reason?} AMS (Monitor) kiểm tra tay trên ticket."
                          if new == "s06kc_jira_update_issue" else "Ticket giữ nguyên Assignee và trạng thái.")}]
        assert nc + mirrored == (b.get("cases") or []), new
        assert b["unless"] == ("(not s02h_ticket_state.rows_derived.0.conclusion_lane)"
                               " or s00_run_inputs.rows_derived.0.final_assign_manual"), new  # #3047


def test_the_new_writes_run_as_the_tickets_monitor():
    from services.runtime.step_for_each import child_step, config_problems

    steps = _steps()
    for sid in NEW_WRITES:
        step = steps[sid]
        fe = step["for_each"]
        assert fe["actor_from"] == "${item.monitor_email}" and fe["on_item_error"] == "fail", sid
        assert "actor_fallback" not in fe and config_problems(step) == [], sid
    move = steps["s07kc_jira_transition"]
    child = child_step({**move, "inputs": {"step_id": move["id"]}}, 0,
                       {"key": KEY, "monitor_email": MONITOR_EMAIL})
    assert child["inputs"]["_item_actor_sub"] == MONITOR_EMAIL


def test_a_skipped_branch_is_not_a_degrade_but_a_held_move_is():
    from services.runtime.specs.run_terminal import degrade_causes

    steps = _steps()
    lane, review = _run_vars(), _run_vars(handoff=False)
    for vars_, sids in ((lane, ("s06c_jira_update_issue", "s07c_jira_transition")),
                        (review, ("s06kc_jira_update_issue", "s07kc_jira_transition"))):
        skipped = {sid: {"skipped": True} for sid in sids}
        assert degrade_causes([steps[s] for s in sids], skipped,
                              vars_={**vars_, **skipped}) == [], sids
    held = _run_vars(confirmed=False)
    skipped = {"s07kc_jira_transition": {"skipped": True}}
    assert [t for t, _ in degrade_causes([steps["s07kc_jira_transition"]], skipped,
                                         vars_={**held, **skipped})] == [
        "Ticket chưa được xác nhận đồng ý cấp quyền — giữ nguyên trạng thái, chưa chuyển "
        "1. Confirm."]


# ── R-21: a rejected conclusion card runs its own reject steps ───────────────

def test_conclusion_reject_steps_are_valid():
    from services.runtime.reject_steps import validate_reject_steps

    steps = _steps()
    assert validate_reject_steps(list(steps.values())) == []
    # #2259: each card first reads the ticket again (R-6), then its own reject steps
    assert steps[CARD]["on_reject_steps"] == [*NEW_REJECT_READ, *NEW_REJECT, *NEW_REJECT_ASK]
    assert steps[OLD_CARD]["on_reject_steps"] == [*OLD_REJECT_READ, *OLD_REJECT]
    assert (steps["s05kr_rejecter"]["params"]["derivations"]
            == steps["s05r_rejecter"]["params"]["derivations"])


def test_a_rejection_runs_only_the_reject_steps_of_the_card_that_ran():
    lane = _run_vars(rejected=CARD)
    assert _verdicts(lane, NEW_REJECT) == dict.fromkeys(NEW_REJECT, True)
    assert _verdicts(lane, OLD_REJECT) == dict.fromkeys(OLD_REJECT, False)
    review = _run_vars(handoff=False, rejected=OLD_CARD)
    assert _verdicts(review, OLD_REJECT) == dict.fromkeys(OLD_REJECT, True)
    assert _verdicts(review, NEW_REJECT) == dict.fromkeys(NEW_REJECT, False)
    approved = _run_vars()
    assert _verdicts(approved, NEW_REJECT) == dict.fromkeys(NEW_REJECT, False)


def test_the_rejecter_reads_the_new_card_and_writes_no_comment():
    step = _steps()["s05kr_rejecter"]
    vars_ = {CARD: {"decided_by": "AMS Mẫu", "reason_note": "PL chưa đúng"},
             "s02a_jira_get_issue": {"reporter_name": "nv.mau02"},
             "s02b_jira_get_edit_fields": {"items": []},
             "table": {"ams_monitors": [{"username": "amsmau", "label": "amsmau - AMS Mẫu"}]}}
    row = _derive(step, _resolve(step["inputs"]["rows"][0], vars_))
    assert row["rejecter_username"] == "amsmau"
    assert "comment_body" not in row  # B 2026-11-20: a rejection never comments


# ── R-20: a system:auto decision of the new card stands for its enabler ──────

def test_egress_accepts_auto_decision_only_on_the_new_card(monkeypatch):
    from services.runtime.tools import mcp_egress_guard as eg
    from services.runtime.tools import mcp_external_call

    definition = _wf()["definition"]
    monkeypatch.setattr(mcp_external_call, "run_definition", lambda _conn, _run: (definition, None))
    req = eg.EgressRequest(tenant_id="long_chau", server_key="jira-write",
                           tool_name="jira_update_issue", arguments={},
                           policy=eg.ToolEgressPolicy(audience="none"),
                           data_classes=("ticket_content",), run_id="run_w102",
                           step_id="s06kc_jira_update_issue")
    auto = {"decided_by": "system:auto", "on_behalf_of": "ams.lead"}
    assert eg._auto_on_behalf(None, req, {**auto, "approval_step_id": CARD}) is True
    assert eg._auto_on_behalf(None, req, {**auto, "approval_step_id": OLD_CARD}) is False


# ── generic: no use-case code in the new expressions ─────────────────────────

def test_no_use_case_code_in_new_expressions():
    steps = _steps()
    new = ("s00_run_inputs", "s02h_ticket_state", CARD) + NEW_BRANCH + NEW_REJECT
    for sid in new:
        text = json.dumps(steps[sid], ensure_ascii=False)
        assert not re.search(r"\b(INC|SR)-\d", text), sid


def test_2704_a_rejected_proof_card_asks_the_reporter_with_the_reason_only_when_the_use_case_asks():
    steps = _steps()
    ask = steps["s05ks_reject_ask"]
    row = _derive(ask, {"key": "TADS-68149", "reason": "Ảnh chưa có số tiền chuyển khoản", "reporter_name": "70480"})
    assert row["comment_body"] == ("[~70480] AMS chưa xác nhận được chứng từ thanh toán đã gửi: Ảnh chưa có số tiền chuyển "
                                   "khoản. Nhờ anh/chị bổ sung hoặc gửi lại chứng từ (giao dịch / sao kê / xác nhận của kế "
                                   "toán) để AMS kiểm tra tiếp.")
    for sid in NEW_REJECT_ASK:
        assert "reject_asks_reporter" in steps[sid]["guard"] and "'rejected'" in steps[sid]["guard"], sid
    assert steps["s05kt_jira_add_comment"]["for_each"]["actor_from"] == "${item.monitor_email}"


def test_3343_start_date_is_written_after_the_transition_not_passed_by_the_use_case():
    """#2704 let a use case pass ``start_on_conclusion`` so W1-02 wrote Start Date even when the ticket kept its
    status. #3343 (B 2026-12-18): one rule for every use case — the day the transition runs, written by the cluster
    after the transition; a run that does not move the ticket writes none."""
    steps = _steps()
    assert "start_write" not in {d["as"] for d in steps["s02e_transform"]["params"]["derivations"]}
    assert "start_on_conclusion" not in {i["name"] for i in _wf()["definition"]["inputs"]}
    # the conclusion lane (the lane INC-19.1 / SR-01.x hand over to) writes it behind its own transition
    move, write = steps["s07kc_jira_transition"], steps["s07kf_start_date"]
    assert write["depends_on"] == ["s07ke_start_stamp"] and write["for_each"] == move["for_each"]
    assert write["guard"] == f"({move['guard']}) and (s07ke_start_stamp.rows_derived.0.write)"
