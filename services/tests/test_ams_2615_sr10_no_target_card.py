"""#2615: a Jira access-grant run with no target opens ``s03_approval``, so the reason lands on the
ticket under a human approval (wf_ams_access_grant 2.2.0).

Before: ``s03_approval`` for Jira started with «has project or group», a run with no target skipped
the card, ``s05d_jira_comment_not_granted`` was skipped with it (no human to approve the L3
comment, #2611 gate) and the ticket stayed silent. Now the Jira branch of the card guard is the
twin of the Confluence one (no target ⇒ card), the four L3 writes below repeat the new card guard
(``mcp_gate._enforces``) and ``s05d`` is guarded by it. Red when reverted: see the report.
"""
from __future__ import annotations

import json
import random

import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.tests._golden_fake_engine import PACKS
from services.tests.test_s3_w6_golden import (
    GOLDEN, GRANT, _card, _chat_run, _mock_writes, compile_workflows, load_pack_file)

PACK_FILE = "ams-w6-access-config-admin.json"
S10 = "wf_ams_sr_10_1"
CARD = "s03_approval"
WRITES = ("s04a_jira_add_user_to_project_role", "s04b_jira_add_user_to_group",
          "s04c_confluence_grant_space", "s05a_jira_add_comment")
COMMENT = "s05d_jira_comment_not_granted"
#: the CI ticket TADS-67917 as the child receives it: system jira, nothing says where
NO_TARGET = {"access_request": "Xin cấp quyền Jira cho thành viên đã đăng nhập Jira (dữ liệu mẫu)",
             "issue_key": "TADS-67917", "issue_type": "Support Request", "jira_group": None,
             "jira_project": "", "jira_role": "", "project_key": "TADS", "system": "jira",
             "request_reason": "Theo ticket TADS-67917: xin quyền (dữ liệu mẫu)",
             "username": "90001"}
NO_TARGET_REASON = ("Yêu cầu chưa nêu project hoặc group Jira cần cấp (link đã gửi không chỉ ra "
                    "project) — nhờ anh/chị bổ sung project/group cần quyền.")
NEW_TEXT = "Nếu project và group đều trống"


def _grant(authoring=False):
    path = PACKS / ("authoring" if authoring else "") / PACK_FILE
    pack = json.loads(path.read_text(encoding="utf-8"))
    if authoring:
        return pack["workflows"][GRANT]["steps"], pack
    wf = next(w for w in pack["workflows"] if w["id"] == GRANT)
    return {s["id"]: s for s in wf["definition"]["steps"]}, pack


def _guards():
    return {sid: s["guard"] for sid, s in _grant()[0].items() if sid in (CARD, COMMENT, *WRITES)}


def _old_card_guard(new: str) -> str:
    """The 2.1.0 card guard, rebuilt by removing exactly what 2.2.0 added to the Jira branch."""
    head, added = "((system == 'jira' and ", "(not (system == 'jira' and (jira_group or jira_project)) or "
    tail = ") or (system == 'confluence' and (not (system == 'confluence' and space_key) or "
    assert new.startswith(head + added) and tail in new
    cut = new.index(tail)
    return head + new[len(head + added):cut - 1] + new[cut:]


# ── boards: every name the five guards read ────────────────────────────────────────────────

