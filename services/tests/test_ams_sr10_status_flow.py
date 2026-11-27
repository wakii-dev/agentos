"""#2135 — the SR-10.1 status flow (tickets TADS-67060 / TADS-66937).

AMS approves ONE access card (SR-10.1). Once the grant is done, SR-10.1 hands W1-04 a real
conclusion, W1-04 comments and walks the ticket to «3. Testing», and every Jira write of
W1-04 is made as the ticket's Monitor.

* W1-04 writes (comment + three transitions) are a one-item ``for_each`` over
  ``s01c_actor`` with ``actor_from`` = the Monitor's email read from the ticket, and the
  workflow overrides ``jira-write`` to ``item_actor_pat``. No Monitor / no PAT ⇒ the item
  fails (``on_item_error: fail``); there is no ``actor_fallback`` to another person.
* W1-04's card (``s03_approval``) keeps its guard (the writes stay behind an ENFORCED
  approval, ``mcp_gate``) and stays eligible: with the admin policy ``inherit_parent``
  (#2285, approval-policy-admin) a hand-off from a parent a
  person approved is decided on that person's behalf (no second card); a manual run has no
  parent, so the policy's fallback applies.
* The stop reason of ``s04`` is a ``degrade_when_skipped`` CASE, which ``run_terminal``
  renders; the plain ``reason`` reached ``runs.error`` with ``${…}`` unrendered.
* SR-10.1 ``s05c_handoff`` passes ``result`` (``s05a0_comment_text.result_text``) and
  ``cause`` — W1-04's reply gate (``s01b_reply_check``) accepts them (``ready == 1``).
* W1-02 (B 2026-11-16, option (a)): a ``transition_only`` run shows only its own card
  ``s05t_confirm_approval`` (no ``editable_inputs``, ``auto_approve_allowed``), never the
  Monitor/PL card ``s05_approval``; its «1. Confirm» move is a branch of its own behind
  ``s05t`` (``s07t1``/``s07t2``/``s07t3``, the write as the Monitor). A normal run keeps
  ``s05`` and ``s07a``/``s07b``/``s07c``. Every W1 workflow passes the loader's
  ``_validate_workflow`` (``mcp_gate.assert_mcp_gate``) unchanged.

Offline, no DB: the pack's expressions run through ``specs.expr_engine`` (as
``column_derive`` does), refs through ``executor._resolve_value``, guards through
``specs.guard``, the stop reason through ``specs.run_terminal``.

Red when reverted: each test below.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W6 = PACKS / "ams-w6-access-config-admin.json"
W1_04, SR10 = "wf_ams_w1_04", "wf_ams_sr_10_1"
WRITES = ("s04_jira_add_comment", "s05c_jira_transition", "s06c_jira_transition",
          "s07c_jira_transition")
MONITOR = "giamsatmau@example.com"
KEY = "TADS-9411"


def _wf(path: Path, wf_id: str) -> dict:
    return next(w for w in json.loads(path.read_text("utf-8"))["workflows"]
                if w["id"] == wf_id)


def _steps(path: Path, wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(path, wf_id)["definition"]["steps"]}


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


def _actor_row(monitor_email: str) -> dict:
    """``s01c_actor``'s one row, from a ticket read with ``monitor_email``."""
    step = _steps(W1, W1_04)["s01c_actor"]
    vars_ = {"issue_key": KEY, "s01_jira_get_issue": {"key": KEY, "monitor_email": monitor_email}}
    row = _resolve(step["inputs"]["rows"][0], vars_)
    return _derive(step, row)


# ── W1-04: every Jira write as the ticket's Monitor ──────────────────────────

