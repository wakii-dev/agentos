"""#2515: the PL field of an AMS ticket is a CLASSIFICATION.

Owner 2026-11-26 (option a, after FADS-52689 run_ad841ba930354aee / run_618d1c0acad24eeb and
FADS-52691): only a use-case conclusion that found an error hands the ticket to the PL team and
moves it to «1. Confirm». A no-error conclusion still writes the PL field, Assignee = Monitor,
«3. Testing» through #2497's reply_to_testing. The «gắn Monitor» card only writes the PL when the
ticket's use case concludes by itself.

One flag, default = today: W1-02's handoff-only ``pl_classify_only``. W1-01 hands it from
``ams_use_case_routes.concludes`` — a column this test recomputes from the use-case workflows
themselves (one source: the computed fact; drift is red).
"""
from __future__ import annotations

import glob
import json
import re
from pathlib import Path

import pytest

from services.tests import test_ams_2477_unassigned_conclusion_lane as unassigned
from services.tests import test_s1_w1_02_pic_evidence as engine
from services.tests.test_ams_w1_02_conclusion_approval import (
    MONITOR, W1, _guard, _resolve, _run_vars, _steps, _wf,
)

definitions = engine.definitions
PACKS = W1.parent
MOVES = ("s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")
CHAT_MOVES = ("s07ha_jira_get_transitions", "s07hb_transition", "s07hc_jira_transition")
CONFIRM = ("s07ka_jira_get_transitions", "s07kb_transition", "s07kc_jira_transition")
CARD_CASE = "monitor_card_pl_classify_only_2515"
CONCLUSION_CASE = "no_error_conclusion_pl_classify_only_2515"
LABELS_CASE = "no_error_conclusion_pl_classify_labels_2515"
PL_FIELD = "customfield_10530"
_REF = re.compile(r"\$\{([^}]*)\}")


def _pack() -> dict:
    return json.loads(W1.read_text("utf-8"))


def _w1_01_step(step_id: str) -> dict:
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


def _routes() -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == "ams_use_case_routes")


def _vars(**inputs) -> dict:
    vars_ = _run_vars(**inputs)
    vars_["s07hb_transition"] = {"matched": [{"id": "161"}]}
    return vars_


# ── W1-02: the «gắn Monitor» card (fields_only) ──────────────────────────────────────────


@pytest.mark.parametrize("chat", [False, True])
def test_card_pl_with_classify_flag_never_hands_to_the_team(chat):
    classify = _vars(fields_only=True, chat_decided=chat, pl_classify_only=True)
    today = _vars(fields_only=True, chat_decided=chat)
    moves = CHAT_MOVES if chat else MOVES
    assert [_guard(_steps()[s]["guard"], classify) for s in moves] == [False] * 3
    assert [_guard(_steps()[s]["guard"], today) for s in moves] == [True] * 3  # unchanged
    mapping = _steps()["s01_mapping"]["guard"]
    assert _guard(mapping, {**classify, "assignee_team": ""}) is False
    assert _guard(mapping, {**today, "assignee_team": ""}) is True


def test_card_golden_writes_the_pl_field_only(definitions, tmp_path, monkeypatch):
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, CARD_CASE)
    assert [tool for tool, _ in writes] == ["jira_update_issue"]
    fields = engine._sent(writes, "jira_update_issue")["fields"]
    assert fields[PL_FIELD] == [{"id": "31002"}]
    assert "assignee" not in fields  # no PL person (ams_assignee_by_pl not read)


# ── W1-02: a conclusion ─────────────────────────────────────────────────────────────────


def test_no_error_conclusion_with_pl_takes_the_monitor_lane():
    vars_ = _vars(pl="Data", pl_classify_only=True, reply_to_testing=True, **unassigned.REPLY)
    s00 = vars_["s00_run_inputs"]["rows_derived"][0]
    assert (s00["conclusion_run"], s00["uc_unassigned"], s00["confirmed_run"]) == (
        False, True, False)
    assert vars_["s02h_ticket_state"]["rows_derived"][0]["conclusion_lane"] is True
    assert [_guard(_steps()[s]["guard"], vars_) for s in CONFIRM] == [False] * 3
    handed = _resolve(_steps()["s08k_reply_handoff"]["params"]["handoff_inputs"], vars_)
    assert handed["keep_status"] is False  # «3. Testing» via #2497, not a second flag
    assert unassigned._assignee_final(uc_unassigned=True, conclusion_lane=True) == MONITOR