def _board(rng: random.Random, *, system=None, target=None, issue=None):
    def maybe(value, p=0.5):
        return value if rng.random() < p else None

    system = system or rng.choice(["jira", "confluence"])
    has = target if target is not None else rng.random() < 0.5
    board = {
        "system": system, "issue_key": issue if issue is not None else maybe("TADS-1"),
        "jira_project": ("TADS" if has and rng.random() < 0.7 else ""),
        "jira_group": (rng.choice(["bo-longchau", None]) if has else rng.choice([None, ""])),
        "jira_role": maybe("Developers", 0.4) or "",
        "space_key": ("MAUSPACE" if has and rng.random() < 0.7 else rng.choice(["", None])),
        "s02a_jira_get_user_access": {"name": maybe("u90001"),
                                      "groups": rng.choice([[], ["bo-longchau"], ["tads-members"]])},
        "s02c_role_id": {"matched": [{"id": maybe("10001")}]},
        "s02e_role_groups": {"groups": rng.choice([[], ["g1"], ["g1", "g2"]])},
        "s04a1_role_member_before": {"matched": [{"name": maybe("u90001")}]},
        "s04f_role_actor": {"matched": [{"name": maybe("u90001")}]},
        "s04g_jira_get_user_access": {"found": rng.random() < 0.5,
                                      "groups": rng.choice([[], ["bo-longchau"]])},
        "s02f_confluence_get_user": {"found": rng.random() < 0.5},
        "s02g_confluence_list_spaces": {"spaces": [maybe({"key": "MAUSPACE"})]},
        "s02h_confluence_find_user": {"size": rng.choice([0, 1])},
        "s02m_conf_plan": {"rows_derived": [{"valid": rng.random() < 0.5,
                                             "has_grant": rng.random() < 0.5}]},
        "s04j_conf_verify": {"rows_derived": [{"verified": rng.random() < 0.5}]},
    }
    if not has:
        board["jira_project"], board["jira_group"] = "", rng.choice([None, ""])
    return board


def _verdicts(board):
    return {sid: eval_guard_tristate(g, board) for sid, g in _guards().items()}


# ── the guards ───────────────────────────────────────────────────────────────────────────────

def test_a_jira_run_without_a_target_opens_the_card_like_the_confluence_one():
    rng = random.Random(1)
    board = _board(rng, system="jira", target=False, issue="TADS-67917")
    assert _verdicts(board)[CARD] is True
    confluence = _board(rng, system="confluence", target=False, issue="TADS-67917")
    confluence["space_key"] = ""
    assert _verdicts(confluence)[CARD] is True  # parity: no space ⇒ card (unchanged)


def test_a_jira_target_that_cannot_be_granted_still_stops_before_the_card():
    board = _board(random.Random(2), system="jira", target=True, issue="TADS-1")
    board.update(jira_project="TADS", jira_group=None, jira_role="")
    board["s02a_jira_get_user_access"] = {"name": None, "groups": []}  # no Jira account
    assert _verdicts(board)[CARD] is False


def test_no_grant_write_and_no_success_comment_can_open_without_a_target():
    rng = random.Random(3)
    seen_comment = 0
    for _ in range(600):
        board = _board(rng, system="jira", target=False, issue=rng.choice([None, "TADS-1"]))
        verdicts = _verdicts(board)
        assert [verdicts[s] for s in WRITES] == [False] * 4, board
        assert verdicts[COMMENT] is bool(board["issue_key"]), board
        seen_comment += verdicts[COMMENT]
    assert seen_comment > 100  # the property is not vacuous


def test_the_not_granted_comment_never_opens_without_the_card():
    rng = random.Random(4)
    opened = 0
    for _ in range(1500):
        board = _board(rng)
        verdicts = _verdicts(board)
        for sid in (COMMENT, *WRITES):
            if verdicts[sid]:
                opened += 1
                assert verdicts[CARD] is True, (sid, board)  # mcp_gate: the card guards every write
    assert opened > 200


def test_with_a_target_or_on_confluence_every_guard_is_what_it_was_in_2_1_0():
    rng = random.Random(5)
    new_card = _guards()[CARD]
    old_card = _old_card_guard(new_card)
    checked = 0
    for _ in range(1500):
        board = _board(rng)
        if board["system"] == "jira" and not (board["jira_group"] or board["jira_project"]):
            continue
        assert eval_guard_tristate(new_card, board) == eval_guard_tristate(old_card, board), board
        checked += 1
    assert checked > 400
    for sid in (*WRITES, COMMENT):  # the old text is kept; the new card guard is only appended
        assert old_card in _guards()[sid]


def test_every_write_below_the_card_repeats_the_new_card_guard():
    guards = _guards()
    card = guards[CARD]
    for sid in WRITES:
        assert card in guards[sid], sid
    assert guards["s04a_jira_add_user_to_project_role"].endswith(
        f"{card} and not s04a1_role_member_before.matched.0.name")  # test_ams_w1_loop_dup_role
    assert guards[COMMENT] == f"issue_key and ({card}) and not ({guards['s05a_jira_add_comment']})"


