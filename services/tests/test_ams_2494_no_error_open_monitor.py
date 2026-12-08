"""#2494: separate the Monitor field run from a completed conclusion.

Owner 2026-11-26: field runs without PL/team keep Open; completed no-error conclusions can
hand W1-04 its existing Testing chain, while requests for information keep status.
One source for «go to Testing»: #2497's handoff-only reply_to_testing (no second flag);
use-case producers set it (#2506) — no inference from reply prose.
"""
from __future__ import annotations

import json

import pytest

from services.tests import test_ams_2477_unassigned_conclusion_lane as unassigned
from services.tests import test_s1_w1_02_pic_evidence as engine
from services.tests.test_ams_w1_02_conclusion_approval import (
    MONITOR, W1, _guard, _resolve, _run_vars, _steps, _wf,
)

# Reuse the canonical compiled golden engine, including its actual Jira writes.
definitions = engine.definitions
MOVES = ("s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")
CHAT_MOVES = ("s07ha_jira_get_transitions", "s07hb_transition", "s07hc_jira_transition")
FIELD_CASE = "monitor_fields_only_keeps_open_2494"


@pytest.mark.parametrize("chat", [False, True])
def test_monitor_fields_run_never_transitions_or_degrades(chat):
    from services.runtime.specs.run_terminal import degrade_causes

    vars_ = _run_vars(fields_only=True, pl="", chat_decided=chat)
    vars_["s07hb_transition"] = {"matched": [{"id": "161"}]}
    for sid in (*MOVES, *CHAT_MOVES):
        assert _guard(_steps()[sid]["guard"], vars_) is False, sid
    skipped = {sid: {"skipped": True} for sid in (MOVES[-1], CHAT_MOVES[-1])}
    assert degrade_causes([_steps()[sid] for sid in skipped], skipped,
                          vars_={**vars_, **skipped}) == []


def test_monitor_fields_golden_makes_no_transition(definitions, tmp_path, monkeypatch):
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, FIELD_CASE)
    assert [tool for tool, _ in writes] == ["jira_update_issue"]
    fields = engine._sent(writes, "jira_update_issue")["fields"]
    assert fields["customfield_11114"] == {"name": "66096"}


@pytest.mark.parametrize("keep_status", [False, True], ids=["complete-to-testing", "need-info-keeps-status"])
def test_open_unassigned_conclusion_writes_ticket_monitor_without_w1_02_transition(
        definitions, tmp_path, monkeypatch, keep_status):
    writes = engine._w1_02_writes(
        definitions, tmp_path, monkeypatch, unassigned.CASE_LANE,
        inputs={"reply_to_testing": not keep_status},
        expect={"outputs.s08k_reply_handoff.inputs.keep_status": keep_status})
    assert [tool for tool, _ in writes] == ["jira_add_comment", "jira_update_issue"]
    assert engine._sent(writes, "jira_update_issue")["fields"]["assignee"] == {"name": "70480"}
    assert unassigned._assignee_final(uc_unassigned=True, conclusion_lane=True) == MONITOR
    assert unassigned._assignee_final(uc_unassigned=True, conclusion_lane=True,
                                      status_open=False) == ""


@pytest.mark.parametrize("to_testing,want", [(True, False), (False, True), (None, True)])
def test_structured_completion_signal_controls_testing_handoff(to_testing, want):
    inputs = {} if to_testing is None else {"reply_to_testing": to_testing}
    vars_ = _run_vars(pl="", **unassigned.REPLY, **inputs)
    for sid in ("s08_reply_handoff", "s08k_reply_handoff"):
        handed = _resolve(_steps()[sid]["params"]["handoff_inputs"], vars_)
        assert handed["keep_status"] is want
    # One source: the #2497 flag, optional and conservative when absent; no second flag.
    declared = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert declared["reply_to_testing"]["default"] is False
    assert declared["reply_to_testing"]["handoff_only"] is True
    assert "reply_keep_status" not in declared


def test_pl_conclusion_keeps_confirm(definitions, tmp_path, monkeypatch):
    vars_ = _run_vars(**unassigned.REPLY)
    assert _guard(_steps()["s07kc_jira_transition"]["guard"], vars_) is True
    assert _resolve(_steps()["s08k_reply_handoff"]["params"]["handoff_inputs"],
                    vars_)["keep_status"] is True
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, unassigned.CASE_PL)
    assert [tool for tool, _ in writes] == ["jira_add_comment", "jira_update_issue", "jira_transition"]


# Frozen review baseline: approval dictionaries + gated-write identities only.
FINGERPRINTS = {
    "wf_ams_w1_02": {
        "s05_approval": "3f1cd690cae7e82f2074028c3b0d2be1228e17dda18aad64ba65f0a15a2e642e",
        "s05h_chat_approval": "6abab7cbcbe8ead17b199e82ab6fcecfb5ab2c23feeee7b668288517943fcd06",
        "s05t_confirm_approval": "402b620b90fce4339500256509b5a04082470cde77d66358541d369961caeea0",
        "s05a_assign_approval": "a2464fbd0f6477bf99256e262a04816d6ab58cfa9fce4f5b27b725c98c72d46e",
        "s05c_conclusion_approval": "bf27cd00429b1915e6bd5cd9cd121f0f98886bcbcd02092f8827ce673ebed995",
    },
    "wf_ams_w1_04": {
        "s03_approval": "dc84ea43bb1dfe6b91eb68d4b4c501b21658621c54357fe769896eb7cb8119d6",
    },
}


def test_approval_fingerprints_match_the_frozen_baseline():
    from services.runtime.approval_step_policy import step_fingerprint

    pack = json.loads(W1.read_text("utf-8"))
    for wid, expected in FINGERPRINTS.items():
        definition = next(w["definition"] for w in pack["workflows"] if w["id"] == wid)
        for step_id, fingerprint in expected.items():
            assert step_fingerprint(definition, step_id) == fingerprint


@pytest.mark.parametrize("inputs,lane", [
    ({"handoff": False}, "review"),  # review with PL chosen on the card
    ({"handoff": False, "pl": ""}, "review"),  # manual no-PL, unchanged
    ({"fields_only": True, "pl": ""}, "none"),
    ({"fields_only": True}, "review"),  # W1-01's PL on a field run
    ({"fields_only": True, "pl": "", "assignee_team": "ict"}, "review"),
    ({"fields_only": True, "confirmed": True}, "review"),  # SR consent + PL
    ({"fields_only": True, "confirmed": False}, "none"),  # SR consent still absent
    ({"transition_only": True}, "none"),  # own s07t branch is untouched
    ({"assign_only": True}, "none"),
    ({"chat_decided": True, "handoff": False}, "chat"),
    ({"chat_decided": True, "fields_only": True}, "chat"),  # PL chosen on chat card
    ({"chat_decided": True, "fields_only": True, "pl": ""}, "none"),
    ({"chat_decided": True, "fields_only": True, "pl": "", "assignee_team": "ict"}, "chat"),
    ({}, "none"),  # PL conclusion uses s07k unchanged
    ({"pl": ""}, "none"),  # no-error conclusion never uses these steps
])
def test_transition_lane_inventory(inputs, lane):
    vars_ = _run_vars(**inputs)
    vars_["s07hb_transition"] = {"matched": [{"id": "161"}]}
    for name, ids in (("review", MOVES), ("chat", CHAT_MOVES)):
        assert [_guard(_steps()[sid]["guard"], vars_) for sid in ids] == [lane == name] * 3