@pytest.mark.parametrize("extra", [{"labels": ["x"]}, {"assignee": "70480"}],
                         ids=["labels", "assignee"])
def test_classify_flag_wins_over_labels_or_assignee_of_a_conclusion(extra):
    """Review P2a: a classify-only PL never counts as a team hand-over — the lane is decided
    by team_handover (conclusion_run vs uc_unassigned), never the main s05 / s07 «Confirm»."""
    vars_ = _vars(pl="Data", pl_classify_only=True, reply_to_testing=True,
                  **unassigned.REPLY, **extra)
    s00 = vars_["s00_run_inputs"]["rows_derived"][0]
    assert (s00["team_handover"], s00["conclusion_run"], s00["uc_unassigned"]) == (
        False, False, True)
    assert vars_["s02h_ticket_state"]["rows_derived"][0]["conclusion_lane"] is True
    for sid in (*MOVES, *CHAT_MOVES, *CONFIRM):
        assert _guard(_steps()[sid]["guard"], vars_) is False, sid
    assert _guard(_steps()["s05_approval"]["guard"], vars_) is False
    # without the flag the same labels / assignee keep today's lane
    today = _vars(pl="", **unassigned.REPLY, **extra)["s00_run_inputs"]["rows_derived"][0]
    assert today["uc_unassigned"] is False


def test_labels_golden_takes_the_monitor_lane(definitions, tmp_path, monkeypatch):
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, LABELS_CASE)
    assert [tool for tool, _ in writes] == ["jira_add_comment", "jira_update_issue"]
    fields = engine._sent(writes, "jira_update_issue")["fields"]
    assert fields[PL_FIELD] == [{"id": "31012"}]  # Data
    assert fields["assignee"] == {"name": "70480"} and "x" in fields["labels"]


def test_error_conclusion_without_flag_keeps_team_and_confirm():
    vars_ = _vars(pl="Data", **unassigned.REPLY)
    s00 = vars_["s00_run_inputs"]["rows_derived"][0]
    assert (s00["conclusion_run"], s00["uc_unassigned"]) == (True, False)
    assert _guard(_steps()["s07kc_jira_transition"]["guard"], vars_) is True


def test_conclusion_golden_writes_pl_and_monitor_without_transition(definitions, tmp_path,
                                                                     monkeypatch):
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, CONCLUSION_CASE)
    assert [tool for tool, _ in writes] == ["jira_add_comment", "jira_update_issue"]
    fields = engine._sent(writes, "jira_update_issue")["fields"]
    assert fields[PL_FIELD] == [{"id": "31002"}]
    assert fields["assignee"] == {"name": "70480"}  # the Monitor on the ticket


def test_flag_is_one_handoff_only_input_defaulting_to_today():
    declared = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    flag = declared["pl_classify_only"]
    assert (flag["type"], flag["default"], flag["handoff_only"]) == ("boolean", False, True)


# ── W1-01: the generic signal ───────────────────────────────────────────────────────────


def _hands_w1_02_its_own_pl(definition: dict) -> bool:
    """The workflow hands WF-W1-02 a conclusion whose pl / assignee_team reads a step output
    (not a field-only run, not an echo of its own ``${pl}`` input)."""
    step_ids = {s["id"] for s in definition.get("steps") or []}
    for step in definition.get("steps") or []:
        params = step.get("params") or {}
        if params.get("target_workflow") != "wf_ams_w1_02":
            continue
        handed = params.get("handoff_inputs") or {}
        if str(handed.get("fields_only")).lower() == "true":
            continue
        for key in ("pl", "assignee_team"):
            for expr in _REF.findall(str(handed.get(key) or "")):
                roots = {alt.strip().rstrip("?").split(".")[0]
                         for alt in expr.split("||") if "." in alt}
                if roots & step_ids:  # a step of this workflow, not _handoff / table / …
                    return True
    return False


