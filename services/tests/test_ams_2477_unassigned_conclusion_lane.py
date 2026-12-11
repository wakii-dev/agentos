"""#2477 — W1-02: a conclusion that names nobody takes the conclusion lane (owner 2026-11-25).

Root (CI, FADS-52605 run_3d4bd24c69d047f9 / FADS-52616 run_910785afbed142f0, INC-21.1 conclusion
8b: pl null, assignee_team null, Monitor 106178 in AMS): ``uc_unassigned`` true ⇒
``conclusion_run`` false ⇒ ``conclusion_lane`` false ⇒ the run stopped on ``s05_approval``, the
card with ``editable_inputs`` that can never be auto-approved, and waited for a person.

Fix in pack data, one path: ``s02h_ticket_state.conclusion_lane`` = (``conclusion_run`` OR
``uc_unassigned``) AND the SAME Monitor condition (well-formed, on the ticket, in
``ams_monitors``). On that lane ``s02e_transform.assignee_final`` falls back to the ticket's
Monitor when the run names nobody, so the existing ``fields`` → ``s06kc_jira_update_issue`` write
sets Assignee = Monitor; ``confirmed_run`` (… and not uc_unassigned) keeps ``s07k*`` off, so the
status stays; ``s08k_reply_handoff`` still hands the reply to W1-04. A Monitor outside AMS or
none ⇒ ``s05_approval`` as before.

Offline, no DB: the pack's own expressions / guards (helpers of the #2226 and #2393 suites) and
the golden cases on the shared fake engine. Red when the pack change is reverted: every test
except the two marked «unchanged».
"""
from __future__ import annotations

import json
import re

import pytest

from services.tests import test_ams_2393_uc_unassigned as unassigned
from services.tests import test_s1_w1_02_pic_evidence as engine
from services.tests.test_ams_w1_02_conclusion_approval import (
    CARD, MONITOR, NEW_BRANCH, OLD_BRANCH, OLD_CARD, W1, _derive, _resolve, _run_vars, _steps,
    _verdicts, _wf,
)

NOTE = ("Kết luận không cần chuyển đội dự án: giao AMS (Monitor) theo dõi, giữ nguyên trạng thái "
        "ticket.")
OUTSIDE = "nhanvienmau01"
REPLY = {"reply_result": "Đơn 1: Đã thu đủ.", "reply_cause": "isPayment = True."}
MOVES = ("s07ka_jira_get_transitions", "s07kb_transition", "s07kc_jira_transition")
LANE_WRITES = ("s06kb_jira_add_comment", "s06kc_jira_update_issue")
CASE_LANE = "uc_unassigned_ams_monitor_takes_conclusion_lane"
CASE_OUTSIDE = "uc_unassigned_monitor_outside_ams_keeps_editable_card"
CASE_PL = "conclusion_run_uses_auto_approvable_card"


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(engine._pack(), engine.TENANT)


def _row(vars_: dict, sid: str) -> dict:
    return vars_[sid]["rows_derived"][0]


def _unassigned(**inputs) -> dict:
    return _run_vars(pl="", **inputs)


# ── the lane: same Monitor condition, one more kind of run ───────────────────

@pytest.mark.parametrize(("ticket_monitor", "lane"), [(MONITOR, True), (OUTSIDE, False),
                                                      ("", False), ("a b", False)])
def test_unassigned_conclusion_takes_the_lane_only_with_an_ams_monitor(ticket_monitor, lane):
    vars_ = _unassigned(ticket_monitor=ticket_monitor)
    s00 = _row(vars_, "s00_run_inputs")
    assert (s00["uc_unassigned"], s00["conclusion_run"], s00["confirmed_run"]) == (True, False,
                                                                                    False)
    assert _row(vars_, "s02h_ticket_state")["conclusion_lane"] is lane
    cards = _verdicts(vars_, (CARD, OLD_CARD, "s05h_chat_approval", "s05a_assign_approval",
                              "s05t_confirm_approval"))
    assert [sid for sid, on in cards.items() if on is True] == [CARD if lane else OLD_CARD]
    # the lane's Monitor condition is one expression: a conclusion WITH a PL decides the same
    assert _row(_run_vars(ticket_monitor=ticket_monitor), "s02h_ticket_state")[
        "conclusion_lane"] is lane


def test_the_placeholder_pl_is_nobody_too():
    hold = unassigned._tables()["ams_pl_placeholders"][0]["value"]
    assert _row(_run_vars(pl=hold), "s02h_ticket_state")["conclusion_lane"] is True