def test_w1_04_every_jira_write_runs_as_the_tickets_monitor():
    from services.runtime.step_for_each import (
        ITEM_ACTOR_FALLBACK_INPUT, child_step, config_problems,
    )

    wf = _wf(W1, W1_04)
    assert wf["version"] == "1.13.0"  # 1.12.0: #2415 blank line before requester_action; 1.11.0: #2302 evidence_files; 1.10.1: #2285 no parent flag; 1.10.0: #2266; 1.9.0: #2158 keep_status
    assert wf["definition"]["mcp_server_strategies"] == {  # #2302: + the evidence attach (W1-02 too)
        "jira-write": "item_actor_pat", "jira-files-write": "item_actor_pat"}
    steps = _steps(W1, W1_04)
    writers = {sid for sid, s in steps.items()
               if (s.get("skill_ref") or {}).get("skill_id", "").startswith("mcp_jira_write_")}
    assert writers == set(WRITES)  # no write left on another identity
    row = _actor_row(MONITOR)
    assert (row["key"], row["monitor_email"]) == (KEY, MONITOR)
    assert _actor_row("")["monitor_email"] == ""
    for sid in WRITES:
        step = steps[sid]
        fe = step["for_each"]
        assert fe["over"] == "${s01c_actor.rows_derived}", sid
        assert fe["actor_from"] == "${item.monitor_email}", sid
        assert fe["on_item_error"] == "fail" and fe["max_items"] == 1, sid
        assert "actor_fallback" not in fe and config_problems(step) == [], sid
        assert step["params"]["issue_key"] == "${item.key}", sid
        call = {**step, "inputs": {"step_id": sid}}
        named = child_step(call, 0, row)
        assert named["inputs"]["_item_actor_sub"] == MONITOR, sid
        blank = child_step(call, 0, _actor_row(""))
        # no Monitor ⇒ nobody is stamped: item_actor_pat fails closed, never another PAT
        assert "_item_actor_sub" not in blank["inputs"], sid
        assert ITEM_ACTOR_FALLBACK_INPUT not in blank["inputs"], sid


def test_w1_04_writes_stay_behind_the_enforced_card():
    """The card is not skipped by a guard on hand-off: mcp_gate would refuse every L3 write
    (``_enforces``: the write's guard must imply the approval's)."""
    from services.runtime.tools.mcp_gate import enforced_approval_upstream

    steps = _steps(W1, W1_04)
    assert steps["s03_approval"]["guard"] == "s01b_reply_check.rows_derived.0.ready == 1"
    assert "s01c_actor" in steps["s03_approval"]["depends_on"]  # card preview knows the actor
    for sid in WRITES:
        assert enforced_approval_upstream(list(steps.values()), steps[sid]), sid


# ── W1-04: hand-off ⇒ no second card; manual run ⇒ a card ───────────────────

class _Store:
    def __init__(self, runs: dict):
        self.runs = runs

    def get_run(self, run_id):
        return self.runs.get(run_id)


@pytest.fixture
def chain(monkeypatch):
    from services.runtime import approval_auto_rules as rules

    monkeypatch.setattr(rules, "parent_approver",
                        lambda _conn, parent_run_id: {"approval_id": "appr_sr10",
                                                      "decided_by": "ams.monitor"}
                        if parent_run_id == "run_sr10" else None)
    monkeypatch.setattr(rules, "_person_refusal", lambda *_a, **_k: None)
    return rules, _Store({"run_sr10": {"run_id": "run_sr10", "tenant_id": "long_chau"}})


def _w1_04_run(parent: str | None) -> dict:
    return {"run_id": "run_w104", "tenant_id": "long_chau", "workflow_id": W1_04,
            "parent_run_id": parent, "initiator": "handoff" if parent else "ams.operator"}


def test_w1_04_handed_off_from_an_approved_parent_needs_no_second_card(chain):
    rules, store = chain
    definition = _wf(W1, W1_04)["definition"]
    rule, refusal = rules._parent_rule(store, None, run=_w1_04_run("run_sr10"),
                                       definition=definition, step_id="s03_approval")
    assert refusal is None and rule["enabled_by"] == "ams.monitor"
    assert rule["id"] == rules.PARENT_RULE_PREFIX + "appr_sr10"


def test_w1_04_run_by_hand_still_asks_a_person(chain):
    rules, store = chain
    definition = _wf(W1, W1_04)["definition"]
    assert rules._parent_rule(store, None, run=_w1_04_run(None), definition=definition,
                              step_id="s03_approval") == (None, None)


# ── W1-04: the stop reason is rendered ───────────────────────────────────────