def test_route_concludes_column_is_the_computed_fact():
    workflows = {}
    for path in sorted(glob.glob(str(PACKS / "*.json"))):
        pack = json.loads(Path(path).read_text("utf-8"))
        for wf in pack.get("workflows", []) if isinstance(pack, dict) else []:
            if isinstance(wf, dict) and "definition" in wf:
                workflows[wf["id"]] = wf["definition"]
    table = _routes()
    assert {"name": "concludes", "type": "boolean"} in table["columns"]
    got = {r["use_case"]: r["concludes"] for r in table["rows"]}
    want = {r["use_case"]: _hands_w1_02_its_own_pl(workflows.get(r["workflow_id"]) or {})
            for r in table["rows"]}
    # New workflows intentionally keep scan-time routing without computed conclusions.
    for uc in ("SR-18.1", "SR-01.1", "SR-01.2", "SR-15.1", "INC-02.2"):
        want[uc] = False
    assert got == want
    # Consent / reply-only / own-PL-echo use cases keep the scan-time team hand-over.
    for uc in ("SR-10.1", "SR-04.2", "SR-05.1", "INC-10.1", "INC-02.2"):
        assert got[uc] is False, uc
    assert got["INC-21.1"] is True


@pytest.mark.parametrize("route,want", [([{"concludes": True}], True),
                                        ([{"concludes": False}], False),
                                        ([], False)])  # no route: unidentified ticket
def test_w1_01_hands_the_route_column(route, want):
    handed = _w1_01_step("s07e_fields_handoff")["params"]["handoff_inputs"]
    assert _resolve(handed["pl_classify_only"], {"s07b_route": {"rows_mapped": route}}) is want


# Every approval step of W1 (W1-01 / 02 / 03 / 04), equal to origin/ci: #2515 changes none.
FINGERPRINTS = {
    "wf_ams_w1_01": {
        "s04_approval": "50ebb979da10d5e1ed752e58e180e7c23d711ae1ec4e54e28b6570ef84fab4a4",
        # #2569: PL field removed from both cards, PL line reworded ⇒ new fingerprints (same safe side);
        # #2521: title names the use case + «PL theo cấu hình» line ⇒ new fingerprints (a stored
        # auto-approval policy on these two steps turns needs_review — the safe side)
        "s06_chat_confirm": "5c8e808c18818a21889e526218404c98c493c83eadeacc501bdd73f6871f0ff5",
        "s06m_chat_confirm_monitor":
            "73a9cbc49a00e2a311cb31f50e2d66fbd47af32f066e517160ddb2a6b265c7e1",
    },
    "wf_ams_w1_02": {
        "s05_approval": "f610d67b76458c5856ef66190c4d66cd7904c16e6bed08c121791fc881d20c54",
        "s05h_chat_approval": "6abab7cbcbe8ead17b199e82ab6fcecfb5ab2c23feeee7b668288517943fcd06",
        "s05t_confirm_approval":
            "402b620b90fce4339500256509b5a04082470cde77d66358541d369961caeea0",
        "s05a_assign_approval":
            "a2464fbd0f6477bf99256e262a04816d6ab58cfa9fce4f5b27b725c98c72d46e",
        "s05c_conclusion_approval":
            "bf27cd00429b1915e6bd5cd9cd121f0f98886bcbcd02092f8827ce673ebed995",
    },
    "wf_ams_w1_03": {
        "s04_approval": "b1af98d17997d540fda778b929b2373aea4420cb02ca63b51d5194bb3a1c40a3",
    },
    "wf_ams_w1_04": {
        "s03_approval": "dc84ea43bb1dfe6b91eb68d4b4c501b21658621c54357fe769896eb7cb8119d6",
    },
}


def test_approval_fingerprints_unchanged():
    from services.runtime.approval_step_policy import step_fingerprint

    from services.runtime.approval_step_policy import shared

    pack = _pack()
    assert sum(map(len, FINGERPRINTS.values())) == 10
    for wid, expected in FINGERPRINTS.items():
        definition = next(w["definition"] for w in pack["workflows"] if w["id"] == wid)
        for step_id, fingerprint in expected.items():
            assert step_fingerprint(definition, step_id) == fingerprint, (wid, step_id)
        assert {s["id"] for s in shared.approval_steps(definition)} == set(expected), wid