@pytest.mark.parametrize("mode", [{"handoff": False, "pl": ""},
                                  {"pl": "", "monitor_only": True, "fields_only": True},
                                  {"pl": "", "fields_only": True},
                                  {"pl": "", "fields_only": True, "chat_decided": True},
                                  {"pl": "", "assign_only": True},
                                  {"pl": "", "transition_only": True},
                                  {"pl": "", "labels": ["PayNT"]},
                                  {"pl": "", "assignee": "u12345"}])
def test_other_runs_without_a_pl_stay_off_the_lane(mode):
    """Unchanged: manual, monitor_only, fields_only, chat_decided, assign_only, transition_only
    runs and label-only / assignee-only conclusions never reach the conclusion card."""
    vars_ = _run_vars(**mode)
    assert _row(vars_, "s00_run_inputs")["uc_unassigned"] is False
    assert _row(vars_, "s02h_ticket_state")["conclusion_lane"] is False
    assert _verdicts(vars_, (CARD,))[CARD] is False


def test_every_caller_that_can_name_nobody_reaches_the_lane():
    """The callers are enumerated from the packs (#2393 suite); no use-case name in W1-02."""
    steps = _steps()
    reached = 0
    for _, _, hi in unassigned.CALLERS:
        s00 = unassigned._caller_run(hi, set())
        if s00["uc_unassigned"] is not True:
            continue
        vars_ = {"table": unassigned._tables(), "s00_run_inputs": {"rows_derived": [s00]},
                 "s02a_jira_get_issue": {"status": "0. OPEN", "monitor_name": MONITOR}}
        step = steps["s02h_ticket_state"]
        assert _derive(step, _resolve(step["inputs"]["rows"][0], vars_))["conclusion_lane"] is True
        reached += 1
    assert reached >= 25
    for sid in ("s00_run_inputs", "s02h_ticket_state", "s02e_transform", CARD):
        assert not re.search(r"\b(INC|SR)-\d|wf_ams_(inc|sr)_", json.dumps(steps[sid])), sid


# ── the writes: comment + fields as the lane does, no move, reply handed on ──

def test_the_unassigned_lane_writes_but_never_moves_the_status():
    from services.runtime.specs.run_terminal import degrade_causes

    steps = _steps()
    vars_ = _unassigned(**REPLY)
    assert _verdicts(vars_, LANE_WRITES) == dict.fromkeys(LANE_WRITES, True)
    assert _verdicts(vars_, MOVES) == dict.fromkeys(MOVES, False)
    assert _verdicts(vars_, OLD_BRANCH) == dict.fromkeys(OLD_BRANCH, False)
    assert _verdicts(vars_, ("s08k_reply_handoff", "s08_reply_handoff")) == {
        "s08k_reply_handoff": True, "s08_reply_handoff": False}
    skipped = {"s07kc_jira_transition": {"skipped": True}}
    # #2587: empty Assignee assigns Monitor (NOTE); kept Assignee states keeping current Assignee
    vars_assign = {**vars_, "s02e_transform": {"rows_derived": [
        {**vars_["s02e_transform"]["rows_derived"][0], "assignee_from_uc_fallback": True}]}}
    causes = [t for t, _ in degrade_causes([steps["s07kc_jira_transition"]], skipped,
                                           vars_={**vars_assign, **skipped})]
    assert causes == [NOTE]  # the one reason: no «chưa được xác nhận» line for a no-PL run
    vars_keep = {**vars_, "s02e_transform": {"rows_derived": [
        {**vars_["s02e_transform"]["rows_derived"][0], "assignee_from_uc_fallback": False}]}}
    causes_keep = [t for t, _ in degrade_causes([steps["s07kc_jira_transition"]], skipped,
                                                vars_={**vars_keep, **skipped})]
    assert causes_keep == [
        "Kết luận không cần chuyển đội dự án: giữ nguyên Assignee hiện tại và trạng thái ticket."]


def test_a_conclusion_with_a_pl_still_moves_the_ticket():
    """Unchanged: the PL / team conclusion keeps every step of its lane, the move included."""
    for inputs in ({}, {"pl": "", "assignee_team": "ict"}):
        vars_ = _run_vars(**inputs)
        assert _row(vars_, "s00_run_inputs")["uc_unassigned"] is False
        assert _verdicts(vars_, NEW_BRANCH) == dict.fromkeys(NEW_BRANCH, True), inputs


# ── Assignee = the ticket's Monitor, through the existing fields write ───────