def test_w1_04_stop_reason_names_what_is_missing_not_a_template():
    from services.runtime.specs.run_terminal import degrade_causes

    wf = _wf(W1, W1_04)["definition"]
    reply = _derive(_steps(W1, W1_04)["s01b_reply_check"],
                    {"issue_key": KEY, "result": None, "cause": None, "requester_action": None})
    vars_ = {"issue_key": KEY, "s01_jira_get_issue": {"status": "1. Confirm"},
             "s01b_reply_check": {"rows_derived": [reply]},
             "s04_jira_add_comment": {"count": 1, "succeeded": 0, "failed": 0, "skipped": 1},
             "s07c_jira_transition": {"count": 1, "succeeded": 0, "failed": 0, "skipped": 1}}
    texts = [text for text, _ in degrade_causes(wf["steps"], vars_, vars_=vars_)]
    assert texts == ["Không soạn, không gửi phản hồi requester: thiếu kết quả, nguyên nhân của "
                     "kết luận — AMS kiểm tra kết luận của ticket rồi phản hồi trên Jira."]


# ── SR-10.1 → each grant child → W1-04: a conclusion W1-04 accepts (#2167 R-11) ──

GRANT = "wf_ams_access_grant"
GRANT_ROWS = [
    ("jira", {"jira_group_added": "tads-users", "jira_role_added": "Developers",
              "jira_project": "TADS", "space_key": "", "conf_done": None, "conf_ops": None,
              "doc_group": "", "doc_audit": ""},
     "Đã cấp quyền cho User 39668 trên Jira. Jira: group tads-users, vai trò Developers — "
     "project TADS."),
    ("confluence", {"jira_group_added": "", "jira_role_added": "", "jira_project": "",
                    "space_key": "SPMAU", "conf_done": True, "conf_ops": ["space.read"],
                    "doc_group": "", "doc_audit": ""},
     "Đã cấp quyền cho User 39668 trên Confluence. Confluence: quyền space space.read cho "
     "đúng tài khoản — space SPMAU."),
    ("tailieu", {"jira_group_added": "", "jira_role_added": "", "jira_project": "",
                 "space_key": "", "conf_done": None, "conf_ops": None, "doc_group": "tl-mau",
                 "doc_audit": "AUD-1"},
     "Đã cấp quyền cho User 39668 trên Tailieu. Tailieu: group tl-mau — mã audit AUD-1."),
]


def _w1_04_reply(sent: dict) -> dict:
    return _derive(_steps(W1, W1_04)["s01b_reply_check"], {**sent, "requester_action": None})


def _child_conclusion(system: str, granted: dict) -> dict:
    child = _steps(W6, GRANT)
    hand = child["s05c_handoff"]["params"]["handoff_inputs"]
    text = _derive(child["s05a0_comment_text"],
                   {"reporter": "nv.mau01", "username": "39668", "system": system, **granted})
    vars_ = {"issue_key": "TADS-67060", "system": system,
             "s05a0_comment_text": {"rows_derived": [text]}}
    return {name: _resolve(value, vars_) for name, value in hand.items()}


@pytest.mark.parametrize(("system", "granted", "result"), GRANT_ROWS)
def test_sr_10_1_hands_w1_04_a_result_and_cause_it_accepts(system, granted, result):
    """R-11 per child: the dispatcher hands nothing to W1-04 itself; EACH single-system grant
    child hands {issue_key, result, cause}, which the unchanged W1-04 accepts (ready = 1, no
    leak, nothing missing) and walks to «3. Testing». The child's own handoff keeps an empty
    item_key, so two systems' conclusions are never deduped into one."""
    from services.runtime.triggers.targets import check_declared_inputs

    assert (_wf(W6, SR10)["version"], _wf(W6, GRANT)["version"]) == ("1.26.2", "1.0.0")
    assert not any("wf_ams_w1_04" in json.dumps(s.get("params") or {})
                   for s in _steps(W6, SR10).values())
    child = _steps(W6, GRANT)
    params = child["s05c_handoff"]["params"]
    assert set(params["handoff_inputs"]) == {"issue_key", "result", "cause"}
    assert not params.get("item_key") and params["target_workflow"] == W1_04
    sent = _child_conclusion(system, granted)
    assert sent == {"issue_key": "TADS-67060", "result": result,
                    "cause": f"Theo yêu cầu cấp quyền {system} của ticket TADS-67060, đã có "
                             "xác nhận của người có thẩm quyền."}
    w104 = _steps(W1, W1_04)
    check_declared_inputs(_wf(W1, W1_04)["definition"], sent)
    got = _w1_04_reply(sent)
    assert got["leaks"] == [] and got["missing"] == []
    assert not re.search(got["status_pattern"], sent["result"] + "\n" + sent["cause"])
    assert got["ready"] == 1 and got["reply_text"].startswith("Kết quả: " + result)
    matched = {"matched": [{"id": "181"}]}
    vars_ = {"s01b_reply_check": {"rows_derived": [got]}, "s05b_transition": matched,
             "s06b_transition": matched, "s07b_transition": matched}
    for sid in ("s03_approval", *WRITES):
        assert _guard(w104[sid]["guard"], vars_) is True, sid
    assert w104["s07b_transition"]["inputs"]["name"] == "3. Testing"