def test_the_two_pack_files_stay_in_step():
    steps, pack = _grant()
    authoring, fragment = _grant(authoring=True)
    for sid in (CARD, COMMENT, *WRITES):
        assert authoring[sid]["guard"] == steps[sid]["guard"], sid
    assert authoring[CARD]["payload"]["why"] == steps[CARD]["payload"]["why"]
    versions = {w["id"]: w["version"] for w in pack["workflows"]}
    assert (versions[GRANT], versions[S10], pack["pack_version"]) == ("2.2.0", "2.1.0", "1.2.0")
    assert fragment["workflows"][GRANT]["version"] == "2.2.0"
    assert fragment["workflows"][S10]["version"] == "2.1.0"
    assert any(line.startswith("#2615") for line in pack["_comment"])


# ── the card text ────────────────────────────────────────────────────────────────────────────

def test_the_card_without_a_project_tells_the_ams_what_to_type_and_what_empty_means():
    why = _card(NO_TARGET)["why"]
    assert NEW_TEXT in why
    assert "«Project Jira cần cấp quyền»" in why and "«Group Jira cần add»" in why
    assert "không cấp quyền gì" in why and "nhờ người xin bổ sung project hoặc group" in why


def test_a_card_that_has_a_project_renders_none_of_the_new_text():
    why = _card({**NO_TARGET, "jira_project": "TADS", "project_key": "TADS"})["why"]
    assert NEW_TEXT not in why and "project đích: TADS;" in why


# ── runs ─────────────────────────────────────────────────────────────────────────────────────

def _decide(inputs, decision, amend=None):
    from tools.mcp_mock.reflects import forget_servers

    from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks

    forget_servers({"jira-admin", "confluence-admin", "jira-write"})
    workflows = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    mocks = GoldenMocks({})
    engine = GoldenEngine(workflows, mocks, tenant="long_chau")
    run = engine.runs[engine._start({"workflow_id": f"{GRANT}.long_chau", "inputs": inputs},
                                    "finance.lead").json()["run_id"]]
    assert run["status"] == "awaiting_approval"
    body = {"status": decision, **({"amendments": amend} if amend else {})}
    engine._decide(run["approvals"][0]["approval_id"], body, "ams.approver")
    return run, mocks


def _writes(mocks):
    return {s: _mock_writes(mocks, s) for s in ("jira-admin", "jira-write", "confluence-admin")}


def test_approving_the_empty_card_comments_the_reason_and_writes_nothing_else():
    run, mocks, _engine, decided = _chat_run(NO_TARGET)
    assert decided is None or decided.status_code == 200
    assert [a["status"] for a in run["approvals"]] == ["approved"]
    assert (run["status"], run["error"]) == ("degraded", NO_TARGET_REASON)
    done = {s["step_id"]: s["status"] for s in run["steps"]}
    assert done[CARD] == "succeeded" and done[COMMENT] == "succeeded"
    assert [done[s] for s in WRITES] == ["skipped"] * 4
    writes = _writes(mocks)
    assert writes["jira-admin"] == [] and writes["confluence-admin"] == []
    assert [(t, a["issue_key"]) for t, a in writes["jira-write"]] == [
        ("jira-write.jira_add_comment", "TADS-67917")]


def test_rejecting_the_empty_card_writes_nothing():
    run, mocks = _decide(NO_TARGET, "rejected")
    assert run["approvals"][0]["status"] == "rejected"
    assert _writes(mocks) == {"jira-admin": [], "jira-write": [], "confluence-admin": []}


def test_a_chat_run_with_no_ticket_and_no_target_also_opens_the_card_and_comments_nothing():
    run, mocks, _engine, _ = _chat_run({**NO_TARGET, "issue_key": ""})
    assert [a["status"] for a in run["approvals"]] == ["approved"]  # parity with Confluence
    assert _writes(mocks) == {"jira-admin": [], "jira-write": [], "confluence-admin": []}


def test_a_confluence_run_with_no_space_is_unchanged_card_then_comment():
    inputs = {**NO_TARGET, "system": "confluence", "access_request": "link tài liệu mẫu",
              "issue_key": "AMS-503"}
    run, mocks, _engine, _ = _chat_run(inputs)
    assert [a["status"] for a in run["approvals"]] == ["approved"]
    assert [t for t, _ in _writes(mocks)["jira-write"]] == ["jira-write.jira_add_comment"]
    assert _writes(mocks)["confluence-admin"] == []