def _assignee_final(**col) -> str:
    from services.runtime.specs.expr_engine import evaluate

    issue = {"key": "FADS-52605", "status": "0. OPEN", "summary": "Ticket mau",
             "created": "2026-11-30T09:00:00.000+0700", "issuetype": "Incident",
             "assignee": None, "monitor_name": MONITOR}
    base = {"issue_key_in": "FADS-52605", "s02a_issue": issue,
            "monitor_user": "", "monitor_only_on": False, "assignee": "", "pl_assignee": "",
            "ticket_monitor": MONITOR, "uc_unassigned": False, "conclusion_lane": False,
            "status_open": True, **col}
    for d in _steps()["s02e_transform"]["params"]["derivations"]:
        if d["as"].startswith("s02a_") or d["as"] in ("ticket_assignee_now", "uc_monitor_ok",
                                                     "assignee_final"):
            base[d["as"]] = evaluate(d["expr"], {"col": base})
            if d["as"] == "assignee_final":
                return base["assignee_final"]
    raise AssertionError("assignee_final derivation missing")


def test_assignee_is_the_tickets_monitor_only_for_the_unassigned_lane():
    assert _assignee_final(uc_unassigned=True, conclusion_lane=True) == MONITOR
    # not on the lane (Monitor outside AMS / none): nobody, as before
    assert _assignee_final(uc_unassigned=True) == ""
    assert _assignee_final(uc_unassigned=True, conclusion_lane=None) == ""
    # a ticket that already left Open / Re-Open keeps whoever is assigned (review 2026-11-25)
    assert _assignee_final(uc_unassigned=True, conclusion_lane=True, status_open=False) == ""
    assert _assignee_final(uc_unassigned=True, conclusion_lane=True, status_open=None) == ""
    # a PL conclusion whose PL has no single person still assigns nobody (#2139)
    assert _assignee_final(conclusion_lane=True) == ""
    # anybody the run names wins; the scan run keeps its own rule
    assert _assignee_final(uc_unassigned=True, conclusion_lane=True, assignee="u1") == "u1"
    assert _assignee_final(conclusion_lane=True, pl_assignee="TrungTM7") == "TrungTM7"
    assert _assignee_final(monitor_only_on=True, monitor_user="90001", uc_unassigned=True,
                           conclusion_lane=True) == "90001"


def test_s02e_reads_the_lane_and_the_ticket_monitor_from_their_one_source():
    steps = _steps()
    row = steps["s02e_transform"]["inputs"]["rows"][0]
    assert row["conclusion_lane"] == "${s02h_ticket_state.rows_derived.0.conclusion_lane?}"
    assert row["ticket_monitor"] == "${s02a_jira_get_issue.monitor_name || ''}"
    assert row["ticket_monitor"] == steps["s02h_ticket_state"]["inputs"]["rows"][0]["ticket_monitor"]
    assert "ams_monitors" not in json.dumps(steps["s02e_transform"])  # no second AMS check
    assert "s02h_ticket_state" in steps["s02e_transform"]["depends_on"]
    order = list(steps)
    for sid, step in steps.items():  # the list order every engine can run in
        for dep in step.get("depends_on") or []:
            assert order.index(dep) < order.index(sid), (sid, dep)


# ── the card and the sentence ────────────────────────────────────────────────

def _note(unassigned_run, lane) -> str:
    from services.runtime.specs.expr_engine import evaluate

    issue = {"key": "FADS-52605", "status": "0. OPEN", "summary": "Ticket mau",
             "created": "2026-11-30T09:00:00.000+0700", "issuetype": "Incident",
             "assignee": None, "monitor_name": MONITOR}
    col = {"issue_key_in": "FADS-52605", "s02a_issue": issue, "ticket_monitor": MONITOR,
           "status_open": True, "uc_unassigned": unassigned_run, "conclusion_lane": lane,
           "no_conclusion": False, "nc_reason": ""}
    for d in _steps()["s02e_transform"]["params"]["derivations"]:
        if d["as"].startswith("s02a_") or d["as"] in ("ticket_assignee_now", "uc_monitor_ok",
                                                     "uc_unassigned_note"):
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col["uc_unassigned_note"]