@pytest.mark.parametrize("dropped", ["result", "cause"])
def test_a_child_conclusion_without_result_or_cause_is_not_ready_for_w1_04(dropped):
    """R-11 red-check: the same child conclusion with ``result`` or ``cause`` removed makes
    the unchanged W1-04 report it missing and stay not ready (no reply, no move)."""
    sent = _child_conclusion("confluence", GRANT_ROWS[1][1])
    sent[dropped] = None  # a declared W1-04 input the hand-off no longer carries is unset
    got = _w1_04_reply(sent)
    assert got["ready"] == 0 and got["missing"]


# ── W1-02: a transition_only run has its own card and its own «1. Confirm» branch ──

W1_02 = "wf_ams_w1_02"
OLD_BRANCH = ("s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")
NEW_BRANCH = ("s07t1_jira_get_transitions", "s07t2_transition", "s07t3_jira_transition")
W1_02_WRITES = ("s06a_jira_add_attachment", "s06b_jira_add_comment",
                "s06c_jira_update_issue", "s07c_jira_transition", "s07t3_jira_transition")


def _ticket_state(status: str) -> dict:
    """``s02h_ticket_state`` (#2160) on the ticket read: the Open group from its table."""
    step = _steps(W1, W1_02)["s02h_ticket_state"]
    vars_ = {"table": {t["name"]: t["rows"] for t in json.loads(W1.read_text("utf-8"))["tables"]},
             "s02a_jira_get_issue": {"status": status, "monitor_name": "giamsatmau"}}
    return {"rows_derived": [_derive(step, _resolve(step["inputs"]["rows"][0], vars_))]}


def _w1_02_vars(**inputs) -> dict:
    """W1-02 blackboard for a run with ``inputs`` (an Open ticket, transitions found)."""
    row = {"issue_key": KEY, "monitor": "giamsatmau", "assignee": "", "duedate": "",
           "labels": None, "fields_only": None, "handoff_parent": "run_w1_01",
           "assignee_from_monitor": "", "pl": "", "monitor_only": "", "confirmed": True,
           "transition_only": None}
    row.update(inputs)
    matched = {"matched": [{"id": "161"}]}
    return {"issue_key": KEY, "evidence_ref": None, "evidence_files": None,
            "s00_run_inputs": {"rows_derived": [_derive(_steps(W1, W1_02)["s00_run_inputs"],
                                                        row)]},
            "s02a_jira_get_issue": {"status": "0. OPEN"},
            "s02h_ticket_state": _ticket_state("0. OPEN"),
            "s02e_transform": {"rows_derived": [{"fields": {"duedate": "2026-11-20"}}]},
            "s04c_actor": {"rows_derived": [{"key": KEY, "monitor_email": MONITOR}]},
            "s07b_transition": matched, "s07t2_transition": matched}


def _verdicts(vars_: dict, sids) -> dict[str, bool | None]:
    steps = _steps(W1, W1_02)
    return {sid: _guard(steps[sid]["guard"], vars_) for sid in sids}