# ── amended on the card == known from the start ───────────────────────────────────────────────

TARGETS = [
    pytest.param({"jira_project": "TADS", "jira_group": "bo-longchau"}, id="project+group"),
    pytest.param({"jira_project": "TADS"}, id="project-only-TADS"),
    pytest.param({"jira_project": "MAUONE"}, id="project-only-MAUONE"),
    pytest.param({"jira_project": "MAUUSR"}, id="project-only-MAUUSR"),
    pytest.param({"jira_project": "NOPE"}, id="project-only-unknown"),
    pytest.param({"jira_project": "TADS", "jira_role": "Developers"}, id="project+role"),
    pytest.param({"jira_group": "bo-longchau"}, id="group-only"),
    pytest.param({"jira_project": "TADS", "jira_role": "Developers", "jira_group": "bo-longchau"},
                 id="project+role+group"),
]


def _outcome(run, mocks):
    return {"status": run["status"], "error": run["error"],
            "steps": {s["step_id"]: s["status"] for s in run["steps"]},
            "approvals": [a["status"] for a in run["approvals"]], "writes": _writes(mocks)}


@pytest.mark.parametrize("typed", TARGETS)
def test_a_target_typed_on_the_empty_card_gives_the_run_it_would_have_had_from_the_start(typed):
    amended = _outcome(*_chat_run(NO_TARGET, amend=typed)[:2])
    known = _outcome(*_chat_run({**NO_TARGET, **typed})[:2])
    assert amended == known
    assert amended["approvals"] in (["approved"], ["approved", "pending"])  # one approval, no loop


def test_a_group_typed_on_the_card_is_granted_after_the_one_approval():
    run, mocks, _engine, decided = _chat_run(NO_TARGET, amend={
        "jira_project": "TADS", "jira_group": "bo-longchau"})
    assert decided.status_code == 200 and run["status"] == "succeeded", run["error"]
    assert _writes(mocks)["jira-admin"] == [
        ("jira-admin.jira_add_user_to_group", {"group": "bo-longchau", "username": "90001"})]


def test_amending_to_a_group_the_person_already_has_reopens_the_card_with_no_write():
    run, mocks, _engine, decided = _chat_run(NO_TARGET, amend={"jira_group": "tads-members"})
    assert decided.status_code == 200 and run["status"] == "awaiting_approval"
    assert [a["status"] for a in run["approvals"]] == ["approved", "pending"]
    assert "jira_group" in run["approvals"][1]["payload"]["amendment_problem"]
    assert _writes(mocks)["jira-admin"] == [] and _writes(mocks)["jira-write"] == []


# ── goldens ──────────────────────────────────────────────────────────────────────────────────

def _cases():
    rows = (GOLDEN / "wf_ams_access_grant.jsonl").read_text(encoding="utf-8").splitlines()
    return {c["id"]: c for c in map(json.loads, rows) if "id" in c}


def test_the_goldens_pin_the_comment_after_approval_and_no_comment_on_reject():
    cases = _cases()
    assert "jira_no_target_says_what_is_missing" not in cases  # it expected no card
    after = cases["jira_no_target_comments_the_reason_after_approval"]
    assert after["trigger"]["inputs"] == NO_TARGET
    assert after["approvals"] == [{"as_user": "approver", "decision": "approved",
                                   "step_id": CARD}]
    assert after["expect"]["decisions"] == {
        "calls.jira-admin.jira_add_user_to_group": 0,
        "calls.jira-admin.jira_add_user_to_project_role": 0, "calls.jira-write.jira_add_comment": 1,
        "human_approvals": 1, "run.error": NO_TARGET_REASON, "run.status": "degraded",
        f"steps.{CARD}.status": "succeeded", "steps.s05a_jira_add_comment.status": "skipped",
        f"steps.{COMMENT}.status": "succeeded", "writes": 1, "writes_before_approval": 0}
    rejected = cases["jira_no_target_ams_rejects_no_comment"]
    assert rejected["approvals"][0]["decision"] == "rejected"
    assert rejected["expect"]["decisions"]["writes"] == 0
    assert rejected["expect"]["decisions"]["calls.jira-write.jira_add_comment"] == 0