def test_the_lane_card_needs_no_click_and_says_what_happens():
    from services.runtime import approval_auto_rules as rules

    card = _steps()[CARD]
    assert "editable_inputs" not in card and card[rules.ALLOW_FLAG] is True
    assert rules.step_refusal(_wf()["definition"], CARD) is None
    assert "${s02e_transform.rows_derived.0.uc_unassigned_note || ''}" in card["payload"]["summary"]
    assert _note(True, True) == "\n\n" + NOTE and _note(False, True) == ""
    # off the lane nobody is assigned: the sentence must not claim the Monitor keeps the ticket
    assert _note(True, False) == "\n\n" + unassigned.NOTE + "." and _note(True, None) == _note(True, False)
    assert NOTE.count(".") == 1 and len(NOTE) <= 110
    assert not re.search(r"run_id|API|UTC|\bstep\b|uc_unassigned|lane", NOTE)
    for sid, said in (("s07c_jira_transition", unassigned.NOTE),
                      ("s07hc_jira_transition", unassigned.NOTE)):
        cases = _steps()[sid]["degrade_when_skipped"]["cases"]
        assert [c["reason"] for c in cases if c["when"].endswith(".uc_unassigned")
                and "confirmed_run" not in c["when"]] == [said + "."], sid
    kc_cases = _steps()["s07kc_jira_transition"]["degrade_when_skipped"]["cases"]
    assert [c["reason"] for c in kc_cases if ".uc_unassigned" in c["when"]
            and "confirmed_run" not in c["when"]] == [
        NOTE,
        "Kết luận không cần chuyển đội dự án: giữ nguyên Assignee hiện tại và trạng thái ticket.",
    ]
    for sid in ("s07kc_jira_transition", "s07c_jira_transition", "s07hc_jira_transition"):
        cases = _steps()[sid]["degrade_when_skipped"]["cases"]
        # the unassigned run is never told it lacks a consent it does not need
        assert [c["when"] for c in cases if "đồng ý cấp quyền" in c["reason"]] == [
            "s02h_ticket_state.rows_derived.0.status_open and not "
            "s00_run_inputs.rows_derived.0.confirmed_run and not "
            "s00_run_inputs.rows_derived.0.uc_unassigned"], sid


# ── the engine: the three golden cases ───────────────────────────────────────

def _golden_case(case_id: str) -> dict:
    lines = (engine.GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    return next(c for c in map(json.loads, lines[1:]) if c["id"] == case_id)


def test_engine_unassigned_with_ams_monitor_runs_the_lane(definitions, tmp_path, monkeypatch):
    case = _golden_case(CASE_LANE)
    assert [a["step_id"] for a in case["approvals"]] == [CARD]
    monitor = case["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]["monitor_name"]
    assert "pl" not in {k for k, v in case["trigger"]["inputs"].items() if v}
    assert "monitor" not in case["trigger"]["inputs"]  # the Monitor comes from the ticket
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, CASE_LANE)
    assert [t for t, _ in writes] == ["jira_add_comment", "jira_update_issue"]  # no transition
    assert engine._sent(writes, "jira_update_issue")["fields"]["assignee"] == {"name": monitor}
    assert NOTE not in engine._comment(writes)  # #2774 (TADS-68366): the note stays on AgentOS
    decisions = case["expect"]["decisions"]
    assert decisions["outputs.s08k_reply_handoff.target_workflow"] == "wf_ams_w1_04.long_chau"
    assert decisions["calls.jira-write.jira_transition"] == 0
    assert decisions["outputs.s05cz_actor.rows_derived.0.monitor_email"] == f"nv{monitor}@example.com"


def test_engine_unassigned_with_monitor_outside_ams_keeps_the_editable_card(definitions, tmp_path,
                                                                            monkeypatch):
    case = _golden_case(CASE_OUTSIDE)
    assert [a["step_id"] for a in case["approvals"]] == [OLD_CARD]
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, CASE_OUTSIDE)
    assert [t for t, _ in writes] == ["jira_add_comment", "jira_update_issue"]
    assert "assignee" not in engine._sent(writes, "jira_update_issue")["fields"]


def test_engine_conclusion_with_a_pl_is_unchanged(definitions, tmp_path, monkeypatch):
    """Unchanged: PL person as Assignee, the move to «1. Confirm», no trailing sentence."""
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, CASE_PL)
    assert [t for t, _ in writes] == ["jira_add_comment", "jira_update_issue", "jira_transition"]
    assert engine._sent(writes, "jira_update_issue")["fields"]["assignee"] == {"name": "TrungTM7"}
    assert NOTE not in engine._comment(writes)


# ── version + changelog ──────────────────────────────────────────────────────

def test_version_and_changelog_in_both_pack_files():
    overlay = json.loads((W1.parent / "authoring" / W1.name).read_text("utf-8"))
    assert _wf()["version"] == overlay["workflows"]["wf_ams_w1_02"]["version"] == "1.69.0"  # #2934: W1-02 1.65.0; #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483 Start Date = ngày chuyển Confirm
    for doc in (json.loads(W1.read_text("utf-8")), overlay):
        assert len([c for c in doc["_comment"] if c.startswith("#2477 (2026-11-25")]) == 1