def test_w1_02_transition_only_shows_only_the_confirm_card():
    from services.runtime import approval_auto_rules as rules

    wf = _wf(W1, W1_02)
    assert wf["version"] == "1.51.0"  # #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting); #2443: W1-02 1.43.1 (Start Date + nhãn thẻ, kiểu date); #2411: W1-02 1.42.0; #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2310: W1-02 1.38.0 (card title without ticket summary; s02g_card_title removed); #2361 lát 1: W1-02 1.33.0 (thẻ duyệt gọn); #2360; #2335: W1-02 1.31.0 (K6 comment + card); #2334: reply → W1-04 (s08_reply_handoff / s08k_reply_handoff); #2317: narrative refs optional; #2284: Due date → Thursday after the Wednesday train; #2241; #2226 s05c conclusion card; #2192; #2160 status_open guards; #2157 (rebase on #2149/#2162 W1-02 1.21.0) (monitor_only: Assignee = Monitor, no PL / due date); 1.17.0 = #2135; #2310: W1-02 1.39.0
    steps = _steps(W1, W1_02)
    card = steps["s05t_confirm_approval"]
    assert card["type"] == "approval" and "editable_inputs" not in card
    assert card["auto_approve_allowed"] is True
    assert card["approver_role"] == steps["s05_approval"]["approver_role"]
    assert card["payload"]["title"] == ("Kéo ticket ${issue_key} sang 1. Confirm "
                                        "(đã có xác nhận của TBP)")
    # #2451: s05_approval's view gained the Monitor (#2144, d5d456ac); the confirm card is
    # the same view without it
    view = dict(steps["s05_approval"]["payload"]["ticket_view"])
    assert view.pop("monitor") == "${s02a_jira_get_issue.monitor_name?}"
    assert card["payload"]["ticket_view"] == view
    assert rules.step_refusal(wf["definition"], "s05t_confirm_approval") is None
    assert rules.step_refusal(wf["definition"], "s05_approval") == rules.EDITABLE_INPUTS
    cards = ("s05_approval", "s05t_confirm_approval")
    assert _verdicts(_w1_02_vars(transition_only=True), cards) == {
        "s05_approval": False, "s05t_confirm_approval": True}
    assert _verdicts(_w1_02_vars(), cards) == {
        "s05_approval": True, "s05t_confirm_approval": False}


def test_w1_02_transition_only_moves_to_confirm_as_the_monitor():
    from services.runtime.step_for_each import child_step, config_problems

    steps = _steps(W1, W1_02)
    assert steps["s07t1_jira_get_transitions"]["depends_on"] == ["s05t_confirm_approval"]
    assert steps["s07t2_transition"]["inputs"]["name"] == "1. Confirm"
    move = steps["s07t3_jira_transition"]
    assert move["skill_ref"]["skill_id"] == "mcp_jira_write_jira_transition"
    fe = move["for_each"]
    # #2259 (spec ams-w1-02-single-card D-3): the move runs as the Monitor read again after the
    # card (s05tz_actor); s04c_actor stays only as the card-time fall-back of the planned rows
    assert fe["over"] == "${s05tz_actor.rows_derived || s04c_actor.rows_derived}"
    assert fe["actor_from"] == "${item.monitor_email}" and fe["on_item_error"] == "fail"
    assert "actor_fallback" not in fe and config_problems(move) == []
    child = child_step({**move, "inputs": {"step_id": move["id"]}}, 0,
                       {"key": KEY, "monitor_email": MONITOR})
    assert child["inputs"]["_item_actor_sub"] == MONITOR
    assert _wf(W1, W1_02)["definition"]["mcp_server_strategies"]["jira-write"] == \
        "item_actor_pat"
    only = _w1_02_vars(transition_only=True)
    assert _verdicts(only, NEW_BRANCH) == dict.fromkeys(NEW_BRANCH, True)
    assert _verdicts(only, OLD_BRANCH) == dict.fromkeys(OLD_BRANCH, False)
    # not confirmed ⇒ no move, and the run says why
    from services.runtime.specs.run_terminal import degrade_causes

    held = _w1_02_vars(transition_only=True, confirmed=False)
    assert _verdicts(held, NEW_BRANCH) == dict.fromkeys(NEW_BRANCH, False)
    skipped = {"s07t3_jira_transition": {"skipped": True}}
    assert [t for t, _ in degrade_causes([move], skipped, vars_={**held, **skipped})] == [
        "Ticket chưa được xác nhận đồng ý cấp quyền — giữ nguyên trạng thái, chưa chuyển "
        "1. Confirm."]


def test_w1_02_normal_run_keeps_its_card_and_branch():
    from services.runtime.specs.run_terminal import degrade_causes

    steps = _steps(W1, W1_02)
    # #2451: #2393 (5ef43309) — a hand-off with no PL/team/assignee/labels is uc_unassigned and
    # keeps the ticket status; a normal run carries a PL
    bare = _w1_02_vars()
    assert bare["s00_run_inputs"]["rows_derived"][0]["uc_unassigned"] is True
    assert _verdicts(bare, OLD_BRANCH) == dict.fromkeys(OLD_BRANCH, False)
    normal = _w1_02_vars(pl="PL3. Bán hàng")
    assert normal["s00_run_inputs"]["rows_derived"][0]["uc_unassigned"] is False
    assert _verdicts(normal, OLD_BRANCH) == dict.fromkeys(OLD_BRANCH, True)
    assert _verdicts(normal, NEW_BRANCH) == dict.fromkeys(NEW_BRANCH, False)
    # the new branch skipping on a normal run is expected (no degrade)
    skipped = {"s07t3_jira_transition": {"skipped": True}}
    assert degrade_causes([steps["s07t3_jira_transition"]], skipped,
                          vars_={**normal, **skipped}) == []
    # and the old branch skipping on a transition_only run is expected too
    only = _w1_02_vars(transition_only=True)
    skipped = {"s07c_jira_transition": {"skipped": True}}
    assert degrade_causes([steps["s07c_jira_transition"]], skipped,
                          vars_={**only, **skipped}) == []


def test_w1_02_every_write_has_its_enforced_card():
    from services.runtime.tools.mcp_gate import _gating_approvals, enforced_approval_upstream

    steps = list(_steps(W1, W1_02).values())
    by_id = {s["id"]: s for s in steps}
    for sid in W1_02_WRITES:
        assert enforced_approval_upstream(steps, by_id[sid]), sid
    cards = {sid: {a["id"] for a in _gating_approvals(steps, sid)} for sid in W1_02_WRITES}
    assert cards["s07t3_jira_transition"] == {"s05t_confirm_approval"}
    assert all(c == {"s05_approval"} for s, c in cards.items() if s != "s07t3_jira_transition")


def _validate_w1(mutate=None, tenant: str = "long_chau") -> None:
    """Every W1 workflow through the loader's own ``_validate_workflow`` (the seed path:
    usages resolved from the library on disk, then ``assert_mcp_gate`` with the pack's tool
    declarations) — the same compile ``_golden_fake_engine.compile_workflows`` does."""
    from services.runtime.workforce_seed import loader, pack_v2
    from services.runtime.workforce_seed.pack_deploy import deploy_params, deploy_view
    from services.tests._golden_fake_engine import _resolve_usages

    pack = deploy_view(json.loads(W1.read_text("utf-8")), deploy_params("ci"))
    resolve_usages, ctx = _resolve_usages()
    view = pack_v2.instance_view(pack, tenant)
    for wf in pack_v2.pack_workflows(view):
        if mutate is not None:
            mutate(wf)
        steps, findings = resolve_usages(wf, ctx, wf["id"])
        assert not findings, findings
        loader._validate_workflow(view, wf, steps)


def test_the_w1_pack_passes_the_loader_mcp_gate():
    _validate_w1()


def test_the_gate_refuses_a_confirm_move_not_behind_its_card():
    """Red-check of the test above: without the transition_only conjunct the write is no
    longer implied by s05t's guard, and the loader refuses the pack."""
    from services.runtime.workforce_seed.loader import PackValidationError

    def loosen(wf: dict) -> None:
        for step in wf["definition"]["steps"]:
            if step["id"] == "s07t3_jira_transition":
                step["guard"] = step["guard"].replace(
                    " and s00_run_inputs.rows_derived.0.transition_only_run", "")

    with pytest.raises(PackValidationError, match="s07t3_jira_transition"):
        _validate_w1(loosen)
